"""Live call analysis: metrics and nudges computed from the call's transcript while the call is still going.

analyze(lines, now) is a pure function of the transcript lines ({id, t, speaker ME|THEM, text, final}); nothing is stored and
nothing calls a model, so it is fast enough to run on every GET /calls/analysis or /calls/state poll (a few ms for 300 lines).
It reports: who is talking (talk ratio, whole call and last WINDOW_S), pace, the running monologue, silence, questions (open vs
closed, unanswered), filler rate, signals from THEM (buying, objection, pricing, competitor, timeline, next step, stakeholder),
a rolling tone of THEM, and `alerts`: short live nudges, each with a stable code so a UI can show one once.
"""
from __future__ import annotations

import re

import practice

WINDOW_S = 120.0
MONOLOGUE_WARN_WORDS = 110      # ~45 s of speech
MONOLOGUE_WARN_S = 45.0
SILENCE_WARN_S = 8.0
RATIO_WARN = 0.65
FILLER_WARN = 0.04
MIN_WORDS = 40                  # no ratio alert before there is anything to measure

SIGNALS: dict[str, re.Pattern] = {k: re.compile(v, re.I) for k, v in {
    "buying": r"\b(sounds (good|great)|love (it|that|this)|that makes sense|how (do|would) we (get started|start|sign)|send (me|over) (the )?(proposal|contract|agreement|invoice)|let'?s (do|move forward|go ahead)|we(?:'?re| are) (interested|ready)|when can (you|we) start|sign up|i(?:'?m| am) in)\b",
    "objection": r"\b(too expensive|(a bit|kind of|pretty) (pricey|steep)|can'?t afford|not (sure|convinced)|not a (priority|fit)|already (have|use|using|work with)|we(?:'?re| are) (happy|good) with|doesn'?t (work|fit)|worried (about|that)|concern(ed|s)?|hesitant|skeptical|don'?t (see|think|need)|no budget|not (right )?now|bad timing)\b",
    "pricing": r"(\$\s?\d|\b(price|pricing|cost|costs|budget|quote|rate|rates|fee|fees|per month|a month|monthly|retainer|discount)\b)",
    "competitor": r"\b(competitor|alternative|other (vendors?|agenc(y|ies)|options|companies)|compared? to|versus|vs\.?|salesloft|gong|chorus|salesken|saleseq|teams copilot|fireflies|otter|zoom iq|hubspot|salesforce)\b",
    "timeline": r"\b(by (the )?(end of|next|this)|next (week|month|quarter)|this (week|month|quarter)|deadline|asap|urgent(ly)?|right away|(in|within) \d+ (days?|weeks?|months?)|q[1-4]|before (the )?(holidays|summer|launch))\b",
    "next_step": r"\b(next steps?|follow[- ]up|send (me|over)|schedule|book (a|the)|calendar|loop in|circle back|get back to (you|me)|talk (again|next)|another call|demo|trial|pilot)\b",
    "stakeholder": r"\b(my (boss|manager|partner|cofounder|co-founder|team|board|ceo|cto|cfo)|decision[- ]maker|(need|have) to (check|ask|run it by|talk to)|sign[- ]?off|approval|approve|legal|procurement)\b",
}.items()}

POS = frozenset("great good love excellent perfect awesome amazing helpful interested excited yes sure definitely absolutely agree exactly nice impressive fantastic happy clear".split())
NEG = frozenset("no not never problem issue worried concern concerned expensive confusing unclear frustrated difficult hard slow bad wrong unsure doubt risky pricey annoying waste cant dont wont isnt doesnt".split())
OPEN_Q = re.compile(r"^\W*(what|how|why|who|where|when|which|tell me|walk me|describe|help me understand|talk me through)\b", re.I)
SENT = re.compile(r"[^.!?]*[.!?]+|[^.!?]+$")


def _w(text: str) -> list[str]:
    return practice._words(text)


def _questions(text: str) -> list[str]:
    return [s.strip() for s in SENT.findall(text) if s.strip().endswith("?")]


