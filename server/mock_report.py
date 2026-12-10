"""The mock room's debrief: scored ONCE, after the last question (the interviewer never reveals standing mid-session).
Delivery numbers come from the recorded turns and always show. The verdict, the five-criterion rubric (Structure, Specificity, Ownership, Relevance,
Story Fit), the quoted evidence, the replay coaching and the biggest gaps come from one model call against the candidate's OWN story bank
(shape: Hello Interview's report, Google's 1-4 rubric, Final Round's re-drill targets). No model = said so, no scores. A quote that is not a
substring of what he actually said is dropped, never shown."""
from __future__ import annotations

import re
import time

import mock_llm

VERDICTS = ("Strong No Hire", "Lean No Hire", "Mixed", "Lean Hire", "Strong Hire")
CRITERIA = ("structure", "specificity", "ownership", "relevance", "story_fit")
LABELS = {"structure": "Structure", "specificity": "Specificity", "ownership": "Ownership", "relevance": "Relevance", "story_fit": "Story fit"}
_norm = lambda s: re.sub(r"[^a-z0-9 ]+", "", re.sub(r"\s+", " ", (s or "").lower())).strip()   # noqa: E731


def delivery(turns: list[dict]) -> dict:
    ans = [t for t in turns if t.get("answer")]
    secs = sum(t["seconds"] for t in ans)
    words = sum(t["delivery"]["words"] for t in ans)
    fillers: dict = {}
    for t in ans:
        for k, n in t["delivery"]["fillers"]["by_word"].items():
            fillers[k] = fillers.get(k, 0) + n
    return {"answers": len(ans), "avg_seconds": round(secs / len(ans), 1) if ans else 0, "wpm": round(words / secs * 60) if secs >= 1 else 0,
            "fillers": {"count": sum(fillers.values()), "by_word": fillers},
            "in_band": sum(1 for t in ans if 30 <= t["seconds"] <= 90), "too_short": sum(1 for t in ans if t["seconds"] < 30),
            "too_long": sum(1 for t in ans if t["seconds"] > 90)}


def _transcript(run: dict) -> str:
    out = []
    for q in run["questions"]:
        story = run["stories"].get(q.get("story")) or {}
        out.append(f"### {q['id']} [{q.get('theme') or ''}] {q['q']}\nSTORY RECORD: {story.get('title', '')}: {story.get('summary', '')}")
        out += [f"{'INTERVIEWER' if t['kind'] == 'followup' else 'ASKED'}: {t['asked']}\nCANDIDATE ({t['seconds']} s): {t['answer']}" for t in run["turns"] if t["qid"] == q["id"]]
    return "\n".join(out)


def prompt(run: dict) -> str:
    return (
        "You are grading a recorded AI-interview practice. Grade only what the candidate SAID, against his own story record (ground truth; a claim that "
        "contradicts it is wrong however confident).\n"
        f"Rubric, each 1-4 (1 weak, 4 strong): {', '.join(CRITERIA)}. structure = situation/task/action/result in order; specificity = numbers, named systems; "
        "ownership = what HE did (I) versus we; relevance = answers the question asked; story_fit = used the right story from his record.\n"
        f"Verdict, one of: {' | '.join(VERDICTS)}, for a software engineer / AI evaluation contractor.\n"
        "For every criterion give ONE evidence quote copied EXACTLY from a CANDIDATE line (empty string if none) and a note under 20 words.\n"
        "gaps: at most 3 themes to drill, each {theme (exactly one of the bracketed themes below), note}. moments: at most 3 {qid, quote (exact), fix (one better "
        "sentence built ONLY from facts in the story record, rounded numbers, headline first)}.\n\n" + _transcript(run) +
        '\n\nReply with only JSON: {"verdict": "...", "why": "one sentence", "criteria": {"structure": {"score": 1, "quote": "", "note": ""}, ...}, '
        '"gaps": [{"theme": "", "note": ""}], "moments": [{"qid": "", "quote": "", "fix": ""}]}')


def clean(d: dict, run: dict) -> dict:
    said = _norm(" ".join(t["answer"] for t in run["turns"]))
    ok_quote = lambda q: q if q and _norm(q) and _norm(q) in said else ""   # noqa: E731
    v = str(d.get("verdict") or "")
    verdict = next((x for x in VERDICTS if x.lower() == v.lower()), None)
    crit = {}
    for k in CRITERIA:
        c = (d.get("criteria") or {}).get(k) or {}
        try:
            sc = int(c.get("score"))
        except (TypeError, ValueError):
            raise mock_llm.LLMUnavailable(f"model reply had no score for {k}")
        if not 1 <= sc <= 4:
            raise mock_llm.LLMUnavailable(f"score out of range for {k}")
        crit[k] = {"label": LABELS[k], "score": sc, "quote": ok_quote(str(c.get("quote") or "")), "note": str(c.get("note") or "")[:160]}
    if not verdict:
        raise mock_llm.LLMUnavailable("model reply had no valid verdict")
    themes = {q.get("theme") for q in run["questions"] if q.get("theme")}
    gaps = [{"theme": g["theme"], "note": str(g.get("note") or "")[:160]} for g in (d.get("gaps") or []) if isinstance(g, dict) and g.get("theme") in themes][:3]
    qids = {q["id"] for q in run["questions"]}
    moments = [{"qid": m["qid"], "quote": ok_quote(str(m.get("quote") or "")), "fix": str(m.get("fix") or "")[:240]}
               for m in (d.get("moments") or []) if isinstance(m, dict) and m.get("qid") in qids and m.get("fix")][:3]
    return {"verdict": verdict, "why": str(d.get("why") or "")[:200], "criteria": crit, "gaps": gaps, "moments": moments}


async def build(run: dict) -> dict:
    """-> the report dict, saved by the caller. Delivery always; the rest only if the model answered."""
    rep = {"at": time.time(), "delivery": delivery(run.get("turns", [])), "scored": False}
    if not any(t.get("answer") for t in run.get("turns", [])):
        rep["error"] = "no answers were recorded, nothing to score"
        return rep
    try:
        rep.update(clean(mock_llm.parse_json(await mock_llm.ask(prompt(run), 150)), run), scored=True)
    except mock_llm.LLMUnavailable as e:
        rep["error"] = f"not scored: {e}"
    return rep
