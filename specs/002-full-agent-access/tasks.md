# Tasks: Full agent access

**Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)


## Phase 1: Tests first
- [x] T001 [US1] `tests/test_agent_access.py`: load, edit, pin override, bullet, after-call (fails today)

## Phase 2: User Story 1
- [x] T002 [US1] Pin expiry (30 min) and `force` on `/queue` and `/queue/go`
- [x] T003 [US1] fleet `live_script.edit` defaults `system` from the kind (fleet PR)
- [x] T004 [US1] Postcall and prep writes accept any token

## Phase 3: User Story 2
- [x] T005 [US2] `eagle-live-say` reads the token from Infisical for eagle and kimi
- [x] T006 [US2] Log `X-Eagle-Live-Agent` on every write

## Phase 4: User Story 3
- [x] T007 [US3] `docs/agent-api.md`

## Phase 5: Proof
- [ ] T008 Run the access test as eagle and as kimi on the live server
