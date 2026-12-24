# Tasks: One copilot

**Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)


## Phase 1: Baseline
- [ ] T001 Save a replay of the 12-22 Acmevision mock call; record its cards

## Phase 2: User Story 1
- [ ] T002 [US1] Copy `thoth_copilot.py`, `copilot_core.py` and needed `calls_producer` parts to `copilot/` with tests
- [ ] T003 [US1] Delete `server/copilot.py` and the livecoach copilot path
- [ ] T004 [US1] Unit `eagle-live-copilot`; stop the fleet copy

## Phase 3: User Story 2
- [ ] T005 [P] [US2] Move `callbriefs.py`, `pack.py`, `postcall.py`; connectors stay in fleet
- [ ] T006 [US2] Remove the fleet copies and timers (fleet PR)

## Phase 3b: Kimi everywhere
- [ ] T008 [US1] `mock_llm.py` default provider = Kimi CLI via the copilot's runner; remove `anthropic`; test that no code path starts `claude`

## Phase 4: Proof
- [ ] T007 Replay matches baseline; one copilot in `ps`
