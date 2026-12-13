"""The resource-kit client (UTO-11765): Eagle Live pulls question-type guidance from the kit, never from the user's notes.

An entry is the kit's `interview_prep` shape: id, qtypes[], structure[], slots[{name,from,hint}], examples[{text,source}], rules[], sources[].
Where it comes from, first hit wins:
  EAGLE_LIVE_KIT_JSON  a file holding {"entries": [...]} or a list of entries (a kit export)
  EAGLE_LIVE_KIT_MAP   a resource-kit map.yaml: every entry with `domain: interview_prep` is read (needs PyYAML)
  the snapshot beside this file (kit.json, refreshed by scripts/kit-sync.py); always present, so a fresh install works offline
Per-kind word bands and the logistics flag are Eagle Live's own gate settings and stay in the snapshot's `kinds`."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

SNAP = json.loads(Path(__file__).with_name("kit.json").read_text())


def _from_map(path: str) -> list[dict]:
    import yaml
    rows = yaml.safe_load(Path(path).read_text())
    rows = rows if isinstance(rows, list) else (rows or {}).get("entries", [])
    out = []
    for r in rows:
        if r.get("domain") != "interview_prep":
            continue
        docs = ((r.get("pointers") or {}).get("docs")) or r.get("sources") or []
        out.append({"id": r["id"], "qtypes": r.get("qtypes") or ([r["qtype"]] if r.get("qtype") else []), "structure": r.get("structure") or [],
                    "slots": r.get("slots") or [], "examples": r.get("examples") or [], "caveat": r.get("caveat", ""), "sources": docs,
                    "rules": r.get("rules") or [s.strip() for s in str(r.get("what_we_copy", "")).split(". ") if s.strip()]})
    return out


def _live() -> list[dict]:
    live: list[dict] = []
    try:
        if os.environ.get("EAGLE_LIVE_KIT_JSON"):
            d = json.loads(Path(os.environ["EAGLE_LIVE_KIT_JSON"]).read_text())
            live = d if isinstance(d, list) else d.get("entries", [])
        elif os.environ.get("EAGLE_LIVE_KIT_MAP"):
            live = _from_map(os.environ["EAGLE_LIVE_KIT_MAP"])
    except (OSError, ValueError, ImportError):
        live = []   # an unreadable live kit falls back to the snapshot, never to nothing
    return live


def entries() -> list[dict]:
    live = _live()
    by_id = {e["id"]: e for e in SNAP["entries"]}
    for e in live:
        by_id[e["id"]] = {**by_id.get(e["id"], {}), **{k: v for k, v in e.items() if v}}
    return list(by_id.values())


def _bag(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", (t or "").lower()) if len(w) > 2 and w not in _STOP}


_STOP = {"the", "you", "your", "are", "was", "and", "for", "about", "tell", "with", "what", "how", "have", "that", "this", "can", "did", "does"}


def entry_for(kind: str, question: str = "") -> dict:
    """The kit entry for a question: among the entries that list this kind in qtypes, the one whose question_variants overlap the question most
    (Jaccard over content words; ties go to the first). No entry lists the kind -> the snapshot's legacy default for the kind."""
    es = entries()
    live_ids = {e["id"] for e in _live()}
    cands = [e for e in es if kind in (e.get("qtypes") or []) and (e["id"] in live_ids or not any(kind in (x.get("qtypes") or []) for x in es if x["id"] in live_ids))]
    if len(cands) > 1 and question:
        qb = _bag(question)
        def score(e):
            return max((len(qb & _bag(v)) / (len(qb | _bag(v)) or 1) for v in (e.get("variants") or [""])), default=0)
        return max(cands, key=score)
    if cands:
        return cands[0]
    want = SNAP["kinds"][kind]["entry"]
    return next(e for e in es if e["id"] == want)


def bands() -> dict:
    return SNAP["kinds"]
