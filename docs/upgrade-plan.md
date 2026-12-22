# Eagle Live upgrade: the plan

Tyler 12-22: optimize Eagle Live, consolidate and clean it up, and move it off Ra (overloaded, load 45-50) to remote compute in one cutover, then fix forward. Eagle owns Eagle Live; the Architect owns Universe and Eagle Eye and moves them in parallel.

Tracking: fleet feature [#18001](https://github.com/utopia-models/fleet/issues/18001) on the First Egypt Sprint board (Epic 4, #16105). Rules for every spec: [constitution](../.specify/memory/constitution.md). Everything Tyler said: [interview-1222.md](interview-1222.md).

## Specs (Spec Kit, `specs/`)

| # | Spec | Fleet task | What it delivers |
|---|------|-----------|------------------|
| 001 | [One copy and one deploy](../specs/001-one-copy-one-deploy/spec.md) | #18002, #18003 | Eagle Live dev copies gone, repo named eagle-live everywhere, merge to main deploys |
| 002 | [Full agent access](../specs/002-full-agent-access/spec.md) | #18004 | Eagle and Thoth make every write; no preflight, pin or token refusals |
| 003 | [One copilot](../specs/003-one-copilot/spec.md) | #18005 | Thoth's Kimi copilot, briefs and packs live in this repo; the built-in copilot is deleted |
| 004 | [One prep file per call](../specs/004-one-prep-file/spec.md) | #18006 | Prep copied from what engineers report, built for every calendar call at T-60 |
| 005 | [Call speed](../specs/005-call-speed/spec.md) | #18007 | Question-to-bullets measured on every call; target under 2 s p95 |
| 006 | [Cloud cutover](../specs/006-cloud-cutover/spec.md) | #18008, #18009, #18011 | Eagle Live server, copilot and speech-to-text off Ra in one cutover |

Universe, Eagle Eye and the take pipeline move under the Architect (#18010).

## Order

001 and 002 first (hours). 003, 004 and 005 run in parallel. 006 is one cutover once 003 and 005 land, and it is the last step that switches Ra off for Eagle Live.

## Decisions (Tyler, 12-22)

1. Remote compute: $300 Google Cloud trial now, plus our E2B and Daytona credits; Google for Startups credits when approved.
2. One copilot: Thoth's (`thoth_copilot.py`, warm `kimi acp`).
3. Speech-to-text: streaming, copied from Cluely-style tools (Deepgram, about 300 ms); whisper is the fallback. Audio goes straight from the laptop (Me + Them), as Granola does; no meeting room in the call path.
4. Under 2 s to the first words of the answer, p95; the full answer script follows (Tyler accepts a second or two more for a full script).
11. Copilot model: Kimi (subscription), measured first; never Claude.
12. Context: each call has its own folder of files (prep, company, posting, reported questions and answers); the copilot answers from it.
5. One prep file per interview, copied from what engineers report; true of Tyler.
6. Universe and Eagle Eye stay separate apps (Architect).
7. One copy of each service; duplicates deleted.
8. Repo name is eagle-live.
9. Eagle and Thoth have full write access.
10. One cutover, now, fix forward.

## Diagrams

- Current state: https://claude.ai/artifact/Y7ZQKdBbkoGvt7yyBf7iaS
- After state: https://claude.ai/artifact/Y7ZQKdBbkoGvt7yyBf7iaS#after
