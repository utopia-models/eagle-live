"""Cross-call memory (UTO-18114, ask 10153): the context of every past call, in the background of the one that is open.

Tyler, 2026-12-10: "based on all of the interviews and calls and client calls that I have, if we can master it and basically have
it set up where we have context in the background". The brief is the context of THIS call (architecture section 4); this is the
context of ALL the others: every recorded call (DATA/calls/<id>.jsonl, callrec.py) is cut into pairs "THEM asked -> what ME said
next", indexed in memory, and the open call's latest THEM question is matched against it, so the window, the copilot and Agent
Eagle can see "last time you were asked this, you said ...", with the call it came from.

No model, no service, no download: a TF-IDF cosine index (the same method as prepgen/retrieve.py), rebuilt only when a recording
file changes (size + mtime signature). A pair from the same calendar event (the same person's earlier call) gets a 1.5x boost;
the open call's own recording is never returned (it is already on screen).

Prior art: TF-IDF cosine retrieval | https://en.wikipedia.org/wiki/Tf%E2%80%93idf | copy
"""
from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

import callrec

_TOK = re.compile(r"[a-z0-9$']+")
_STOP = frozenset("the a an and or to of in on for with is are was were be been i you it that this my me at as do did your we our "
                  "so um uh like just can could would will what how why who when where which there here they them their have has "
                  "had about from into if then than but not no yes okay ok yeah".split())
MIN_SCORE = 0.18
SAME_EVENT_BOOST = 1.5
MAX_ANSWER = 600
_cache: dict = {"sig": None, "pairs": [], "bags": [], "df": Counter()}


# Words a caller uses for one thing fold into one token, so "what is the price" finds "how much does it cost" (no model needed).
_SYN = {w: g.split()[0] for g in (
    "price cost costs pricing priced rate rates fee fees charge charges budget much expensive cheap quote",
    "differ different difference differs differentiate compare compared comparison versus vs unlike unique",
    "seat seats user users license licenses licence",
    "start starting begin onboard onboarding kickoff",
    "timeline long weeks deadline when soon",
    "experience background yourself career",
) for w in g.split()}


def _norm(w: str) -> str:
    if w in _SYN:
        return _SYN[w]
    if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    return _SYN.get(w, w)


def tokens(t: str) -> list[str]:
    return [_norm(w) for w in _TOK.findall((t or "").lower()) if w not in _STOP and len(w) > 1]


def pairs_of(call: dict) -> list[dict]:
    """A recorded call -> [{rec, title, event_id, started_at, asked, said}]: each THEM line with a question mark, and the ME lines
    that follow it up to the next THEM question (a THEM line without one, "mm-hm", does not end the answer)."""
    lines = [l for l in call.get("lines", []) if l.get("text")]
    out = []
    for i, l in enumerate(lines):
        if l.get("speaker") != "THEM" or "?" not in l["text"]:
            continue
        said = []
        for x in lines[i + 1:]:
            if x.get("speaker") == "THEM" and "?" in x["text"]:
                break
            if x.get("speaker") == "ME":
                said.append(x["text"].strip())
        if said:
            out.append({"rec": call.get("id", ""), "title": call.get("title", ""), "event_id": call.get("event_id", ""),
                        "started_at": call.get("started_at"), "asked": l["text"].strip()[:400],
                        "said": " ".join(said)[:MAX_ANSWER]})
    return out


def _index(d: Path) -> None:
    files = sorted(d.glob("*.jsonl")) if d.is_dir() else []
    sig = tuple((f.name, f.stat().st_size, f.stat().st_mtime_ns) for f in files)
    if _cache["sig"] == sig:
        return
    pairs = [p for f in files for p in pairs_of(callrec.load(d, f.stem) or {})]
    bags = [Counter(tokens(p["asked"]) + tokens(p["asked"]) + tokens(p["said"])) for p in pairs]   # the question counts double
    _cache.update(sig=sig, pairs=pairs, bags=bags, df=Counter(w for b in bags for w in b))


def stats(d: Path) -> dict:
    _index(d)
    return {"calls": len(_cache["sig"] or ()), "pairs": len(_cache["pairs"])}


def recall(d: Path, question: str, k: int = 3, exclude_rec: str = "", event_id: str = "") -> list[dict]:
    """The k past answers closest to `question`, best first, each {asked, said, title, rec, started_at, score, same_event}."""
    _index(d)
    q = Counter(tokens(question))
    pairs, bags, df = _cache["pairs"], _cache["bags"], _cache["df"]
    if not q or not pairs:
        return []
    n = len(pairs)
    idf = lambda w: math.log((n + 1) / (df.get(w, 0) + 1)) + 1  # noqa: E731
    qv = {w: c * idf(w) for w, c in q.items()}
    qn = math.sqrt(sum(v * v for v in qv.values())) or 1.0
    hits = []
    for p, b in zip(pairs, bags):
        if exclude_rec and p["rec"] == exclude_rec:
            continue
        dv = {w: c * idf(w) for w, c in b.items()}
        dn = math.sqrt(sum(v * v for v in dv.values())) or 1.0
        s = sum(v * dv.get(w, 0) for w, v in qv.items()) / (qn * dn)
        same = bool(event_id and p["event_id"] == event_id)
        if same:
            s *= SAME_EVENT_BOOST
        if s >= MIN_SCORE:
            hits.append({**{x: p[x] for x in ("asked", "said", "title", "rec", "started_at")}, "score": round(s, 3), "same_event": same})
    hits.sort(key=lambda h: -h["score"])
    seen, out = set(), []
    for h in hits:   # one answer per past question text: the same question asked on two calls shows the best one
        key = h["asked"].lower()
        if key not in seen:
            seen.add(key)
            out.append(h)
        if len(out) >= k:
            break
    return out


def last_question(transcript: list[dict]) -> str:
    """The open call's latest THEM line with a question mark (final or interim), or ''."""
    for l in reversed(transcript):
        if l.get("speaker") == "THEM" and "?" in (l.get("text") or ""):
            return l["text"]
    return ""
