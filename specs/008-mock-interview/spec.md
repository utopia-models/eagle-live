# Feature Specification: Mock interviews (a separate app; Eagle Live unchanged)

**Feature Branch**: `008-mock-interview` · **Created**: 2026-12-23 · **Status**: Decided v3 (12-23), ready to build · **Research**: [research.md](research.md)

## Shape
- **The mock interviewer is its own application**: its own repo, its own server on remote compute (Daytona credits), and a web room the user opens in Chrome like any interview link.
- **Eagle Live is not changed for mocks.** It does what it does on every call: it captures laptop audio (mic = Me, system audio = Them) and the copilot draws "Say this" cards. It has no mock mode and no mock flag, and it never learns the call is a mock. That is the isolation: the copilot cannot tell because nothing tells it.
- The only link between them is after the call. The mock app reads Eagle Live's existing call API (transcript, card timestamps) to build its scorecard. The scorecard lives in the mock app.
- There is no Eagle laptop voice and no wake word. Mocks start from the mock app's page.

## Decisions so far
- The user picks the interview each time: any company and role, or the next calendar interview.
- The user answers every question, reading the copilot's cards.
- Headphones for every mock.
- Copy the target company's real round: format, panel or single interviewer, interruptions and length.
- After each session: a scorecard and a next-session focus.
- Voice costs no cash: it runs on remote compute and startup credits.
- The voice room is LiveKit Cloud's free Build plan (decided 12-23 12:30 Cairo). The interviewer runs on Daytona and dials out to it; the user joins in Chrome.

## Requirements
- **FR-001**: Separate app on remote compute. Copy a proven base (see research.md).
- **FR-002**: Questions copy what candidates report for that company and role, each with a source URL. Reuse the Eagle Live prep folder when one exists, read through its API.
- **FR-003**: The interviewer never says it is an AI and only hears the user's browser mic.
- **FR-004**: No mock starts within 45 minutes of a calendar interview.
- **FR-005**: Every model call runs on a flat subscription CLI (Kimi).
- **FR-006**: Scorecard per question: card latency and fit, plus the user's answer length, filler words and STAR structure. Then the next-session focus.

## Research pass 2 result (see research.md)
- Media: LiveKit Cloud free Build plan (5,000 participant minutes a month, about 55 mocks). The agent on Daytona dials out; Daytona takes no inbound UDP, so no media server runs there.
- Fork: livekit-examples/agent-starter-python and agent-starter-react (both MIT); copy the shape of livekit-examples/interview-agent-demo. No mock-interviewer app is worth forking.

## Open (spike)
- Kokoro time to first audio on the sandbox's 2 vCPU.
- Kimi login in the sandbox, and two warm Kimi sessions (interviewer and copilot) at once.
- End to end: interviewer voice in Chrome reaches Eagle Live as Them and a card appears.
