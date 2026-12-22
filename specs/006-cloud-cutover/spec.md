# Feature Specification: Cloud cutover

**Feature Branch**: `006-cloud-cutover` · **Created**: 2026-12-22 · **Status**: Ready · **Plan**: [docs/upgrade-plan.md](../../docs/upgrade-plan.md)


## User Scenarios & Testing

### User Story 1 - Eagle Live never slows when Ra is busy (Priority: P1)
On 12-22 Ra ran at load 45-50 all session. After this spec the Eagle Live server, the copilot and speech-to-text run on remote compute, and Ra's load does not touch them.

**Independent Test**: with Ra under a build load above 40, the laptop prompter test passes and a mock call shows p95 under 2 s.

### User Story 2 - One cutover, fix forward (Priority: P1)
Tyler: everything moves in one cutover, now, and is fixed forward.

### User Story 3 - The laptop link heals itself (Priority: P2)
On 12-19 the laptop lost Eagle Live when its tunnel dropped mid-interview. The laptop and phone reconnect on their own.

### Edge Cases
- The GPU box is not up when a call starts: speech-to-text falls back to CPU whisper in the server container and the log says so.
- The Kimi login expires: the copilot reports it on the Calls tab before the call (T-30 check).

## Requirements
- **FR-001**: Google Cloud project on the $300 trial (startup credits when approved), budget alerts at 50% and 90%, OpenTofu in fleet `infra/gcp/eagle-live`.
- **FR-002**: Eagle Live server on Cloud Run, min 1 instance, state (queue, calls, packs, prep) in Cloud Storage/Postgres, not local disk.
- **FR-003**: Copilot beside it with its Kimi login from Secret Manager (synced from Infisical).
- **FR-004**: Speech-to-text: faster-whisper large-v3-turbo streaming on one L4 GPU VM, started from the calendar at T-30 and stopped after the call or block; CPU fallback in the server.
- **FR-005**: LiveKit call room reachable from the laptop (LiveKit Cloud or on the GPU VM).
- **FR-006**: Laptop app, phone app, `eagle-live-say` and Universe use one stable address (Tailscale or HTTPS); clients reconnect on their own.
- **FR-007**: After cutover, stop and disable the Eagle Live units on Ra; keep a 7-day backup of its state.

## Success Criteria
- **SC-001**: Laptop arrow-key and start/stop test passes against cloud.
- **SC-002**: Call p95 under 2 s, with Ra under load.
- **SC-003**: No Eagle Live process on Ra.
- **SC-004**: No "no answer" on the laptop for 24 h.

## Assumptions
- Compute credits: $300 Google Cloud trial; E2B and Daytona credits are the fallback for GPU (`capacity/routes.py`).
- Universe, Eagle Eye and takes move under the Architect at the same time (#18010).
