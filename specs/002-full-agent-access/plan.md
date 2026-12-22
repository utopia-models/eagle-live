# Implementation Plan: Full agent access

**Spec**: [spec.md](spec.md)


## Summary
Remove the three refusals seen on 12-22, give both agents the token through one helper, and document the writes.

## Technical Context
Server writes check `X-Eagle-Live-Write`. Fleet `eagle/recorder/eagle_live_gate.py` and `eagle/universe/live_script.py` call the server.

## Project Structure
- `server/eagle_live.py`: pin expiry, `force`, agent header log.
- fleet `eagle/universe/live_script.py`: default `system`.
- `scripts/eagle-live-say`: token from Infisical.
- `tests/test_agent_access.py`, `docs/agent-api.md`.
