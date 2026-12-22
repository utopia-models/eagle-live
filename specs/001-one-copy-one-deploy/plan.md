# Implementation Plan: One copy and one deploy

**Spec**: [spec.md](spec.md)


## Summary
Delete the two Eagle Live duplicates on Ra, rename the remote, add the commit to `/health`, and make merge-to-main the only deploy.

## Technical Context
Python 3 server `server/eagle_live.py` on Ra (user eagle, venv `~/.cache/eagle-live-venv`), started under `user@1005.service`. Deploy today is a hand `git pull` in `~/.local/share/eagle-live/repo`.

## Constitution Check
I (one of each): yes. VII (prove live): arrow-key test after the stop.

## Project Structure
- `server/eagle_live.py`: `/health` adds `commit`.
- `scripts/deploy-ra.sh`: pull, install, restart, read `/health`.
- `.github/workflows/deploy.yml`: on push to main, run the deploy over Tailscale SSH.
