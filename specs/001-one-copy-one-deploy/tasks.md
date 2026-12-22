# Tasks: One copy and one deploy

**Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)


## Phase 1: Setup
- [ ] T001 Find every caller of :18999 and :18452 (fleet, laptop config, phone app config)
- [ ] T002 Repoint callers to :18787 (PR in fleet if needed)

## Phase 2: User Story 1
- [ ] T003 [US1] Stop the :18999 process and remove `~/dev/el-c`
- [ ] T004 [US1] Restart the OTA server from the repo checkout or stop it
- [ ] T005 [US1] Add `commit` to `/health` in `server/eagle_live.py`, with a test
- [ ] T006 [US1] `scripts/deploy-ra.sh` and the deploy workflow

## Phase 3: User Story 2
- [ ] T007 [P] [US2] `git remote set-url` on Ra
- [ ] T008 [P] [US2] Replace `vizier` in fleet and gitops

## Phase 4: Proof
- [ ] T009 Laptop arrow-key and start/stop test passes (`fast.py eagle-live`)
