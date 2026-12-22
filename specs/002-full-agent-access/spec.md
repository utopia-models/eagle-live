# Feature Specification: Full agent access

**Feature Branch**: `002-full-agent-access` · **Created**: 2026-12-22 · **Status**: Ready · **Plan**: [docs/upgrade-plan.md](../../docs/upgrade-plan.md)


## User Scenarios & Testing

### User Story 1 - Any agent can load and edit a script (Priority: P1)
On 12-22 Eagle and Thoth blocked each other: `live_script.edit` refused at preflight because the item had no `system`, a queue POST returned 403 without the write token, and a pin returned 409. Any agent must make these writes on the first try.

**Independent Test**: one script, run once as user eagle and once as user kimi, loads a script, edits it, moves the queue past a pin, posts a Calls-tab bullet and edits the after-call; every call returns 2xx.

### User Story 2 - One way to get the token (Priority: P1)
Every agent gets the write token from Infisical through one helper (`eagle-live-say`, `eagle_live_gate._call`). No agent keeps its own copy.

### User Story 3 - A list of every write (Priority: P2)
`docs/agent-api.md` lists every write endpoint with one curl each.

### Edge Cases
- Two agents move the queue at once: the later write wins and both see the new state.
- A pin older than 30 minutes expires on its own.

## Requirements
- **FR-001**: `live_script.edit` takes `system` from the item's kind when the item has none, instead of refusing.
- **FR-002**: `/queue/go` and `/queue` with `force: true` replace a pin; pins expire after 30 minutes.
- **FR-003**: The write token is read from Infisical by the shared helper for users eagle and kimi.
- **FR-004**: The after-call (postcall) and prep endpoints accept writes from any token-holding agent.
- **FR-005**: Every write is logged with the agent name (header `X-Eagle-Live-Agent`).

## Success Criteria
- **SC-001**: The access test passes as eagle and as kimi.
- **SC-002**: Zero 403/409 refusals between agents in a week of logs.

## Assumptions
- The gate allow-list (`eagle_live_gate`) stays; it limits which scripts load, not which agent loads them.
