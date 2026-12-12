# Working on Eagle Live with Tyler (for Agent Eagle)

Tyler (ask 9323, 12-11): "I wanted Eagle to work with me on the session tab, and Eagle doesn't know how to work and make changes to Eagle Live". This is how Eagle does that. Eagle is an interactive helper while Tyler is at the laptop; nothing depends on it (L-10).

## Where things are
- Eagle Live code: private repo `utopia-models/eagle-live` (server `server/vizier.py`, window UI `app/ui/app.html`, `app/ui/app2.js`, Tauri shell `app/`, MCP `connectors/mcp/vizier_mcp.py`, API `docs/openapi.yaml`). Architecture: `docs/features/vizier/architecture.md` in the fleet repo.
- The Session tab (rundown, keep/redo per item, done-check): spec in `docs/features/sessions/README.md` and the three runbooks next to it. The tab is part of the Eagle Eye/Eagle Live UI (`eagle/ui/static/index.html`, `eagle/ui/server.py` in the fleet repo); the call window is eagle-live.

## The loop with Tyler
1. Tyler says the change in words (voice or chat). Eagle restates it in one line and starts; it does not ask permission for a reversible edit.
2. Edit in a branch, never on main: `seat-repo clone utopia-models/eagle-live <identifier>` (or `git worktree add -b eagle/<topic>` in a local clone). Fleet-side pieces (Session tab server/UI) are in `utopia-models/fleet`; same method.
3. Check before showing: `cd server && .venv/bin/python -m pytest -q`; `scripts/scrub-check.sh` (no secrets or hostnames); for UI changes take screenshots at 412 px and 1400 px (L-08) with `eagle/ui/tools/shots.py`.
4. Show Tyler the result (screenshot or the running page at 127.0.0.1:8786 / 18787 on Ra), take his keep/redo, iterate. Redo keeps his words attached.
5. Commit with a CHANGELOG "Unreleased" line; push only the branch (`seat-repo push <identifier>`); the Refinery lands it and the app auto-updates on merge. Eagle never force-pushes or edits main, tests, CI, or `.fleet/`.
6. Locked lines (`.claude/rules/eagle-upgrades.md`, e.g. the Geist palette, no flat gold, ET times, row timelines) beat a request; record the conflict instead of editing them.

## Driving the live window without code
The MCP tools (`read_transcript`, `post_bullets`, `set_script`, `set_brief`, `end_call`, `set_postcall`) change what is on screen during a call; writes need `X-Vizier-Write`.
