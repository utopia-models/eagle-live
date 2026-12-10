"""The resource-kit client (UTO-11765): Vizier pulls question-type guidance from the kit, never from the user's notes.

An entry is the kit's `interview_prep` shape: id, qtypes[], structure[], slots[{name,from,hint}], examples[{text,source}], rules[], sources[].
Where it comes from, first hit wins:
  VIZIER_KIT_JSON  a file holding {"entries": [...]} or a list of entries (a kit export)
  VIZIER_KIT_MAP   a resource-kit map.yaml: every entry with `domain: interview_prep` is read (needs PyYAML)
  the snapshot beside this file (kit.json, refreshed by scripts/kit-sync.py); always present, so a fresh install works offline
Per-kind word bands and the logistics flag are Vizier's own gate settings and stay in the snapshot's `kinds`."""
from __future__ import annotations

import json
import os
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


def entries() -> list[dict]:
    live: list[dict] = []
    try:
        if os.environ.get("VIZIER_KIT_JSON"):
            d = json.loads(Path(os.environ["VIZIER_KIT_JSON"]).read_text())
            live = d if isinstance(d, list) else d.get("entries", [])
        elif os.environ.get("VIZIER_KIT_MAP"):
            live = _from_map(os.environ["VIZIER_KIT_MAP"])
    except (OSError, ValueError, ImportError):
        live = []   # an unreadable live kit falls back to the snapshot, never to nothing
    by_id = {e["id"]: e for e in SNAP["entries"]}
    for e in live:
        by_id[e["id"]] = {**by_id.get(e["id"], {}), **{k: v for k, v in e.items() if v}}
    return list(by_id.values())


def entry_for(kind: str) -> dict:
    """The kit entry that governs a question kind: one that lists the kind in qtypes, else the snapshot's default for the kind."""
    es = entries()
    for e in es:
        if kind in (e.get("qtypes") or []):
            return e
    want = SNAP["kinds"][kind]["entry"]
    return next(e for e in es if e["id"] == want)


def bands() -> dict:
    return SNAP["kinds"]
