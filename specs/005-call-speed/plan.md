# Implementation Plan: Call speed

**Spec**: [spec.md](spec.md)


## Summary
Add five stamps, stream the first bullet, store and show p50/p95.

## Project Structure
- `copilot/thoth_copilot.py`: stamps, streaming first bullet.
- `server/eagle_live.py`: `/calls/metrics`, card-drawn ack.
- `app/ui/app2.js`: ack on draw; numbers after the call.
