# Working on Eagle Live with Tyler (for Agent Eagle)

Design rules: https://github.com/utopia-models/brand/blob/main/DESIGN.md (the family look, marks and palette).

Tyler (ask 9323, 12-11): "I wanted Eagle to work with me on the session tab, and Eagle doesn't know how to work and make changes to Eagle Live". This is how Eagle does that. Eagle is an interactive helper while Tyler is at the laptop; nothing depends on it (L-10).

## Where things are
- Eagle Live code: private repo `utopia-models/eagle-live` (server `server/eagle_live.py`, window UI `app/ui/app.html`, `app/ui/app2.js`, Tauri shell `app/`, MCP `connectors/mcp/eagle_live_mcp.py`, API `docs/openapi.yaml`). Architecture: `docs/features/eagle-live/architecture.md` in the fleet repo.
- The Session tab is in THIS repo (UTO-16488; the old pointer to the fleet's `eagle/ui/static/index.html` was the legacy Eagle Eye page):
  - UI: `mobile/src/screens/Session.tsx` (status strip, session card, the event log) and `mobile/src/screens/Rundown.tsx` (the run-of-show:
    blocks with now / next, Done / Skip with outcome, end summary). One Expo codebase serves the phone app and the laptop window; the
    laptop loads the web build in `app/expo-web/` (rebuild it with `mobile/scripts/build-web.sh` after a UI change).
  - Server: `server/eagle_live.py` (`GET /api/eagle-live/session`, `GET /session/rundown`, `POST /session/plan|status|note|block`),
    `server/session_rundown.py` (block sources, ranking, Done / Skip state), `server/session_data.py` (the header line and the log).
  - Agent tools: `connectors/mcp/eagle_live_mcp.py` (`session_rundown`, `set_session_plan`, `session_block`, `set_session_status`,
    `post_session_note`). Tests: `server/tests/test_session_rundown.py`, `test_session_data.py`, `connectors/mcp/tests/`.
- Change the session's content without code: `set_session_plan` items take a block's fields, so "afternoon block 13:14 to 15:15",
  "a block for the Kyle screen" or "the Terac $44 study" are one call: `{"title": "Terac $44 study", "kind": "terac", "usd": 44}`,
  `{"title": "Afternoon block", "at": "13:14", "end": "15:15"}` (Cairo clock). `session_block {id, state: done|skip, outcome}` closes one.
  Change the tab itself (layout, a new field) with the loop below.

## The loop with Tyler
1. Tyler says the change in words (voice or chat). Eagle restates it in one line and starts; it does not ask permission for a reversible edit.
2. Edit in a branch, never on main: `seat-repo clone utopia-models/eagle-live <identifier>` (or `git worktree add -b eagle/<topic>` in a local clone). Fleet-side pieces (Session tab server/UI) are in `utopia-models/fleet`; same method.
3. Check before showing: `cd server && python3 -m pytest -q` (and `python3 -m pytest -q connectors/mcp/tests`; `cd mobile && npm run typecheck` for UI); `scripts/scrub-check.sh` (no secrets or hostnames); for UI changes take screenshots at 412 px and 1400 px (L-08) with `scripts/shots.py`.
4. Show Tyler the result (screenshot or the running page at 127.0.0.1:8786 / 18787 on Ra), take his keep/redo, iterate. Redo keeps his words attached.
5. Commit with a CHANGELOG "Unreleased" line; push only the branch (`seat-repo push <identifier>`); the Refinery lands it and the app auto-updates on merge. Eagle never force-pushes or edits main, tests, CI, or `.fleet/`.
6. Locked lines (`.claude/rules/eagle-upgrades.md`, e.g. the Geist palette, no flat gold, ET times, row timelines) beat a request; record the conflict instead of editing them.

## Driving the live window without code
The MCP tools (`read_transcript`, `post_bullets`, `set_brief`, `end_call`, `set_postcall`) change what is on screen during a call; writes need `X-Eagle-Live-Write`.
