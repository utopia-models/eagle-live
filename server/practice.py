"""Practice mode: a mock AI interviewer with a scored replay (length, filler words, STAR structure). Pure functions, no I/O
beyond the pack/score files the routes pass in. Metrics follow Yoodli's replay card (kit voice-mock-interview-practice)."""
from __future__ import annotations

import re

FILLERS = ("um", "uh", "er", "ah", "like", "you know", "i mean", "sort of", "kind of", "basically", "actually", "literally")
STAR_WORDS = {
    "situation": ("when", "at the time", "we had", "i was", "the project", "context", "background", "our team", "while working"),
    "task": ("goal", "needed to", "had to", "responsible", "my job", "the task", "challenge", "objective", "asked to"),
    "action": ("i built", "i wrote", "i designed", "i implemented", "i added", "i fixed", "i chose", "i led", "i used", "i ran", "i created", "i debugged", "i measured"),
    "result": ("result", "as a result", "reduced", "increased", "improved", "shipped", "saved", "%", "faster", "passed", "launched", "resulting"),
}
GOOD_S = (60, 90)   # seconds: the STAR answer length in the prep packs

DEFAULT_PACKS = {
    "alignerr": [
        "Tell me about a project where you evaluated or tested AI model output.",
        "Describe a time you found a subtle bug in code that looked correct.",
        "How do you decide whether a model's code answer is correct, not just plausible?",
    ],
}


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def count_fillers(text: str) -> dict[str, int]:
    t = " " + " ".join(_words(text)) + " "
    out = {}
    for f in FILLERS:
        n = len(re.findall(r"(?<= )" + re.escape(f) + r"(?= )", t))
        if n:
            out[f] = n
    return out


def star_parts(text: str) -> dict[str, bool]:
    t = (text or "").lower()
    return {p: any(k in t for k in ks) for p, ks in STAR_WORDS.items()}


def score_answer(text: str, seconds: float) -> dict:
    w = _words(text)
    fillers = count_fillers(text)
    n_fill = sum(fillers.values())
    star = star_parts(text)
    missing = [p for p, ok in star.items() if not ok]
    wpm = round(len(w) / (seconds / 60), 0) if seconds and seconds > 0 else None
    notes = []
    if seconds < GOOD_S[0]:
        notes.append(f"short: aim for {GOOD_S[0]}-{GOOD_S[1]} s")
    elif seconds > GOOD_S[1] + 30:
        notes.append(f"long: aim for {GOOD_S[0]}-{GOOD_S[1]} s")
    if n_fill and w and n_fill / len(w) > 0.03:
        notes.append("too many filler words")
    if missing:
        notes.append("missing STAR part: " + ", ".join(missing))
    pts = 100 - 25 * len(missing)
    pts -= 0 if GOOD_S[0] <= seconds <= GOOD_S[1] + 30 else 10
    pts -= min(15, 3 * n_fill)
    return {"seconds": round(float(seconds), 1), "words": len(w), "wpm": wpm, "fillers": fillers, "filler_count": n_fill,
            "star": star, "star_missing": missing, "notes": notes, "score": max(0, int(pts))}


def score_card(session: dict) -> dict:
    ans = [a for a in session.get("answers", []) if a]
    per = [{"q": a["q"], **score_answer(a["text"], a["seconds"])} for a in ans]
    gaps: dict[str, int] = {}
    for p in per:
        for m in p["star_missing"]:
            gaps[m] = gaps.get(m, 0) + 1
    n = len(per)
    return {"id": session["id"], "venue": session["venue"], "mode": "practice", "questions": len(session["questions"]),
            "answered": n, "total_seconds": round(sum(p["seconds"] for p in per), 1),
            "avg_seconds": round(sum(p["seconds"] for p in per) / n, 1) if n else 0,
            "fillers": sum(p["filler_count"] for p in per), "star_gaps": gaps,
            "score": round(sum(p["score"] for p in per) / n) if n else 0, "answers": per}
