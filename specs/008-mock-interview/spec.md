# Feature Specification: Interview practice app (separate from Eagle Live)

**Feature Branch**: `008-mock-interview` · **Created**: 2026-12-23 · **Status**: v4 (12-23 13:30 Cairo, the user's voice note), building · **Research**: [research.md](research.md)

## Why
Mock interviews and better interview prep come first, ahead of videos: the user gets interviews with or without videos, and is losing the technical rounds. Practice must not wait on the number of real interviews he has.

## Shape
- **Its own app, its own codebase, its own subdomain on utopiamodels.ai** (working name `interview.utopiamodels.ai`; the word "mock" appears nowhere the user or Eagle Live sees). Internal for now, for the user's own prep; productize later.
- **Eagle Live has no mock mode, no mock button and no mock code.** It treats every practice session as the call on the calendar that it is. If the copilot guesses it may be practice, that is acceptable; what matters is that the two codebases stay separate.
- Each session is a real calendar event, joined in Chrome like any interview link. Eagle Live captures it as it captures every call (mic = Me, system audio = Them) and the copilot draws "Say this" cards.
- Every model call is Kimi (flat subscription CLI). No gates or guardrails in the interviewer: Kimi runs it.
- The app is **company-focused**: each session copies a specific company's real round for an interview the user has coming up (or any company and role he picks).
- Eagle manages the interviewer and takes the user's feedback on it. Eagle Live feedback goes to whichever agent the user is working with before calls (Eagle or Thoth).

## Session types (picked on the app's start page, with the company and round)
1. **Behavioral: recruiter screen.** Already strong; kept for warm-up.
2. **Behavioral technical.** Talk-through of real systems, very technical, no code. Example: Roboflow's next round with Sashin (head of infrastructure).
3. **Technical hands-on (terminal).** The user SSHes into a prepared server and runs commands while the interviewer watches and asks. Example: Roboflow's hands-on security exercise, a pre-built setup with planted security flaws to find, panel of Sashin plus one engineer. The app provisions that server (a Daytona sandbox with planted flaws) per session.
4. **Technical coding (LeetCode style).** A timed problem in a shared editor; the interviewer asks for the approach, complexity and tests, and follows up.

## Eagle Live work this needs (separate items, not part of this app)
- Copilot cards for the terminal round: read what is on screen and in the terminal, and feed the next command and what to say.
- Copilot cards for the coding round: read the problem on screen, feed the approach, complexity and edge cases.

## Decisions so far
- The user picks the company, the round and the session type each time.
- The user answers every question, reading the copilot's cards. Headphones for every session.
- Copy the target company's real round: format, panel or single interviewer, interruptions and length.
- After each session: a scorecard and a next-session focus, kept in this app.
- Voice room: LiveKit Cloud free Build plan (decided 12-23 12:30 Cairo). The interviewer runs on Daytona and dials out to it; the user joins in Chrome. No cash spend.

## Requirements
- **FR-001**: Separate app and repo on remote compute (Daytona credits), served at a utopiamodels.ai subdomain. Forked from livekit-examples/agent-starter-python and agent-starter-react (research.md, pass 2).
- **FR-002**: Questions and exercises copy what candidates report for that company and round, each with a source URL, plus what the company's own people said on the user's calls (for example the Roboflow screen transcript). Reuse the Eagle Live prep folder when one exists, read through its API.
- **FR-003**: The interviewer plays a named human interviewer and only hears the user's browser mic.
- **FR-004**: Every session is created as an event on the user's calendar with the company's name, so Eagle Live arms it like any call.
- **FR-005**: Every model call runs on Kimi through its CLI.
- **FR-006**: Scorecard per question: card latency and fit, answer length, filler words and STAR (behavioral); correctness, time and hints used (coding and terminal). Then the next-session focus.
- **FR-007**: Terminal sessions provision a fresh server with the round's planted flaws and give the user its SSH command; coding sessions give a shared editor with a timer.

## Open (spike)
- Kokoro time to first audio on the sandbox's 2 vCPU.
- Kimi login in the sandbox, and two warm Kimi sessions (interviewer and copilot) at once.
- Subdomain to Daytona: a Cloudflare route from `interview.utopiamodels.ai` to the sandbox's preview URL.
- End to end: interviewer voice in Chrome reaches Eagle Live as Them and a card appears.
