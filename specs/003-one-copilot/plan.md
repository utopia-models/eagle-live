# Implementation Plan: One copilot

**Spec**: [spec.md](spec.md)


## Summary
Copy the running copilot and its brief/pack builders into `copilot/` with their tests, switch the unit over, delete the old copies.

## Technical Context
Running: `/opt/fleet/venv/bin/python /srv/utopia-fleet/inbound/calls/producer/thoth_copilot.py` (user kimi, `KIMI_CODE_HOME=/home/kimi/.kimi-code-copilot`). Briefs: fleet `eagle/copilot/callbriefs.py` on a 10-minute timer. Packs at `~/.local/state/calls/packs/<event>.json`.

## Project Structure
- `copilot/thoth_copilot.py`, `copilot/core.py`, `copilot/briefs.py`, `copilot/pack.py`, `copilot/postcall.py`, `copilot/tests/`
- `deploy/eagle-live-copilot.service`
