"""The generator's stamp on a pack (UTO-23051). Prior art: CI build artifacts, deploy only what the pipeline built
(https://martinfowler.com/articles/continuousIntegration.html).

A pack in the user's prep folder is served only if the generator wrote it: it carries {"pack_id", "check_hash"}, where check_hash covers
the pack id, every question, answer and kind, and the name of the check that passed (full-sentence + copy gate). A hand-written file has
no stamp; a hand-edited one no longer matches its hash. Both are refused."""
from __future__ import annotations

import hashlib
import json
import uuid

CHECK = "copy-gate+full-sentence-v1"


def _digest(pack_id: str, pack: dict) -> str:
    body = [[str(q.get("q", "")), str(q.get("a", "")), str(q.get("kind", ""))] for q in pack.get("questions") or [] if isinstance(q, dict)]
    return hashlib.sha256(json.dumps([CHECK, pack_id, pack.get("venue", ""), body], ensure_ascii=False).encode()).hexdigest()


def stamp(pack: dict) -> dict:
    """The pack with a fresh stamp (a new pack id every time: a regenerated pack is a different pack)."""
    pid = uuid.uuid4().hex
    return {**{k: v for k, v in pack.items() if k != "stamp"}, "stamp": {"pack_id": pid, "check": CHECK, "check_hash": _digest(pid, pack)}}


def problem(pack) -> str:
    """'' when the pack carries a valid stamp, else why it is refused."""
    s = pack.get("stamp") if isinstance(pack, dict) else None
    if not isinstance(s, dict) or not s.get("pack_id") or not s.get("check_hash"):
        return "no generator stamp (a hand-written pack)"
    if s.get("check_hash") != _digest(str(s["pack_id"]), pack):
        return "stamp does not match the pack (hand-edited after the generator wrote it)"
    return ""
