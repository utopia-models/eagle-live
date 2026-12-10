"""Retrieval over the kit's example answers (UTO-11765): the generator imitates the best few real examples for a question, and an answer
must say which ones it followed. No model download and no service: a local TF-IDF cosine index over the kit entries' `examples`, built
in memory from kitclient.entries() (the entries are the index source; scripts/kit-sync.py refreshes them). With no examples in the kit,
retrieval returns [] and the answer follows the kit structure alone (the card then says 'from: kit structure', never an invented source)."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from . import kitclient

_TOK = re.compile(r"[a-z0-9']+")
_STOP = {"the", "a", "an", "and", "or", "to", "of", "in", "on", "for", "with", "is", "are", "was", "i", "you", "it", "that", "this", "my", "me", "at", "as", "be", "do", "did", "your"}


@dataclass(frozen=True)
class Hit:
    id: str
    text: str
    source: str
    entry: str
    score: float


def tokens(t: str) -> list[str]:
    return [w for w in _TOK.findall((t or "").lower()) if w not in _STOP and len(w) > 1]


def docs() -> list[dict]:
    out = []
    for e in kitclient.entries():
        for i, x in enumerate(e.get("examples") or []):
            if x.get("text") and str(x.get("source", "")).startswith("http"):
                out.append({"id": f"{e['id']}#{i + 1}", "entry": e["id"], "qtypes": e.get("qtypes") or [], "text": x["text"], "source": x["source"],
                            "q": x.get("question", "")})
    return out


def retrieve(question: str, kind: str, k: int = 4, entry_id: str = "") -> list[Hit]:
    """Top k examples by TF-IDF cosine of (question + kind) against example question + text; examples of the same qtype get a 1.5x boost."""
    ds = docs()
    if not ds:
        return []
    bags = [Counter(tokens(d["q"] + " " + d["text"])) for d in ds]
    df = Counter(w for b in bags for w in b)
    n = len(ds)
    idf = lambda w: math.log((n + 1) / (df.get(w, 0) + 1)) + 1  # noqa: E731
    q = Counter(tokens(question + " " + kind.replace("_", " ")))
    qv = {w: c * idf(w) for w, c in q.items()}
    qn = math.sqrt(sum(v * v for v in qv.values())) or 1.0
    hits = []
    for d, b in zip(ds, bags):
        dv = {w: c * idf(w) for w, c in b.items()}
        dn = math.sqrt(sum(v * v for v in dv.values())) or 1.0
        s = sum(v * dv.get(w, 0) for w, v in qv.items()) / (qn * dn)
        if kind in d["qtypes"]:
            s *= 1.5
        if entry_id and d["entry"] == entry_id:
            s *= 2.0   # the entry that governs this question
        if s > 0:
            hits.append(Hit(d["id"], d["text"], d["source"], d["entry"], round(s, 4)))
    return sorted(hits, key=lambda h: -h.score)[:k]
