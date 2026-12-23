#!/usr/bin/env python3
"""replay.py: replay a saved call through the copilot's question gate: python3 copilot/replay.py call.json [baseline-cards.json]
call.json = {"transcript": [{id, speaker, text, final}]} (a /calls/state snapshot). Prints the THEM lines that get a card, in order, the
way thoth_copilot's trigger does (core gate via producer.pending_questions); with a baseline (the cards the call produced) it prints
whether the same question lines triggered. Copy of the fleet's inbound/calls/producer/replay.py idea; no model call, no network."""
import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import producer as cp  # noqa: E402


def triggered(transcript):
    done, seen = set(), []
    for i in range(1, len(transcript) + 1):
        for q in cp.pending_questions(transcript[:i], done):
            done.add(q["id"]); seen.append(q["id"])
    return seen


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    t = json.loads(Path(sys.argv[1]).read_text())["transcript"]
    ids = triggered(t)
    print("triggered line ids:", ids)
    if len(sys.argv) > 2:
        base = [c.get("line_id") for c in json.loads(Path(sys.argv[2]).read_text())]
        print("baseline line ids: ", base, "MATCH" if ids == base else "DIFFERENT (gate vs. what the screen path posted)")