def _turns(lines: list[dict]) -> list[dict]:
    """Merge consecutive lines of one speaker into turns: {speaker, t0, t1, words, text}."""
    turns: list[dict] = []
    for l in lines:
        t = l.get("t") if isinstance(l.get("t"), (int, float)) else 0.0
        n = len(_w(l.get("text", "")))
        if turns and turns[-1]["speaker"] == l.get("speaker"):
            x = turns[-1]
            x["t1"], x["words"] = max(x["t1"], t), x["words"] + n
            x["text"] += " " + l.get("text", "")
        else:
            turns.append({"speaker": l.get("speaker"), "t0": t, "t1": t, "words": n, "text": l.get("text", "")})
    return turns


def _ratio(me: int, them: int):
    return round(me / (me + them), 2) if me + them else None


def _tone(text: str):
    ws = _w(text)
    pos, neg = sum(w in POS for w in ws), sum(w in NEG for w in ws)
    if not ws or pos + neg == 0:
        return {"score": 0.0, "label": "neutral", "pos": pos, "neg": neg}
    s = round((pos - neg) / (pos + neg) * min(1.0, (pos + neg) / 4), 2)
    return {"score": s, "label": "positive" if s > 0.25 else "negative" if s < -0.25 else "neutral", "pos": pos, "neg": neg}


