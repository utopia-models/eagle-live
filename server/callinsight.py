"""Post-call analysis: what was asked, how Tyler answered, what landed, and (once known) whether the call passed.

Runs only on a transcript that exists because Tyler turned listening on himself (call end, or a read of a kept recording);
it never opens a call, joins one or flips a mode. Pure functions plus a small JSON store (DATA/insights/<id>.json and
DATA/insights/outcomes.json). Rubric = the behavioural-interview axes the practice scorer already uses (headline first, STAR,
length, specificity, ownership, fillers) plus answer-vs-prep overlap. The dashboard correlates answer patterns with pass/fail
across calls (the Gong idea: talk ratio, questions, outcome correlation)."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import practice

OUTCOMES = ("pass", "fail", "pending")
HEADLINE_WORDS = 25      # the answer's first sentence should land the point in this many words
LEN_GOOD = (40, 220)     # words, a spoken answer between ~20 s and ~90 s
OWN_WE = ("we ", "our ", "the team")
OWN_I = ("i ", "i'", "my ")
HEDGES = ("maybe", "i guess", "i think", "probably", "sort of", "kind of", "not sure", "i don't know")
_NUM = re.compile(r"\d")


def _sentences(t: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", (t or "").strip()) if s.strip()]


def turns(lines: list[dict]) -> list[dict]:
    """Pair each THEM question with the ME lines that follow it, up to the next THEM line."""
    out, cur = [], None
    for l in lines:
        sp = str(l.get("speaker") or l.get("ch") or "").upper()
        txt = str(l.get("text") or "").strip()
        if not txt:
            continue
        if sp == "THEM":
            if cur and not cur["answer"]:
                cur["q"] += " " + txt          # a question split over lines
            else:
                cur = {"q": txt, "answer": "", "t": l.get("t")}
                out.append(cur)
        elif sp == "ME" and cur is not None:
            cur["answer"] = (cur["answer"] + " " + txt).strip()
            cur["t_end"] = l.get("t")
    return [t for t in out if "?" in t["q"] or t["answer"]]


_STAR_EXTRA = {"situation": re.compile(r"\b(situation|context|back when|last (year|quarter)|at my|at \w+ we)\b"),
               "task": re.compile(r"\b(task|goal|needed|had to|responsible|my job|asked)\b"),
               "action": re.compile(r"\bi (\w+ed|built|wrote|led|ran|made|chose|rewrote|took|set up)\b"),
               "result": re.compile(r"\b(result|dropped|cut|reduced|increased|shipped|saved|from \d+.* to \d+|\d+ ?%)")}


def star_parts(text: str) -> dict[str, bool]:
    base = practice.star_parts(text)
    t = (text or "").lower()
    return {p: base[p] or bool(_STAR_EXTRA[p].search(t)) for p in base}


def score_turn(q: str, answer: str, prep: str = "", seconds: float | None = None) -> dict:
    a = answer.strip()
    low = " " + a.lower() + " "
    words = practice._words(a)
    n = len(words)
    sents = _sentences(a)
    star = star_parts(a)
    fillers = practice.count_fillers(a)
    n_fill = sum(fillers.values())
    first = practice._words(sents[0]) if sents else []
    q_words = {w for w in practice._words(q) if len(w) > 3}
    headline = bool(first) and len(first) <= HEADLINE_WORDS and first[0] not in ("um", "uh", "so")
    own_i = sum(low.count(k) for k in OWN_I)
    own_we = sum(low.count(k) for k in OWN_WE)
    specific = bool(_NUM.search(a)) or len(re.findall(r"\b[A-Z][a-z]+[A-Z]\w*|\b[A-Z]{2,}\b", a)) > 0
    hedges = sum(low.count(h) for h in HEDGES)
    prep_w = {w for w in practice._words(prep) if len(w) > 3}
    prep_cov = round(len(prep_w & set(words)) / len(prep_w), 2) if prep_w else None
    axes = {
        "answered": n >= 5,
        "headline_first": headline and n >= 5,
        "star": len([p for p, ok in star.items() if ok]) >= 3,
        "length_ok": LEN_GOOD[0] <= n <= LEN_GOOD[1],
        "specific": specific,
        "ownership": own_i > own_we and own_i > 0,
        "low_fillers": n > 0 and n_fill / n <= 0.03,
        "no_hedging": hedges == 0,
        "on_topic": bool(q_words) and len(q_words & set(words)) / len(q_words) >= 0.15,
    }
    score = round(100 * sum(axes.values()) / len(axes))
    notes = []
    if not axes["answered"]:
        notes.append("no real answer after this question")
    else:
        if not axes["headline_first"]:
            notes.append("lead with the answer in the first sentence")
        if not axes["star"]:
            notes.append("missing STAR: " + ", ".join(p for p, ok in star.items() if not ok))
        if n < LEN_GOOD[0]:
            notes.append("too short")
        elif n > LEN_GOOD[1]:
            notes.append("too long")
        if not axes["specific"]:
            notes.append("no number or named tool")
        if not axes["ownership"]:
            notes.append("say 'I', not 'we'")
        if not axes["no_hedging"]:
            notes.append("hedging words")
    if prep_cov is not None and prep_cov < 0.2 and axes["answered"]:
        notes.append("left the prepared answer")
    return {"question": q[:300], "answer": a[:1500], "words": n, "seconds": seconds, "fillers": n_fill, "star": star,
            "axes": axes, "prep_coverage": prep_cov, "score": score, "landed": score >= 65, "notes": notes}


def _prep_for(q: str, cards: list[dict]) -> str:
    """The card (prepared answer) whose question best overlaps this one."""
    qw = set(practice._words(q))
    best, bs = "", 0
    for c in cards or []:
        cw = set(practice._words(str(c.get("asked") or c.get("q") or "")))
        s = len(qw & cw) / max(1, len(qw | cw))
        if s > bs:
            best, bs = str(c.get("say") or c.get("text") or ""), s
    return best if bs >= 0.25 else ""


def build(call: dict) -> dict:
    """The analysis of one call: {id, title, ..., turns:[...], summary, landed, missed, patterns, outcome}."""
    lines = call.get("lines") or []
    cards = call.get("cards") or []
    ts = [turn for turn in turns(lines)]
    scored = []
    for t in ts:
        sec = (t["t_end"] - t["t"]) if isinstance(t.get("t"), (int, float)) and isinstance(t.get("t_end"), (int, float)) else None
        scored.append(score_turn(t["q"], t["answer"], _prep_for(t["q"], cards), sec))
    base = practice_free_stats(lines)
    ans = [s for s in scored if s["axes"]["answered"]]
    avg = round(sum(s["score"] for s in ans) / len(ans)) if ans else None
    pats = {k: round(sum(1 for s in ans if s["axes"][k]) / len(ans), 2) for k in
            ("headline_first", "star", "length_ok", "specific", "ownership", "low_fillers", "no_hedging")} if ans else {}
    landed = [s["question"] for s in scored if s["landed"]]
    missed = [{"question": s["question"], "notes": s["notes"]} for s in scored if not s["landed"]]
    return {"id": call.get("id", ""), "title": call.get("title", ""), "event_id": call.get("event_id", ""),
            "tracker_row": call.get("tracker_row", ""), "built_at": time.time(), "questions": len(scored),
            "answered": len(ans), "avg_score": avg, "talk_ratio_me": base["talk_ratio_me"], "words_me": base["words_me"],
            "patterns": pats, "landed": landed, "missed": missed, "turns": scored,
            "summary": _summary(len(scored), len(ans), avg, landed, missed, pats)}


def practice_free_stats(lines: list[dict]) -> dict:
    mw = tw = 0
    for l in lines:
        sp = str(l.get("speaker") or l.get("ch") or "").upper()
        n = len(practice._words(str(l.get("text") or "")))
        if sp == "ME":
            mw += n
        elif sp == "THEM":
            tw += n
    return {"talk_ratio_me": round(mw / (mw + tw), 2) if mw + tw else None, "words_me": mw, "words_them": tw}


def _summary(nq: int, na: int, avg, landed, missed, pats) -> str:
    if not nq:
        return "No questions heard on this call."
    s = f"{nq} question(s), {na} answered, average answer score {avg if avg is not None else 'n/a'}/100; {len(landed)} landed, {len(missed)} did not."
    weak = sorted(pats.items(), key=lambda kv: kv[1])[:2]
    if weak and weak[0][1] < 0.6:
        s += " Weakest: " + ", ".join(f"{k.replace('_', ' ')} ({int(v * 100)}%)" for k, v in weak) + "."
    return s


# ---------- store ----------

def _dir(d: Path) -> Path:
    return Path(d) / "insights"


def save(d: Path, analysis: dict) -> None:
    f = _dir(d) / f"{analysis['id']}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    cur = load(d, analysis["id"]) or {}
    for k in ("outcome", "outcome_at", "tracker_row"):    # a re-run keeps what Tyler/the tracker already recorded
        if cur.get(k) and not analysis.get(k):
            analysis[k] = cur[k]
    analysis.setdefault("outcome", "pending")
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(analysis))
    tmp.replace(f)


def load(d: Path, rid: str) -> dict | None:
    try:
        return json.loads((_dir(d) / f"{re.sub(r'[^a-z0-9_-]', '', str(rid).lower())[:60]}.json").read_text())
    except (OSError, ValueError):
        return None


def set_outcome(d: Path, rid: str, outcome: str, tracker_row: str = "") -> dict | None:
    if outcome not in OUTCOMES:
        raise ValueError("outcome must be pass, fail or pending")
    a = load(d, rid)
    if not a:
        return None
    a["outcome"], a["outcome_at"] = outcome, time.time()
    if tracker_row:
        a["tracker_row"] = tracker_row
    save(d, a)
    return a


def all_analyses(d: Path) -> list[dict]:
    out = []
    for f in sorted(_dir(d).glob("*.json"), reverse=True) if _dir(d).is_dir() else []:
        try:
            out.append(json.loads(f.read_text()))
        except (OSError, ValueError):
            pass
    return out


def dashboard(d: Path) -> dict:
    """One row per call plus, per answer pattern, the pass rate of calls that had it vs lacked it (decided calls only)."""
    rows = all_analyses(d)
    decided = [r for r in rows if r.get("outcome") in ("pass", "fail") and r.get("patterns")]
    corr = {}
    for k in ("headline_first", "star", "length_ok", "specific", "ownership", "low_fillers", "no_hedging"):
        has = [r for r in decided if r["patterns"].get(k, 0) >= 0.6]
        lack = [r for r in decided if r["patterns"].get(k, 0) < 0.6]
        rate = lambda g: round(sum(1 for r in g if r["outcome"] == "pass") / len(g), 2) if g else None  # noqa: E731
        corr[k] = {"with": len(has), "pass_rate_with": rate(has), "without": len(lack), "pass_rate_without": rate(lack)}
    return {"calls": [{"id": r["id"], "title": r.get("title", ""), "avg_score": r.get("avg_score"), "questions": r.get("questions"),
                       "talk_ratio_me": r.get("talk_ratio_me"), "outcome": r.get("outcome", "pending"),
                       "tracker_row": r.get("tracker_row", ""), "summary": r.get("summary", "")} for r in rows],
            "decided": len(decided), "passed": sum(1 for r in decided if r["outcome"] == "pass"),
            "correlation": corr}


# ---------- outcome from the next email ----------
_PASS = re.compile(r"\b(next (round|step|interview)|move(d)? forward|schedule (a|your|an)|invite[ds]?|offer|congratulations|pleased to|we'd like to)\b", re.I)
_FAIL = re.compile(r"\b(unfortunately|not (be )?(moving|proceeding)|will not be|decided to (pursue|move forward with) other|other candidates|regret to|not selected|no longer (being )?considered)\b", re.I)


def classify_email(subject: str, body: str) -> str:
    """'pass' | 'fail' | '' from an invite/rejection email. A rejection phrase wins over a pass phrase ('we'd like to ... but')."""
    t = f"{subject}\n{body}"[:6000]
    if _FAIL.search(t):
        return "fail"
    return "pass" if _PASS.search(t) else ""


def match_call(d: Path, sender: str, subject: str, body: str) -> dict | None:
    """The newest pending analysis whose tracker_row or title is named in the email (or its sender domain)."""
    hay = f"{sender} {subject} {body[:4000]}".lower()
    for a in all_analyses(d):    # newest first
        if a.get("outcome", "pending") != "pending":
            continue
        keys = [str(a.get("tracker_row") or "").lower(), re.sub(r"\b(interview|call|screen)\b", "", str(a.get("title") or "").lower()).strip()]
        if any(len(k) >= 3 and k in hay for k in keys):
            return a
    return None


def apply_email(d: Path, sender: str, subject: str, body: str) -> dict | None:
    out = classify_email(subject, body)
    a = match_call(d, sender, subject, body) if out else None
    return set_outcome(d, a["id"], out) if a else None
