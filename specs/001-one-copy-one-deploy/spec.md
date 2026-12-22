# Feature Specification: One copy and one deploy

**Feature Branch**: `001-one-copy-one-deploy` · **Created**: 2026-12-22 · **Status**: Ready · **Plan**: [docs/upgrade-plan.md](../../docs/upgrade-plan.md)


## User Scenarios & Testing

### User Story 1 - Only one Eagle Live runs (Priority: P1)
Tyler's laptop, phone and every agent talk to exactly one Eagle Live server, so a script loaded by any agent shows on his prompter.

**Independent Test**: `ss -ltnp` on Ra lists one `eagle_live.py`; the laptop arrow-key and start/stop test passes.

**Acceptance Scenarios**:
1. **Given** the dev copy on :18999 (`~/dev/el-c`) and the OTA copy on :18452 (`/var/tmp/wt-ota`), **When** this spec lands, **Then** neither runs and nothing calls them.
2. **Given** a merged PR on main, **When** CI finishes, **Then** the running server reports that commit at `/health`.

### User Story 2 - The repo has one name (Priority: P2)
Every checkout, deploy script and doc says `utopia-models/eagle-live`; `vizier` appears nowhere.

### Edge Cases
- A caller still points at :18999 or :18452: it is repointed before the stop.
- The OTA server serves phone app updates: it is restarted from the repo checkout, not deleted, if the phone app still needs it.

## Requirements

### Functional Requirements
- **FR-001**: Stop and disable the :18999 Eagle Live dev server and remove `~/dev/el-c`.
- **FR-002**: Run the mobile OTA update server from the deployed repo checkout, or stop it if no phone build uses it.
- **FR-003**: Set the Ra checkout remote to `https://github.com/utopia-models/eagle-live.git`.
- **FR-004**: Replace every `vizier` reference in fleet and gitops config with `eagle-live`.
- **FR-005**: `/health` returns the running git commit.
- **FR-006**: One deploy path: merge to main, then the deploy job pulls, installs and restarts (Ra now, cloud after spec 006).

## Success Criteria
- **SC-001**: One Eagle Live process on Ra.
- **SC-002**: Zero `vizier` hits in `git grep` across fleet and gitops.
- **SC-003**: A merged PR is live within 10 minutes with its commit at `/health`.

## Assumptions
- Universe and Eagle Eye copies are the Architect's (#18010); this spec does not touch them.