def analyze(lines: list[dict], now: float) -> dict:
    fin = [l for l in lines if l.get("text")]
    done = [l for l in fin if l.get("final")]
    mine = [l for l in done if l.get("speaker") == "ME"]
    theirs = [l for l in done if l.get("speaker") == "THEM"]
    mw = sum(len(_w(l["text"])) for l in mine)
    tw = sum(len(_w(l["text"])) for l in theirs)
    recent = [l for l in done if now - l.get("t", 0) <= WINDOW_S]
    rmw = sum(len(_w(l["text"])) for l in recent if l.get("speaker") == "ME")
    rtw = sum(len(_w(l["text"])) for l in recent if l.get("speaker") == "THEM")

    turns = _turns(fin)          # interim lines count for the running turn
    cur = turns[-1] if turns else None
    last_t = max((l.get("t", 0) for l in fin), default=None)
    silence = round(now - last_t, 1) if last_t else None
    mono = None
    if cur:
        dur = max(0.0, now - cur["t0"]) if cur["speaker"] and (fin and not fin[-1].get("final")) else max(0.0, cur["t1"] - cur["t0"])
        mono = {"speaker": cur["speaker"], "words": cur["words"], "seconds": round(dur, 1)}

    # pace: words per minute of each side over the span of its own lines
    def wpm(ls):
        ts = [l["t"] for l in ls if isinstance(l.get("t"), (int, float))]
        w = sum(len(_w(l["text"])) for l in ls)
        return round(w / ((max(ts) - min(ts)) / 60)) if len(ts) > 1 and max(ts) - min(ts) >= 15 else None

    # questions
    q_me = [q for l in mine for q in _questions(l["text"])]
    q_them = [(i, q) for i, l in enumerate(done) if l.get("speaker") == "THEM" for q in _questions(l["text"])]
    unanswered = []
    for i, l in enumerate(done):
        if l.get("speaker") == "THEM" and _questions(l["text"]) and not any(x.get("speaker") == "ME" for x in done[i + 1:i + 3]):
            unanswered.append(_questions(l["text"])[-1][:200])
    open_q = sum(bool(OPEN_Q.match(q)) for q in q_me)

    fillers = practice.count_fillers(" ".join(l["text"] for l in mine))
    n_fill = sum(fillers.values())

    # signals from THEM: counts and the last quote of each
    signals: dict[str, dict] = {}
    for k, rx in SIGNALS.items():
        hits = [l["text"] for l in theirs if rx.search(l["text"])]
        if hits:
            m = rx.search(hits[-1])
            signals[k] = {"count": len(hits), "last": hits[-1][:200], "match": m.group(0) if m else ""}
    them_recent = " ".join(l["text"] for l in theirs if now - l.get("t", 0) <= WINDOW_S)
    tone_now, tone_all = _tone(them_recent), _tone(" ".join(l["text"] for l in theirs))

    # alerts: short live nudges, stable `code`, `severity` info|warn
    alerts: list[dict] = []
    def alert(code, sev, msg):
        alerts.append({"code": code, "severity": sev, "message": msg})
    if cur and cur["speaker"] == "ME" and (cur["words"] >= MONOLOGUE_WARN_WORDS or (mono and mono["seconds"] >= MONOLOGUE_WARN_S)):
        alert("monologue", "warn", f"you have been talking {int(mono['seconds'])} s: ask a question")
    if rmw + rtw >= MIN_WORDS and rmw / (rmw + rtw) > RATIO_WARN:
        alert("talk_ratio", "warn", f"you are at {round(100 * rmw / (rmw + rtw))}% of the last 2 minutes: hand it back")
    if mw >= MIN_WORDS and n_fill / mw > FILLER_WARN:
        alert("fillers", "info", f"{round(100 * n_fill / mw)}% of your words are fillers")
    if unanswered and fin and fin[-1].get("speaker") == "ME" and fin[-1].get("final"):
        pass
    elif unanswered and silence is not None and silence >= 3:
        alert("unanswered", "warn", f"they asked: {unanswered[-1]}")
    if silence is not None and silence >= SILENCE_WARN_S and not (fin and not fin[-1].get("final")):
        alert("silence", "info", f"{int(silence)} s of silence")
    if "objection" in signals and (cur and cur["speaker"] == "THEM" or signals["objection"]["last"] == (theirs[-1]["text"] if theirs else "")):
        alert("objection", "warn", f"objection: \"{signals['objection']['match']}\": acknowledge, then ask what is behind it")
    if "buying" in signals and theirs and signals["buying"]["last"] == theirs[-1]["text"]:
        alert("buying", "info", f"buying signal: \"{signals['buying']['match']}\": propose the next step")
    if "pricing" in signals and theirs and signals["pricing"]["last"] == theirs[-1]["text"]:
        alert("pricing", "info", "they raised price: anchor on value before the number")
    if "competitor" in signals and theirs and signals["competitor"]["last"] == theirs[-1]["text"]:
        alert("competitor", "info", f"they mentioned \"{signals['competitor']['match']}\": ask what they like about it")
    if tone_now["label"] == "negative":
        alert("tone", "warn", "their tone turned negative: check in")
    if rmw + rtw >= MIN_WORDS and q_them == [] and not q_me and len(done) >= 6:
        alert("no_questions", "info", "no questions asked on either side yet: discover before you pitch")

    # engagement: 0-100 from their share of talk, their questions, buying vs objection signals and tone
    eng = 50
    if rmw + rtw >= MIN_WORDS:
        eng += round(20 * (rtw / (rmw + rtw) - 0.4) / 0.4)
    eng += min(10, 3 * len(q_them)) + 8 * min(2, signals.get("buying", {}).get("count", 0)) - 8 * min(2, signals.get("objection", {}).get("count", 0))
    eng += round(10 * tone_all["score"])
    eng = max(0, min(100, eng))

    return {
        "lines": len(done), "words_me": mw, "words_them": tw,
        "talk_ratio_me": _ratio(mw, tw), "talk_ratio_me_recent": _ratio(rmw, rtw), "window_s": WINDOW_S,
        "wpm_me": wpm(mine), "wpm_them": wpm(theirs),
        "speaking_now": cur["speaker"] if cur and fin and not fin[-1].get("final") else None,
        "running_turn": mono, "silence_s": silence,
        "questions": {"me": len(q_me), "me_open": open_q, "them": len(q_them), "unanswered": unanswered[-3:]},
        "fillers": fillers, "filler_rate": round(n_fill / mw, 3) if mw else None,
        "signals": signals, "tone_them": {"now": tone_now, "call": tone_all}, "engagement": eng,
        "alerts": alerts,
    }
