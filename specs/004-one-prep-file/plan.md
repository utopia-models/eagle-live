# Implementation Plan: One prep file per call

**Spec**: [spec.md](spec.md)


## Summary
Fix the calendar filter, add one prep file per event built from public reports, point every reader at it, delete the copies.

## Project Structure
- `copilot/briefs.py`: event filter fix + T-60 build.
- `prep/research.py`: public Q&A search and copy, with sources.
- `prep/store.py`: read/write `prep/<event-id>.json`.
- `server/eagle_live.py`: prep display reads the store.
