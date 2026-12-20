#!/usr/bin/env python3
"""Replay a recorded call through the Kimi copilot: python3 scripts/copilot-replay.py transcript.json [context.md]
transcript.json = [{"speaker": "ME|THEM", "text": "..."}]; prints the answer to each question THEM asked, with the seconds it took.
Uses the same env as the server (EAGLE_LIVE_COPILOT_CMD or EAGLE_LIVE_COPILOT_KEY)."""
import asyncio, json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import copilot


async def main(tp, cp=None):
    lines = json.loads(Path(tp).read_text())
    ctx = Path(cp).read_text() if cp else ""
    t = time.time()
    out = await copilot.replay(lines, ctx)
    for o in out:
        print(f"Q: {o['asked']}\nA: {o['say']}  [{o['confidence']}]\n")
    print(f"{len(out)} question(s) answered in {time.time() - t:.1f}s", file=sys.stderr)

if len(sys.argv) < 2:
    sys.exit(__doc__)
asyncio.run(main(*sys.argv[1:3]))
