# Feature Specification: One copilot

**Feature Branch**: `003-one-copilot` · **Created**: 2026-12-22 · **Status**: Ready · **Plan**: [docs/upgrade-plan.md](../../docs/upgrade-plan.md)


## User Scenarios & Testing

### User Story 1 - One copilot answers on calls (Priority: P1)
Two Kimi copilots exist: fleet `inbound/calls/producer/thoth_copilot.py` (running: warm `kimi acp`, BM25 over the pack, screen OCR) and this repo's `server/copilot.py` (off). Tyler chose Thoth's. After this spec one copilot exists, in this repo.

**Independent Test**: `scripts/copilot-replay.py` on a saved call gives the same cards before and after the move; `ps` shows one copilot process.

### User Story 2 - Briefs and packs live next to the copilot (Priority: P1)
`callbriefs.py`, `pack.py`, `postcall.py` (fleet `eagle/copilot/`) and `copilot_core.py` move here. The fleet keeps only the data connectors (calendar, Gmail, texts, Twenty CRM).

### Edge Cases
- `kimi acp` dies mid-call: restarted within 5 s; the call keeps its primed brief.
- No pack for a call: the copilot still answers from the transcript and says so in the log.

## Requirements
- **FR-001**: Move `thoth_copilot.py`, `copilot_core.py` and the `calls_producer.py` parts it uses to `copilot/`.
- **FR-002**: Move `callbriefs.py`, `pack.py`, `postcall.py` to `copilot/`; fleet connectors stay as an imported package or HTTP.
- **FR-003**: Delete `server/copilot.py` and the copilot path in `server/livecoach.py`.
- **FR-004**: One unit `eagle-live-copilot`; the fleet units that ran the old copies are removed.
- **FR-005**: The copilot runs as any user with a Kimi login (eagle or kimi), so it can move to cloud.
- **FR-006**: Every model call in Eagle Live runs on Kimi, never Claude (Tyler 12-22; Thoth's audit). Found 12-22: `server/mock_llm.py` (prep pack generation, the practice interviewer, the debrief rubric) defaults to `claude -p` when `EAGLE_LIVE_LLM` is unset, and the live server sets nothing. Its default becomes the Kimi CLI (the same login and binary the copilot uses, `kimi --print` through one shared runner); the `anthropic` provider is removed.

## Success Criteria
- **SC-001**: Replay output matches before and after.
- **SC-002**: `git grep` finds no second copilot in fleet or here.

## Assumptions
- Kimi through the flat subscription CLI stays the model (constitution IV).
