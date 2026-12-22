# Feature Specification: Call speed

**Feature Branch**: `005-call-speed` · **Created**: 2026-12-22 · **Status**: Ready · **Plan**: [docs/upgrade-plan.md](../../docs/upgrade-plan.md)


## User Scenarios & Testing

### User Story 1 - Answers show fast enough to say (Priority: P1)
Tyler's target: under 2 seconds from the interviewer finishing a question to the first words of the answer on his screen, p95; the full answer script keeps streaming after (Tyler 12-22: he accepts a second or two more for the full script). Stamps copy LiveKit's per-turn metrics: transcription_delay, end_of_turn_delay, llm_ttft, e2e_latency.

**Independent Test**: a replayed call and one real call show per-question stamps and p50/p95.

### User Story 2 - Speed is visible after every call (Priority: P2)
The Calls tab shows p50/p95 after the call; `/calls/metrics` serves the numbers.

## Requirements
- **FR-001**: Stamp each question: STT final for the THEM line, prompt sent, first token, card posted, card drawn (app acks).
- **FR-002**: Stream the copilot's first bullet as soon as it is ready instead of waiting for the full card.
- **FR-003**: Store stamps per call; serve p50/p95 at `/calls/metrics`.
- **FR-004**: Record a baseline on Ra before spec 006.

## Success Criteria
- **SC-001**: Baseline recorded.
- **SC-002**: p95 under 2 s on cloud (checked in spec 006).

## Assumptions
- "Card drawn" needs a small ack from the app (`app/ui/app2.js`).
