# Feature Specification: Mock interview with a separate AI interviewer

**Feature Branch**: `008-mock-interview` · **Created**: 2026-12-23 · **Status**: Draft (interview in progress) · **Research**: [research.md](research.md)

Two separate AIs. A mock interviewer, its own app, interviews the user out loud. Eagle Live's copilot listens to the call and draws
"Say this" cards exactly as on a real call. The copilot must not be able to tell the interview is a mock. The user answers out loud from the cards.

## Decisions (user interview, 12-23)
- The interviewer is separate from Eagle Live and runs on remote compute (startup credits), not on the home server.
- The user picks the interview each time: any company and role, or the next calendar interview.
- The user answers every question, reading the copilot's cards. No AI-vs-AI mode.
- Headphones for every mock (Eagle Live has no echo handling).
- The interviewer copies the target company's reported format: one interviewer or a panel, with follow-ups and interruptions at the reported level.
- After each session: a scorecard and a next-session focus.
- Voice costs no cash: Deepgram Aura-2 on the existing Deepgram credit, falling back to Kokoro on remote CPU when the credit runs out.

## User Scenarios & Testing

### User Story 1 - A mock the copilot believes (Priority: P1)
The user picks a company and role, joins the interviewer's room in a browser tab, and is interviewed. Eagle Live captures the laptop
audio like any call and the copilot draws cards.

**Independent Test**: every input to the copilot in a mock (transcript, call state, title, brief, prep pack, copilot session,
call memory) is identical in kind to a real call. A grep of the copilot's inputs for mock, practice, AI interviewer and simulated finds nothing.

### User Story 2 - Real reported questions (Priority: P1)
The question plan copies questions candidates report for that company and role, each with its source URL. It reuses the
spec 004 prep folder when one exists.

### User Story 3 - Scorecard and next focus (Priority: P2)
For each question: how long the card took and whether it fit (graded by Kimi), plus the user's answer length, filler words and STAR structure.
Then the weak spots, which feed harder follow-ups into the next mock.

## Requirements
- **FR-001**: The interviewer is a LiveKit Agents worker in its own room on remote compute, copied from `livekit-examples/agent-starter-python` (MIT). The room page is copied from `livekit-examples/meet` (Apache-2.0).
- **FR-002**: The mock runs in Eagle Live as a normal call: mode `listen`, never `practice`, under a neutral title, with the real brief and prep files.
- **FR-003**: Isolation. The mock gets a fresh copilot Kimi session, opened before the mock and closed after it. The mock is never indexed in call memory. The interviewer never says it is an AI.
- **FR-004**: Single-call lock. No mock starts within 45 minutes of a calendar interview, and a running mock ends at T-30.
- **FR-005**: The interviewer only hears the user's browser mic track, never the laptop loopback.
- **FR-006**: Every model call runs on a flat subscription CLI (`kimi acp` or `kimi -p`). No subscription key goes behind a LiveKit LLM plugin.
- **FR-007**: The scorecard reuses `practice.score_answer`, `mock_report.py` and the spec 005 callstamps.

## Open questions (to settle in the spike)
- WebRTC media from a Daytona sandbox: are UDP or TURN-over-TLS reachable from the laptop, or does the room need the tailnet or a hosted SFU free tier?
- Time to first audio for Aura-2 and Kokoro on remote CPU, and whether barge-in works without LiveKit Cloud.
- Can Kimi run the copilot and the interviewer at the same time on one subscription?
