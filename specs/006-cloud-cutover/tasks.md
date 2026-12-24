# Tasks: Cloud cutover

**Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)


## Phase 1: Setup
- [ ] T001 Google Cloud project on the trial, budget alerts, OpenTofu
- [ ] T002 Measure laptop round-trip time to candidate L4 regions; pick one

## Phase 2: Foundational
- [x] T003 `deploy/Dockerfile` for server + copilot; CI builds on merge
- [x] T004 `server/state_store.py`: queue, calls, packs, prep off local disk
- [ ] T005 Secrets synced from Infisical; Kimi login in Secret Manager

## Phase 3: User Story 1
- [ ] T006 [US1] Server + copilot as a service in the always-on Daytona sandbox (`deploy/daytona/el_sandbox.py`, Tyler 12-22: Daytona credits now, Cloud Run later), min 1
- [ ] T006a [US1] Host hooks reached over the tailnet, not localhost: each `EAGLE_LIVE_*_CMD` and `*_URL` the Ra unit sets today (OBS websocket, VSL start/stop and state, desks list and open, calendar events, voice, LiveKit, takes and clips paths) gets a tailnet URL or a small HTTP shim on Ra; the list is the unit's `Environment=` lines, checked one by one with a real call from the sandbox
- [ ] T007 [US1] L4 VM with streaming whisper, calendar start at T-30, stop after
- [x] T008 [US1] CPU fallback in the server
- [ ] T009 [US1] LiveKit room reachable from the laptop

## Phase 4: User Story 2 (cutover)
- [ ] T010 [US2] Copy state from Ra; repoint laptop, phone, `eagle-live-say`, Universe
- [ ] T011 [US2] Laptop arrow-key and start/stop test against cloud

## Phase 5: User Story 3
- [x] T012 [US3] Clients reconnect on their own after a tunnel drop

## Phase 6: Proof and switch-off
- [ ] T013 Ra load test above 40; call p95 under 2 s
- [ ] T014 Stop and disable Eagle Live units on Ra; 7-day backup
