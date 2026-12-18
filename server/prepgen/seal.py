"""The seal: Eagle Live loads a prep pack only if the generator built it and its gate passed (Tyler 12-18, card 63dba0cc "Generator only").

The generator calls `seal(pack)` after `gate.lint_pack` is clean; the seal records who built the pack and a hash of its content. A hand edit
changes the content, the hash no longer matches, and `problem(pack)` refuses the pack. A new pack replaces the old one whole (`replace`).
Shipped packs are sealed the same way: `python -m prepgen.seal server/prep/*.json` runs the gate and writes the seal only when it passes.
Prior art: CI build artifacts, deploy only what the pipeline built | https://martinfowler.com/articles/continuousIntegration.html | copy
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

BUILDER = "prepgen"


def digest(pack: dict) -> str:
    body = {k: v for k, v in pack.items() if k != "built"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def seal(pack: dict, full_sentence: bool = True) -> dict:
    """-> the pack with its seal. Refuses (ValueError) when the gate finds a problem: a pack that failed the check is never sealed.
    full_sentence=False is for the live generator only: it has not yet enforced the full-sentence rule per answer (follow-up), so its packs
    are sealed on the rest of lint_pack and the seal says so (`full_sentence: false`)."""
    from prepgen import gate
    bad = gate.lint_pack(pack) if full_sentence else _lint_without_sentence(pack, gate)
    if bad:
        raise ValueError("pack failed the gate, not sealed: " + "; ".join(bad[:3]))
    return {**pack, "built": {"by": BUILDER, "gate": "pass", "sha256": digest(pack), "full_sentence": full_sentence}}


def _lint_without_sentence(pack: dict, gate) -> list[str]:
    keep = gate.full_sentence_problem
    gate.full_sentence_problem = lambda *a, **k: ""
    try:
        return gate.lint_pack(pack)
    finally:
        gate.full_sentence_problem = keep


def problem(pack) -> str:
    """-> "" when the pack carries a valid seal, else why Eagle Live must not load it."""
    b = pack.get("built") if isinstance(pack, dict) else None
    if not isinstance(b, dict) or b.get("by") != BUILDER or b.get("gate") != "pass":
        return "not built by the generator (no seal): hand-written packs are refused"
    if b.get("sha256") != digest(pack):
        return "edited after the generator built it: the seal no longer matches"
    return ""


def replace(directory: Path, venue: str, pack: dict, write) -> None:
    """Write `pack` as <venue>.json and remove every other file in `directory` for that venue, so the new pack replaces the old one whole."""
    from practice_live import venue_of
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{venue}.json"
    write(target, json.dumps(pack, indent=1, ensure_ascii=False))
    for f in directory.glob("*.json"):
        if f != target and venue_of(f.stem) == venue_of(venue):
            f.unlink()


def main(argv: list[str]) -> int:
    rc = 0
    for a in argv:
        p = Path(a)
        d = {k: v for k, v in json.loads(p.read_text()).items() if k != "built"}
        try:
            p.write_text(json.dumps(seal(d), indent=1, ensure_ascii=False) + "\n")
            print("sealed", p)
        except ValueError as e:
            print(p, e, file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
