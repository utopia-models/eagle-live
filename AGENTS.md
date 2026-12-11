# Working on Eagle Live (this repo)

Eagle Live is this repo, `utopia-models/vizier`: the server (`server/vizier.py`), the phone app (`mobile/`, Expo) and its
web export the laptop window loads at `/app/` (`app/expo-web/`, committed). Read this before changing a tab with Tyler.
Written for UTO-13684 (Tyler, ask 9323: "Eagle doesn't know how to work and make changes to Eagle Live").

## Where each tab lives

The tab bar is `TABS` in `mobile/src/App.tsx`. One file per tab in `mobile/src/screens/`:

| tab | screen | reads / writes (the app calls `/api/vizier/<route>`; routes in `server/vizier.py` `r.add_*`) |
|---|---|---|
| Calls | `Calls.tsx` (+ `Debrief.tsx`, `MockRoom.tsx`) | `calls/*` (listen, wait, practice), `queue`, `sync` |
| Prep | `Prep.tsx` (`prep.ts`) | `prep`, `prep/next`, `prep/<venue>`, `prep/request` |
| Prompter | `Prompter.tsx`, `LaptopPrompter.tsx` (`prompterKeys.ts`) | `queue`, `sync`, `take/start`, `take/stop` |
| **Session** | **`Session.tsx`** | `GET /api/vizier/session` (`session_view()`), `POST /session/plan`, `POST /session/note` |
| Settings | `Settings.tsx` | `calls/listen/check` (pairing), build id |

Shared pieces: UI kit `mobile/src/components/ui/`, HTTP `mobile/src/api.ts` (`call(path, body?, timeoutMs?)`), theme
`mobile/src/theme.json` + `tailwind.config.js` (NativeWind classes).

### The Session tab end to end
- The screen polls `GET /api/vizier/session` every 10 s and draws: the notes feed (KNOW / SAY / NEXT / DONE), the plan as a
  checklist (first open item lit `NOW`), and the end card (calls booked, paid work started, videos recorded).
- The data: `session_view()` in `server/vizier.py` reads the plan file `$VIZIER_SESSION_PLAN` (on Ra:
  `~eagle/.claude/state/session-plan.json`) and `session-signals.json` beside it; an item is done when its `done` is true or
  its `signal` key is truthy in the signals file. Notes live in `$VIZIER_DATA/session-notes.json` (last 100).
- Changing what is ON the tab (content, no code): `POST /session/plan {"title","items":[{"title","detail"?,"signal"?,"done"?}]}`
  or `POST /session/note {"text","kind":"know|say|next|done"}`; MCP tools `set_session_plan` / `post_session_note`
  (`connectors/mcp/vizier_mcp.py`). Shows on the next 10 s poll, no deploy.
- Changing how the tab LOOKS or WORKS: edit `Session.tsx` (and `session_view()` if it needs new data), then ship below.

## Make a change with Tyler (loop)

1. Work in your own clone, never in the deployed tree (on Ra `~eagle/.local/share/vizier/repo` belongs to gitops):
   `git clone https://github.com/utopia-models/vizier ~/src/vizier && cd ~/src/vizier/mobile && npm ci`.
2. Edit. Try it before landing: `cd mobile && npx expo start --web` (or point a browser at a local
   `server/vizier.py`) and show Tyler; change again on his words.
3. Check: `cd mobile && npm run typecheck && npm test`; server changes: `cd server && .venv/bin/python -m pytest -q`;
   always `scripts/scrub-check.sh` (no home-directory paths or secrets in tracked files).
4. A `mobile/src` change ships with its web export: `mobile/scripts/build-web.sh` (rewrites `app/expo-web/`). Commit both.
5. Land: `python3 /srv/utopia-fleet/eagle/direct/selfchange.py fast --repo ~/src/vizier --what "<what>" --words "<Tyler's words>" --test "cd mobile && npm run typecheck && npm test"`
   (guards the lane, refuses a `mobile/src` change without `app/expo-web`, opens and merges the PR on this repo, logs the change).
   Or by hand: branch, commit, `gh pr create -R utopia-models/vizier`, `gh pr merge --squash --admin`.
6. A user-visible change adds a line under **Unreleased** in `CHANGELOG.md`.

## How it goes live (no one to ask)

- gitops component `vizier-ra` (fleet `lib/_infra/gitops/components.json`) moves Ra's tree to `main` within ~3 min.
- `app/` (incl. `app/expo-web`, `app/ui`) is read from disk on every request: the laptop window picks it up on reload, no restart.
- `server/` or `connectors/` changes restart through `vizier-deploy.service` -> `vizier-display-restart.sh`, which refuses
  while a take records and retries on gitops' next pass. Never `systemctl restart vizier-display` (RefuseManualStop).
- The phone app (com.utopia.vizier) only changes with a new APK: `mobile/scripts/vizier-apk main <device>`.

## Prove it

- Data: `curl -s 127.0.0.1:18787/api/vizier/session` on Ra (the display server's port there).
- Code is live: `curl -s 127.0.0.1:18787/health` and the build id in the Settings tab (= `git rev-parse --short=12 HEAD:mobile/src`).
- What Tyler sees: `python3 /srv/utopia-fleet/eagle/laptop/fast.py vizier OUT.jpg` (Vizier is hidden from screen capture,
  never screenshot it any other way).
