# Changelog

All notable changes are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed
<<<<<<< HEAD
- **Android: opening Prep no longer blanks the app (fleet#19180).** It used a browser-only `online` listener that React Native does not have; added on 12-19.
=======
- **On a phone the suggestion card no longer gets cut over the transcript (fleet#19180).** The cards take the height they need (at most 75% of the Calls area) and the transcript starts below them, under a rule. `server/tests/test_call_window_layout.py` renders it in WebKit (skipped where Playwright is missing, CI included).
>>>>>>> origin/main

### Changed
- **Android launcher icon and splash use the carved gold feathers (fleet#19180).** The brand's detailed cut, inside the adaptive safe zone; the themed (monochrome) icon stays plain. The new images move the Expo fingerprint, so `runtimeVersion` is `eagle-live-4`: it needs a new APK.
- **The last of the old look is gone (fleet#19180).** README lockups and desktop icons are the brand's Eagle Live files; the practice page and `/` feed are the family dark (practice no longer follows a light computer); `app/expo-web` rebuilt with the brand favicon.

### Added
- **The Session tab's list can come from another machine (`EAGLE_LIVE_SESSION_DATA_CMD`, fleet#18609).** The command prints `session_data.build()`'s JSON where the ledger and tools are; a status set on this server still wins. Unset, nothing changes.
- **Kimi pushes a call's prep to the server (fleet#18890).** `POST /prep/event/{id}` (and `/api/eagle-live/prep/event/{id}`, write secret) takes `{prep, company, posting, reported_qa, notes}`, checks it (event id, venue, title, every question with `q` and `a`) and stores it stamped in `PREP_DIR/<id>/` through `prep/store`, where `GET /prep` lists it. `prep/build.py --event ID --start ISO --company C --push URL`, run as the kimi user, builds the pack without the calendar or the local store and POSTs it (loopback URL ending `/prep/event/<ID>` only, else exit 2). The timer keeps an existing pack and stamps `refreshed` when Kimi is not its user, instead of calling Kimi.
- **Prompter header: `FOR page ↗` next to `Universe ↗` (Tyler 12-20).** The link comes from the script's status entry (`GET /queue/status` -> `for_page`), which the host's Universe resolves from its own FOR pages; it is not a field on the queue item, so a page built later shows up on its own.
- **Kimi call copilot (`server/copilot.py`).** Start listening now also starts an AI that reads the live transcript with the call's brief, calendar event and a context any agent can set, and puts a suggested answer on Eagle Live as a card (`source: kimi`) when the other side asks a question. It runs on Kimi only (`EAGLE_LIVE_COPILOT_CMD` = the flat-plan `kimi` CLI, or Kimi's own API with `EAGLE_LIVE_COPILOT_KEY`); a command that is `claude` is refused. `GET|POST /calls/copilot` and the MCP tool `set_copilot` read and change its prompt, context and on/off; `scripts/copilot-replay.py` runs a recorded transcript through it.

### Changed
- **The call window is in the Eagle family dark: pale gold on night (fleet#19105, fleet#18945).** `design/tokens.css` (and its served copy) now copies the dark block of `brand.utopiamodels.ai/v1/eagle-tokens.css`: page `#0E0E10`, text `#EDEBE6`, accent and links pale gold `#EBE2C2` with `#141416` ink; success and record keep jade and ruby. The window stays dark when the computer is set to light. The bundled loader (`app/ui/index.html`) uses the same values instead of the old Clear sky cyan. AGENTS.md and README.md point to the brand `DESIGN.md`.
- **0.3.3: Alt+↑ / Alt+↓ are held only while Eagle Live is visible (#18644).** Hidden or minimized, the app releases them so another app (Universe's prompter) can take them; Alt+V, Alt+C and Alt+T stay global.
- **One status per script on the prompter, from the take pipeline (Tyler 12-20: "does QA held mean I recorded it and now it's up to the fleet?").** `Not recorded` -> `Recorded · uploading` -> `Rendering` -> `In Review` -> `Ready` / `Sent`, and `Stopped at line N of M` for a take that left lines unread. A failed check, stale preview or missing B-roll never shows as a hold: the fleet's checks read `In Review`, and the timeline drawer has no held state. `qa_held`, `qa_pass`, `cut`, `broll`, `final`, `shown`, `kept` are gone.
- The prompter moved to Universe (fleet#17485): `GET /prompter` redirects to Universe's `/prompter` page; `server/prompter.html` is deleted.

### Fixed
- **Cairo time everywhere (Tyler's audit 12-20, fleet#17412).** One shared formatter (`mobile/src/time.ts`, Africa/Cairo) for every clock and date in the app (Calendar, Calls, Prep, Past calls, Session, Rundown, Settings' build time) and the classic page; the calendar API defaults to Africa/Cairo instead of the machine's zone (UTC on the server).
- **Phone header (fleet#17412).** At 390 px the job or call name no longer sits over the tabs: on the phone it moves to its own line under the pill, cut with an ellipsis.
- **Card metadata & follow-up superseding (Tyler 12-19).** `/calls/card` now keeps `kind`, `line_id`, `confidence`, `ms`, and `supersedes`; when a follow-up card supersedes an earlier broad card, the earlier card is marked used/superseded so tapping `Used` never resurrects it.
- **Optional speakerphone re-arm off for loopback calls.** `EAGLE_LIVE_STT_REARM_AFTER_QUIET=0` keeps `Phone` from relabelling Tyler's own `me` audio as `THEM` after 60 s of far-end silence once the far end has its own loopback track (default stays `1`).

### Removed
- **Legacy `Next call / Open brief` card on the Prep tab (Tyler 12-19).** Prep now shows only the interview's calendar card and stamped prep packs; the raw markdown call brief no longer sits above them as a duplicate card.

### Fixed
- **Calls reconnect & on-camera readability (Tyler 12-19).** A dropped connection now shows `Reconnecting` instead of a frozen green `Listening` pill, and sticky action errors clear on reconnect. Prep polls with backoff and retries on `online` instead of staying stuck on `no answer from …:8448` until the tab is reopened. `SAY THIS` auto-fits type size to word count so long cards never clip below a 1080p fold, follow-up cards show a `Follow-up` badge, the header shows the active call instead of a stale `Job …` pill during a call, and the redundant `With <same title>` subtitle is omitted. `app/expo-web` rebuilt.
- **Calls pill reflects the call's own capture, and 24-hour Cairo times (Tyler 12-19).** `callsView.view()` no longer reads the idle voice-chat room to mark a live call `Idle`: an active call with `capture.alive` shows `Listening`, dead capture shows `Paused`, armed-not-started shows `Ready`. Prep and Past Calls times render in 24-hour Cairo (`en-GB`, `Africa/Cairo`: `Sat 18:00`, never `06:00 PM`). Pure view helpers split into `mobile/src/callsView.ts` with `calls.test.ts`; `app/expo-web` rebuilt.

### Changed
- **No-AI / AI-interview capture guardrail removed (Tyler 12-19).** Eagle Live always listens in and feeds cards on every call, even when an invite or calendar event says "no AI" or "AI interview": `policy_off()` is always False, `practice_live.capture_block()` is always None, and `callpolicy._default_mode()` always defaults to `full` (cards). `no_ai` arms no longer force listen mode or clear cards.

### Added
- Live eyes (UTO-23068, card c38e359d): `capture/screen_sender.py` streams the laptop screen, `server/screen_stream.py` on Ra frame-diffs it and serves the latest changed frame + change feed (`/latest.jpg`, `/changes?since&wait`, `/events`) to Eagle and Thoth; `scripts/screen_latency.py` measures change-to-agent latency (p50 149 ms, max 240 ms, local).

### Changed
- Desktop app loader (12-14): tries the eagle-host read-through edge (https://eagle-host.tail4016d7.ts.net:8449) first and Ra (:8448) second, in either order if the saved server is Ra; the edge origin has the same window commands. Rollback: localStorage `eagle-live.edge=0` (or config `"edge": false`) = Ra alone. Needs the shell swap (scripts/deploy-app.sh) to take effect.
- **Clear sky v2: jade success, ruby error, aligned to the one cyan (UTO-19710, brand #41).** Success #1fd8a4 (jade-11), error #ff949d (ruby-11), record/solid red #e54666 (ruby-9), solid green #29a383 (jade-9), in the vendored tokens, the app theme, prompter, feed and practice page; `app/expo-web` rebuilt.
- **Clear sky palette on every Eagle Live surface (UTO-19710, fleet-v2z4w; Tyler card 808bd36d, 12-14).** The laptop/phone app (`mobile/src/theme.json`, glass, `app/expo-web` rebuilt), the classic page (`design/tokens.css` = `app/ui/tokens.css`), the prompter, the feed, the practice page and the launcher take the brand's Eagle palette (https://brand.utopiamodels.ai/v1/eagle-tokens.css: Radix Colors slate + cyan dark, https://www.radix-ui.com/colors). The accent is cyan-9 with dark ink on it, never white; muted text is slate-11. No gold.
- **Window look: no background rectangle, a thin inset scrollbar (Tyler 12-14).** `tauri.conf.json` drops `windowEffects` (the blur-behind painted a rectangle behind the pill and the card), the two panels (pill, card) are the only things drawn (almost solid fill, no drop shadow), and the web build styles every scrollbar as a 6 px pill 4 px in from the card edge with the track pulled 12 px off the rounded corners and no arrow buttons, so it is never clipped. References: `docs/ui-reference/`. Needs an exe rebuild (`scripts/deploy-app.sh`); the web part is live on merge.

### Added
- **Post-call analysis after every call (UTO-23055, Tyler 12-18).** `server/callinsight.py` pairs each question THEM asked with Tyler's answer and scores it (headline first, STAR, length, specificity, ownership, fillers, hedging, on-topic, overlap with the prep card); `/call/end` writes `DATA/insights/<id>.json` and puts the summary on the after-call card (`postcall.analysis_summary`). `GET /calls/insights` lists every call with its outcome and the answer-pattern vs pass/fail table; `POST /calls/insights/<id>/outcome` and `POST /calls/insights/email` (an invite or rejection email) fill pass/fail and the tracker row. Runs only on transcripts Tyler's own listening produced.
- **Cross-call memory: every past call is context in the background of the open one (UTO-18114, ask 10153).** `server/callmemory.py` cuts each recorded call (`DATA/calls/*.jsonl`) into "THEM asked -> what ME said" pairs and indexes them (TF-IDF, no model, rebuilt only when a recording changes; common call words fold together, so "price" finds "how much does it cost"). `/calls/state` now carries `memory`: the open call's latest THEM question and the closest past answers, each naming its call; a pair from the same calendar event (the same person's last call) ranks first, and the open call's own lines are never returned. `GET /calls/memory?q=&k=` (and `/api/eagle-live/calls/memory`) asks it directly; MCP tool `recall_past_answers` gives it to Agent Eagle. Listen-only calls get none. Recordings now keep the call's `event_id`, and two calls opened in the same second no longer share one recording file.
- **Eagle Live opens on the Calendar (UTO-16472, ask 10470).** The laptop and phone app's Calendar tab is now the first tab and the home screen (Granola's shape: meetings coming up on top, past calls under them). The next meeting sits on top with a countdown ("in 4 min", "now"); every meeting with a video link has a **Join** button that calls `POST /calendar/join` (arms the call with the event's Prep, starts capture unless the no-AI policy bars it), opens the meeting (the desktop's `open_url`, the phone's Linking) and brings the Calls tab to the front. Who is in each meeting shows under its title. Web build `app/expo-web` rebuilt.
- **Eagle can shape the Session tab's run-of-show and close its blocks (UTO-16488, ask 10458).** `set_session_plan` items take a
  block's fields (kind, usd, minutes, at / end as "HH:MM" Cairo, ISO or epoch, ready), so "afternoon block 13:14 to 15:15" or "the
  Terac $44 study" become a timed or paid block instead of an untimed $0 task. New MCP tool `session_block` (POST /session/block) marks a
  block done / skip / open with its outcome; `session_rundown` now prints each block's $ and start. MCP server 0.4.0.
- `AGENTS.md` and the Eagle persona now name where the Session tab lives (`mobile/src/screens/Session.tsx`, `Rundown.tsx`,
  `server/session_rundown.py`), not the legacy Eagle Eye page, so Eagle can change Eagle Live itself with the person.

### Fixed
- Past calls inside the Calendar tab answered "HTTP 404" on the laptop: the web build reads `/api/eagle-live/calls/recordings` from the same origin, and the server registered the recordings reads only at the bare path. They now answer at both (UTO-16472).
- **Session tab: Up / Down scroll again, and the page says what it is (ask 10469, UTO-16476).** On the Session tab Up / Down always moved the log's selected row, so once a row was picked (or the log was reached) the session card, the status strip and the run-of-show above it could not be reached by keys (8x Down then 8x Up left the page at 644 px, not 0). Up / Down now scroll the page until a row is clicked; past either end of the log, or after Escape, they scroll again (`rowStep`, `Rows.move` returning false). The tab now opens on the session card (who, goal, started, steps done, Now), then "What Eagle is doing", "Today's plan" and "What happened", each under a heading with one line on what it is. app/expo-web rebuilt.
- **Plain arrows and Tab work whenever Eagle Live is open and not minimized (ask 8824).** `sync_plain_keys` marked the keys registered even when the OS refused one, and treated a minimized window as visible. It now checks each key, counts only a successful register, retries on the 2 s keeper tick, and releases the keys while minimized. Not compiled here (no cargo on the seat); needs a build on the Windows runner.

- Call STT: a phone on speaker into the laptop mic no longer puts the far end's words on Tyler's side (UTO-16353; the 12-11 Kyle
  call, where every line was ME and the card's "Asked" quoted Tyler). While the `them` track carries no speech, each `me` segment
  is judged by its sound (`Phone` in `stt/call_stt.py`): a voice coming out of a phone's speaker has almost no energy under 250 Hz,
  while Tyler at the laptop mic does. Those segments are posted as THEM. The cut is learned per call, every score is logged, and a
  band-limited mic (a Bluetooth headset) is never relabelled. `EAGLE_LIVE_STT_SPEAKERPHONE=off` turns it off.

- Desktop app: the deploy smoke test (`scripts/deploy-app.sh --stage`) passes again after the bundled UI was removed
  (UTO-14403; it failed 2/5 on Ra 12-11 ~21:30Z). The loader ignored the smoke config's `"ui": "bundled"` and only took an
  https server as the UI origin, so the smoke instance went to the real Ra (Expo `/app/`, no `window.eagleLivePanels`) instead
  of the smoke server. `"ui": "bundled"` now means the config's own `server` and its `/ui/app.html` (no Expo), and in
  `--smoke` only the app grants remote.json's permissions to `http://127.0.0.1:*` / `http://localhost:*` so that page can
  call `config` and `smoke_key`.
- Speaker Script: an empty script queue no longer leaves a blank screen; once the worker has the whole queue and it is
  empty, the speaker-script file is shown (the first script that reaches the queue takes over).

- Desktop app: **focus steal and WebView freeze** (UTO-15593, research/eagle-live-1212 sections 3-4). Re-asserting topmost on blur is one
  `SetWindowPos(HWND_TOPMOST, SWP_NOACTIVATE|SWP_NOMOVE|SWP_NOSIZE)` instead of dropping and re-setting TOPMOST (which could activate the
  window and take the browser's caret mid-call); only the interact key (Alt+C, or the tray item) calls `set_focus`, the page's Interact
  button does not; the 2 s keeper calls `keep_rendering` only when the window comes back on screen (plus a 30 s backstop) and
  `exclude_all` reads the capture affinity off the UI thread and queues a write only when a window drifted.

### Added

- **Persona packs and session-driver MCP tools** (Part of utopia-models/fleet#12795, step 12). `persona/eagle/` (PERSONA.md plus the skills session-driver, take-keep-redo, call-listen-notes) is loaded by the MCP server with `EAGLE_LIVE_PERSONA=eagle` as its `instructions` and as MCP prompts; `EAGLE_LIVE_PERSONA_DIR` loads your own pack and `EAGLE_LIVE_PERSONA_OVERLAY` adds a private one on top. New tools over endpoints that already existed: `session_rundown`, `queue_list`, `queue_go`, `queue_mark` (take keep/redo), `prompter_position`, `prompter_goto`, `take_start`, `take_stop`, `calls_state`. MCP server 0.3.0.
- **Session tab = a run-of-show** (UTO-13842, Tyler 12-11: "it's not just freeballed"). Today's money work as an ordered list of blocks (Terac, Handshake, VSLs, lead / account / network videos, loans, signings, calls): each with what it is, why it makes money, est. minutes, the ready material (script on the prompter, link, desk) and Done / Skip with the outcome recorded. Built from the fleet feed (`$EAGLE_LIVE_DATA/session-sources.json`), the prompter queue, today's calendar and Eagle's plan; timed blocks that are due come first, the rest by money per minute; NOW / NEXT lit; an end-of-session summary (blocks done, videos recorded, earned). `GET /api/eagle-live/session/rundown`, `POST /session/block`. Prior art: Rundown Studio / Cuez.
- Desktop app: a **Calendar** tab (UTO-13840), copied from Granola's "Coming up". The next 7 days grouped Today / Tomorrow / This week
  (`GET /calendar/upcoming`, read only; declined events, focus time, out of office, working location and birthdays hidden), a **Join**
  button on every event that has a video link (Meet, Zoom, Teams, Webex, Whereby; from `conferenceData`, `hangoutLink`, the location or the
  description), and your past calls below with summary and transcript. Join (`POST /calendar/join`) arms that event's call with its Prep
  (a brief made from the event unless one exists), starts listening unless the AI-interview policy bars it, and the app opens the meeting
  address in the browser (new `open_url` command, https only). A bar on every tab offers Join 1 minute before a meeting. The page re-reads
  every 5 minutes. New: `server/tests/test_calendar_join.py`.
- Eagle Live Prompter (UTO-13841): a labelled transport bar (Prev cue, Play/Pause, Next cue, Prev/Next script, Speed − / + showing "Speed 1.2×",
  Text size − / + showing "Text 48 px", Mirror, Voice follow), "Cue 3 of 12" in the header, a 3-2-1 before play, and hotkeys (Space, [ ], - +, M).
  The bare "A- / A+" is gone; each control names itself and its hotkey. Both scroll containers get `min-height:0`.
- Calendar tab: Past calls under the upcoming events, searchable (title, summary, follow-up), newest first; a call opens on its Summary with the
  Transcript one tap away and Copy transcript. `GET /calls/recordings` now carries `summary` and `followup`.
- Desktop app: signed self-updates (UTO-14403). `tauri-plugin-updater` reads
  `https://github.com/utopia-models/eagle-live/releases/download/updater/latest.json` 20 s after start and every 30 min,
  checks the minisign signature against the key baked in at build time, swaps the exe in place and restarts into it once the
  window has been minimized for a minute (or at once from the tray's new "Check for updates"). `scripts/publish-update.sh`
  builds, Authenticode-signs, updater-signs and publishes the feed (`--if-new` for a timer, so every merge reaches the laptop).
- Desktop app: when Ra does not answer, the window shows a full-window "Can't reach Ra, reconnecting (Tailscale on? hotel
  Wi-Fi sign-in?)" screen, tries again every 4 s and loads Ra's current UI the moment it answers (UTO-14403).

### Removed

- Desktop app: the bundled copy of the UI (`app/ui/app.html` inside the exe) and the loader's fallback to it. The exe now
  embeds only `app/ui/index.html` (`frontendDist: ["ui/index.html"]`); the `"ui": "bundled"` config switch is ignored.

- **Renamed to Eagle Live (UTO-13289).** Every user-visible "Eagle Live" in the web app (`/app/`, rebuilt export), the desktop page (`app/ui`, `app/web`), the window title (now `Eagle Live`; `eagle-live-pin.ps1` and `capture-audit.ps1` match the old and the new title), the Android permission prompts and the docs now reads Eagle Live. Kept for compatibility: the repo path, `server/eagle_live.py`, `EAGLE_LIVE_*` variables, `X-Eagle-Live-*` headers, `com.utopia.eagle-live` / `ai.utopiamodels.eagle-live` ids. One left: `server/feed.html`'s `<title>Eagle Live</title>`, which `server/tests/test_gateway.py:105` asserts. Screenshots: `docs/eagle-live-rename/`.
- **Model provider is the customer's (UTO-13289).** `EAGLE_LIVE_LLM` = `cli` (default; `EAGLE_LIVE_LLM_CMD`, else `claude -p`), `anthropic` or `openai` (any OpenAI-compatible endpoint: OpenAI, OpenRouter, Groq, Ollama) with `EAGLE_LIVE_LLM_API_KEY` / `EAGLE_LIVE_LLM_MODEL` / `EAGLE_LIVE_LLM_URL`, or `off`. Every model call (mock interviewer, debrief, Prep packs) goes through it. `GET /llm` reports the provider and whether a key is set, never the key. Tests: `server/tests/test_llm_providers.py`.
- **Gateway: many tenants on one host (UTO-12949).** `server/gateway.py`, copied from JupyterHub: one public port, one isolated `eagle_live.py` process per tenant (own `EAGLE_LIVE_DATA`, own 127.0.0.1 port, clean environment), started on first request. Per-tenant token (only its SHA-256 is stored; the tenant process gets an internal token instead) via `Authorization: Bearer`, a browser `?token=` that becomes an HttpOnly cookie, or the capability URL `/k/<token>` for the desktop app. Admin API `/hub/api/tenants` (add, list, rotate, stop, delete with purge) and CLI `gateway.py add|list|rotate|remove`; idle stop (`EAGLE_LIVE_GATEWAY_IDLE`) and a running cap (`EAGLE_LIVE_GATEWAY_MAX_RUNNING`). HTTP, SSE and the `/feed` WebSocket are proxied; redirects keep the prefix. `feed.html` now uses relative URLs so it works under a prefix. Replaces "the per-tenant queue on one shared server is not built yet". Tests: `server/tests/test_gateway.py` (real tenant processes: isolation, cross-tenant refusal, cookie, capability URL, WebSocket, rotate, purge).
- **One LiveKit room per call (UTO-12646).** `POST /calls` opens call `c_<uuid>` with its own room `call-<uuid>` (created through LiveKit RoomService) and per-room, per-role tokens (`capture` publishes `me`/`them` only, `stt` subscribes and publishes data, `viewer` is data only); `POST /calls/<id>/token` mints more for the open call, `POST /calls/<id>/end` (and `/call/end`, `/calls/reset`, the next `POST /calls`) deletes the room; `GET /calls/media` reports the plane (no secrets). No token is ever minted for a room not named `call-<uuid>`, so a call can never land in a shared or agent room. `EAGLE_LIVE_MEDIA=local` (default) needs no media server; `livekit` takes your own key pair (self-hosted or LiveKit Cloud). New `capture/eagle_live_capture.py`, the capture agent: gets its room and token from the server per call, publishes system loopback as `them` (and `--mic` as `me`), refuses a fixed token or any other room, and exits when the call ends. Tests: `server/tests/test_callrooms.py`.
- **Standalone APK build (UTO-12642).** `mobile/scripts/eagle-live-apk` no longer needs a fleet host: no device registry script, no vault, no fixed build user or default phone. With no config it clones `EAGLE_LIVE_APK_REPO`, signs with a local key made once in `EAGLE_LIVE_APK_HOME`, keeps the APK in `out/` and installs nothing; DEVICE is an adb serial or `usb`. `EAGLE_LIVE_KEYSTORE` takes your own key; `EAGLE_LIVE_APK_PACK` plugs in a team's vault and device names (`apk_secrets` / `apk_device`, template `examples/connector-pack/apk_vault.sh`); `EAGLE_LIVE_APK_DEVICE`, `EAGLE_LIVE_APK_RUN_AS` and `EAGLE_LIVE_APK_BUILD_WRAPPER` (build-apk.sh's host build limiter) are settings. The JSON line gains `apk`.
- **Call policy tenant settings (UTO-12635).** The build sandbox is no longer hard-coded to one company's domain: an ask's preview is `<contact>-<call>.$EAGLE_LIVE_BUILD_DOMAIN` (default `localhost`, so a standalone install works with no outside service). `EAGLE_LIVE_BUILD_CAP_USD` sets the cap (default 25), `EAGLE_LIVE_BUILD_LANE=module:<pack.py>` hands the job to a connector pack (`build_job(job) -> job`; none by default, nothing dispatched), and `EAGLE_LIVE_CLIENT_NAMES` / `EAGLE_LIVE_INTERVIEW_VENUES` add contact and venue names (no names are built in). `GET /calls/policy` reports the settings in force.
- **Per-user write tokens; no unix group or host secret file needed (UTO-12637).** `server/auth.py` decides who may write. Default `EAGLE_LIVE_AUTH=tokens`: Eagle Live's own store `$EAGLE_LIVE_DATA/tokens.json` (0600, sha256 only), managed with `python3 server/auth.py add <user> [--role write|approve|owner] | list | revoke`. A token works in `Authorization: Bearer` or `X-Eagle-Live-Write`, names the writer in the write log (X-Eagle-Live-Who cannot spoof it), and with the `approve` role signs off a take. A standalone server with no credential configured makes `$EAGLE_LIVE_DATA/owner.token` on its first start. `EAGLE_LIVE_AUTH=module:<pack.py>` plugs in a tenant's own `authenticate(headers)` (example in `examples/auth-pack/`); `off` is read-only. The shared secret file `EAGLE_LIVE_WRITE_SECRET_FILE` still works as user `shared` (any readable path; nothing checks a group). `eagle-live-say` and `eagle-live-load` read `EAGLE_LIVE_WRITE_TOKEN`, `EAGLE_LIVE_TOKEN_FILE`, `EAGLE_LIVE_WRITE_SECRET_FILE` or the owner token, and no longer default to `/etc/eagle-live/write-secret`.
- **Calendar and speech-to-text providers (UTO-12570).** Practice no longer assumes a fleet calendar script or an outside faster-whisper venv. `EAGLE_LIVE_CALENDAR` picks the calendar (none by default; `ics:` a Google/Outlook ICS feed or file, `json:`, `cmd:`, or `module:` a connector pack with `events(start, end)`); `EAGLE_LIVE_CAL_CMD` and `EAGLE_LIVE_CAL_EVENTS_FILE` still work. `EAGLE_LIVE_STT` picks speech-to-text: `local` (default) is the bundled faster-whisper (`scripts/setup-stt.sh` installs `server/requirements-stt.txt` into `$EAGLE_LIVE_DATA/stt-venv`; or this server's Python when it has faster-whisper; or `EAGLE_LIVE_STT_PY`), `openai` is BYOK against any OpenAI-compatible transcription endpoint, `off` keeps typed answers only. `GET /practice/providers` says which are in use and whether STT is ready.
- **`scripts/release-windows.sh` (fleet#12796).** Builds the release-profile eagle-live.exe on the deploy-app.sh path, signs it with scripts/sign.sh, and publishes it as GitHub Release `v<version>` with the asset `eagle-live.exe`, notes from this file and the SHA-256. Never publishes an unsigned exe (exit 6). eagle-live.utopiamodels.ai links `releases/latest/download/eagle-live.exe`.
- **`scripts/eagle-live-load`.** Script files (copy-draft v1s with `copied_from:` front matter, or plain prose) go into the record queue as real, recordable scripts: ready, counted, reached by Next, every spoken line on the VSLs tab. No read-only draft list (ask 8504).
- **Call recordings, analysis, practice from a call (UTO-11854).** With `EAGLE_LIVE_RECORD_CALLS=1` every final transcript line of a call is kept in `DATA/calls/<id>.jsonl` (past the 300-line window), with the title, cards and post-call panel. `GET /calls/recordings`, `GET /calls/recordings/<id>` (or `current`), `GET /calls/recordings/<id>/analysis` (talk ratio, their questions, ones left unanswered, longest turn, filler words, notes), `POST /calls/recordings/<id>/practice` (the questions THEM asked become a practice run, scored by the existing `/calls/practice/<id>/answer|finish`). Off by default; never captures during an AI-interview slot. Test: `server/tests/test_call_recordings.py`.

- **Practice mode (mock AI interviewer).** `GET /prep` and `GET /prep/<venue>` serve question packs (alignerr, micro1, terac, mercor, braintrust; each question names the story and source to use and the public URL it came from). `/practice` is the page: Start practice, the question is spoken (Kokoro, Voice v3, else the browser's voice), the answer is recorded from the browser mic for that answer only, transcribed locally (faster-whisper) and scored (length, filler words, STAR parts present or missing, the story it should have used). Each run is written to `/calls/practice/<id>`. Policy: while a calendar event titled "AI interview..." is on, practice and capture (`/calls/start`, `/calls/transcript`) refuse with 409 and a log line (`EAGLE_LIVE_CAL_CMD`).

- **`GET /calls/wait`**: `/calls/state` held open until the call changes (max 25 s), so the card producer reacts to a transcript line at once instead of on a 1 s poll. An ended call (`/call/end`) is no longer active.

- **NOT LISTENING.** `POST /calls/heartbeat` from the transcript producer; `GET /calls/state` carries `capture` and the Calls tab shows a red banner on an open call whose capture is dead (the phone shows it too: `/ui/app.html?tab=calls`, one column under 760 px).
- **Armed, never auto-listening.** `POST /calls/arm` loads the title, brief and mode from the calendar; nothing listens until the person starts the call (`POST /calls/start`).
- **Rehearsal.** `tools/rehearse/rehearse.py` replays a recorded call through `/calls/transcript` and the copilot, and writes a JSON report (question-to-card lag, sourced cards, phone parity, post-call row).

- **Call modes.** `POST /calls/mode` / MCP `set_mode`: copilot, listen-only, practice, brief, shown as a badge on the Calls tab (click cycles it). In listen-only a card or bullet is never kept, sent to /feed or drawn; the transcript is kept.
- **Pre-call brief.** `POST /calls/brief` / MCP `set_brief`: a scrollable markdown panel, kept through the call.
- **Cards.** The newest open card is large, older ones dim, a Used button clears one (`POST /calls/used`). A new card brings the Calls tab up whatever tab is open.
- **After-call panel.** `POST /call/end` (MCP `end_call`) and `POST /calls/postcall` (MCP `set_postcall`): summary, what they asked, follow-up status and draft, build line.

### Removed

- **All voice code.** Eagle's voice moved to a laptop LiveKit client and a tray icon, so Eagle Live no longer joins a room, listens or speaks. Deleted: `app/ui/talk.js`, `app/ui/mode.js`, `app/ui/backoff.js`, the bundled LiveKit client, `connectors/livekit/`, `connectors/talk/`, Alt+E / Alt+M and the `talk_log` command in the app, `/talk/*` and the voice settings proxy (`EAGLE_LIVE_VOICE_URL`, `EAGLE_LIVE_SWITCH_URL`) in the server, the live transcript under SETTINGS, and the Voice / Ears / Mode / wake rows (SETTINGS keeps one read-only row, `GET /settings` -> `{"call_live"}`). VSLs, Calls, Settings, Alt+V and the always-on-top window are unchanged.

### Changed

- **The app's page is served by the server; a UI change needs no rebuild.** `GET /ui/<file>` serves `app/ui/*` from the server's checkout, read from disk on every request (html/js/mjs/css, one level, no path escape); `GET /health` carries `ui: {commit, hash}`. The bundled `app/ui/index.html` is now a loader: it checks `<ui>/health` (config `ui`, default `https://ra.tail4016d7.ts.net:8448`) and sends the window to `<ui>/ui/app.html`, or falls back to the bundled `app.html` (the real page, renamed from `index.html`). The page reloads itself when `/health` `ui.hash` changes and no take records. `app/capabilities/remote.json` grants that origin the same permissions as `default.json` (Tauri v2 remote API access), and `build.rs` declares the app's commands (`config`, `talk_log`, `selftest_report`, `win_ctl`, `smoke_key`) so a capability can grant them. `--selftest` now reaches the page through `config().selftest`. `scripts/deploy-app.sh` moved into the repo. Test: `server/tests/test_ui_served.py`.
- **Removed: the 400 ms `/prompter/snap` poll, `POST|GET /prompter/snap`, the `snapshot` command and `live.png`.** Eagle Live's own picture is one DevTools screenshot on request (fleet `eagle/laptop/fast.py eagle-live`, port 9340). `capture-audit.ps1` keeps the affinity leg only.
- **Three tabs: VSLs / Calls / SETTINGS; no Ears / Voice / MIC pill.** Speaker Script is renamed VSLs and comes first; the queue bar (◀ n/m Next ▶), the VSL / TAKE header and Top show on VSLs only. Calls is the live call only. The top-right pill is gone (talk.js keeps the LiveKit audio link, Alt+E / Alt+M and the SETTINGS rows; it records the link state as `data-talk-*` on `<body>`); the Windows tray mode icon is the mode switcher. `server/tests/test_ui_script_default.py::test_one_top_row_talk_script_context`, `test_panels_ui.py::test_eagle_live_has_no_diagram_or_app_tab_and_no_user_visible_mouth` and `test_talk_mode_ui.py::test_mode_is_in_settings_and_the_pill` still assert the old label and pill markup. The gateway Mode row in SETTINGS stays (the pill's mode chip went with the pill). The exe embeds the UI, so it needs a rebuild.
- **`POST /bullets` (MCP `post_bullets`) and `POST /lines` (MCP `post_line`) land on the Calls tab.** A bullets card is written to the `/calls/state` store (ASKED = `for`, SAY = the bullets); lines go to its transcript (an interim replaces that side's partial). The dead CALL view (`#m-call`, `#sugs`) and its feed renderer are removed; `/feed` frames are still sent for `server/feed.html`. Test: `server/tests/test_bullets_land_on_calls.py`.

### Fixed

- **Calls Clear clears.** The button called `/calls/reset`, which needs the write secret the app does not hold, so the server refused and only the screen hid old rows. It now calls the new `POST /calls/clear` (display-API auth, like `/bullets`): transcript and cards are emptied, the call stays open.

### Added

- **A 📌 Pin button for single-script mode (fleet#11013).** The app's Pin button beside Next calls the existing `POST /queue/pin` (`{"id"}` pins, `{"id": null}` releases; shown as `pin` in `GET /queue`); `/queue/pin` now also accepts the display token the app holds, not only the write secret. While pinned, Next / Right and Left step the pinned script's lines instead of changing scripts. Version 0.3.2: the exe embeds the UI, so it needs a rebuild and signing.
- **One mode control: Alt+E / Alt+M ask the voice gateway, read it back, and show an error on failure (Tyler 2026-12-03).** With `EAGLE_LIVE_SWITCH_URL` + `EAGLE_LIVE_SWITCH_TOKEN` (or `EAGLE_LIVE_SWITCH_TOKEN_FILE`) set, `GET/POST /talk/mode` reads and sets the agent's mode on the gateway's `/switch` (Live = conversation, Listen only = recording, Idle = idle) and the app draws only what the gateway reports: the Ears and Voice dots, a `Mode:` chip in the pill (click to step) and a `Mode` row in SETTINGS (left/right). A refused or unreachable switch shows its error in red with the old state still drawn; a gateway that answers 200 but keeps the old mode is an error too. The URL and token stay on the server, never on the laptop. The start state is the gateway's, the state is re-read every 2 s (a voice phrase changes it too), and the hotkeys no longer need the LiveKit room to be up. Alt+E: ears on -> Idle, off -> Listen only. Alt+M: voice on -> Listen only, off -> Live. Without the two variables nothing changes (the switches stay this page's LiveKit attributes). Tests: `server/tests/test_talk_mode.py`, `test_talk_mode_ui.py`, `app/ui/mode.test.mjs`. The exe embeds `app/ui`, so it needs a rebuild and signing.
- **Window controls: Minimize, Maximize/restore, Close (top-right, click only) and an always-on-top pin.** Always-on-top is now off by default and toggled by the pin (kept in `ontop.flag` beside the exe); the window size and place were already remembered (`window.json`) and a maximized window is not remembered. Version 0.3.1 (the brief said v0.2.1, but the app is already past it). The exe embeds the UI, so it needs a rebuild and signing.
- **A script shows its take record.** `POST /queue/mark` takes `take: {take_id, job, state, verdict, why}` (or null) from whatever owns the take record; the queue and `GET /speaker-script` carry it as sent and the header draws it as `TAKE #<job> · <state> · <verdict>`. `GET /queue?texts=1` adds each script's text, for a recorder that checks a take against the other scripts. Test: `server/tests/test_queue.py`. The exe embeds `app/ui/index.html`, so it needs a rebuild.
- **A redo says why on the script.** `POST /queue/mark {"id","state":"redo","reason"}` keeps ONE line on the queued script (it survives the feed's reloads and clears when the script is recorded); `GET /speaker-script` carries `redo` and the header draws it as `REDO <line>`. Test: `server/tests/test_queue.py`.
- **A script its producer holds is not ready, and the queue bar shows its script-to-screen table.** `POST /queue` takes `held: {id: reason}`; a held script (even the one on screen) is not counted ready and Next skips it, until it is sent again. The bar appends the table from `meta.table` (rows found on screen, browser actions) after the label, or `HELD: <reason>`. Test: `server/tests/test_queue.py`.
- **`script_changed` on `GET /events`, and the header reads `<Type> · <company> · <job>` (eagle#19887).** Every Next, Prev, arrow key or `{"id"}` through `POST /queue/go` pushes one `event: script_changed` (`id`, `type`, `company`, `job`, `label`, `via`, `timestamp`) and appends it to `cursor.jsonl`. `GET /speaker-script` carries `label` (from the queue item's `meta.label`, or `meta.type/company/job`); the green header draws it. Test: `server/tests/test_script_changed.py`.
- **A pre-loaded script queue with a Next button.** `GET/POST /queue`, `POST /queue/go {"step"|"id"}` and `POST /queue/mark` hold every ready script on the server; **Next ▶** / ◀ in the header and Right / Left on the Speaker Script tab show the next one in one round trip (200 loaded, 40 presses in the real page: p50 81 ms, max 469 ms, `scripts/queue-e2e.py`). `/speaker-script` now carries `sha` and `queue {id,pos,count}`. The exe embeds `app/ui/index.html`, so it needs a rebuild.

### Removed

- **The Eagle Script tab and every live-browser hook around a take**. The browser capture is recorded
  separately after the take, so Eagle Live no longer shows or serves the agent's cue table: the tab, `GET/POST /horus-script`
  (+ `/undo`), `horus_script` in `GET /state`, `EAGLE_LIVE_HORUS_CUES` / `EAGLE_LIVE_HORUS_STATE`, `eagle-live-say --horus`,
  `eagle-live-oneshot eagle`, and the Top button's call to the laptop browser session (`127.0.0.1:18791/vsl/top`). Tab now cycles
  TALK, SETTINGS, Speaker Script. The script screen, mic/camera recording and take upload are untouched.

### Added

- **Clip player: `/player` plays the row's pre-recorded clip full screen on every cursor move (the deployment's clip player ask).** One `<video>` page served by the display server follows `GET /events`; each change of `current_line_index` plays `$EAGLE_LIVE_CLIPS/<slug>/row-<i>.webm` (default `$EAGLE_LIVE_DATA/clips`) from its start (Down plays the next row's, Up replays the previous row's), warming the next rows' files. It takes no keys and never posts the cursor, so Down/Tab stay Eagle Live's. A row with no clip shows a red "no clip for row N" card and sets `clip_banner` in `GET /state` (and `GET /player/banner`), which the app draws as a red bar; the next row with its clip clears it. `POST /player/log` / `GET /player/log` keep each start (`ms_from_cursor`). Open it: `scripts/windows/launch-player.ps1 -User <windows user> -Slug <slug>` (Chrome `--app --kiosk` in its own profile; no compile). Test: `server/tests/test_player.py` (synthetic 2 s clips, real Chromium; starts measured 6 to 80 ms after the cursor event over 8 runs).
- **The hand-off: Down into an `[AI voice]` section starts the voice agent and swaps the face card for the orb.** On the Speaker Script tab, the reader's Down key onto the first line of an `[AI voice]` section (coming from a line that is not `[AI voice]`) does two things once: the app POSTs `studiod` `face orb` on its own machine (loopback, beside OBS: hides the `--face-source` scene item, default `Face`, and shows `--orb-source`, default `Orb`, in the program scene; `face cam` reverses it), and POSTs the server's new `POST /handoff {"section","line"}`, which runs `EAGLE_LIVE_HANDOFF_CMD` (`{section}`, `{line}` shell-quoted) in the background once per take; a second post for the same take answers `"already": true` and runs nothing, so Up / Down across the boundary never starts a second voice agent. `POST /handoff {"done": true}` (the voice agent's last line) stops the take through the same switch as `POST /vsl` (the contract's auto-stop). `GET /handoff` and `GET /state` (`handoff`) show it. Only the reader's Down key fires it; nothing else calls it.
- **SETTINGS shows the live transcript** (the same `GET /talk/transcript` feed as TALK) under the settings rows.

### Removed
- **QC and APPROVAL tabs** (2026-11-22). Tab cycles TALK, SETTINGS, Speaker Script, Eagle Script. `GET /qc`, `GET /approval` and `POST /approve` stay on the server for agents.
- **Speech-follow is gone: nothing listens to the reader to move the prompter.** `app/ui/follow.js`, the Vosk recognizer and its fetch, Alt+F, `POST/GET /prompter/follow` and the server `FOLLOW` switch are deleted. Only the reader's own keys move the position (Up / Down, Left / Right, Home, the wheel, a clicker); `server/tests/test_no_speech_follow.py` replays me / them speech over every transcript path and asserts the position holds, and that key reports still move it.

### Added
- **The reading cursor is published: `GET /state` carries it, `GET /events` pushes it, `cursor.jsonl` logs it (0.3.0).** Every move of the line cursor on the Speaker Script tab (Up / Down, the global hotkeys, a click on a row, a shortened script) is posted by the app to `POST /prompter/position` and kept server-side: `current_line_index` (0-based), `current_line_text`, `total_lines`, `script_id` (sha of the live script), `script_name`, `part`, `parts`, a monotonically increasing `seq` and `updated_at`. `GET /state` has them at the top level. The change is pushed on `GET /events` (Server-Sent Events, one `event: cursor` per move, `id` = seq, the cursor now on connect), on `GET /cursor?since=<seq>&timeout=<s>` (long-poll), and appended to `$EAGLE_LIVE_DATA/cursor.jsonl` (override `EAGLE_LIVE_CURSOR_LOG`). An unchanged post (the app re-sends every 5 s so a restarted server learns it) does not bump `seq`. Read it: `curl -s http://127.0.0.1:18787/state`; wait for the next move: `curl -s "http://127.0.0.1:18787/cursor?since=$SEQ&timeout=60"`; watch: `curl -sN http://127.0.0.1:18787/events` or `tail -f $EAGLE_LIVE_DATA/cursor.jsonl`. Measured, 20 real ArrowDown presses in the real page (`scripts/cursor-e2e.py`): key to event p50 4.9 ms, p95 14.3 ms; key to `/state` showing it p50 12.5 ms, p95 32 ms.

### Changed
- **The Speaker Script tab lights the line he is reading, not the next one.** The "NEXT" marker and the lead colour one line ahead are gone; the current row is outlined and carries a ▶. The exe embeds `app/ui/index.html`, so it needs a rebuild.

### Added
- **Reader's own keys, lead marker, QC tab (ask 821).** Voice-follow is OFF by default (server `FOLLOW` and the page; Alt+F still turns it on). On the SPEAKER SCRIPT tab the global Up / Down step the current line and a `▶ NEXT` marker sits one line ahead; only his keys move the cursor, and each step is reported to `POST /prompter/position`. A new read-only QC tab shows the QA checklist (`EAGLE_LIVE_QC_FILE`) and the last vsl_qa verdict (`EAGLE_LIVE_QA_VERDICT`) from `GET /qc`. `scripts/windows/keys-sendinput.ps1` proves Down / Up / Alt+E / Alt+M with synthetic SendInput keys while the foreground window is full screen.
- **The agent writes the script tabs itself: `POST /speaker-script`, `POST /horus-script`, `GET /state`, and the `eagle-live-say` CLI.** A POST (JSON `{"text"}` or the raw text) replaces the live file the tab and vsl-follow already read, atomically (temp file + rename), and answers `{ok, bytes, sha, at}`; the open tab shows it on its next 2 s poll. `GET /state` is one JSON: his script (text, sha, mtime), the cue sheet summary with the current cue, the take (name, recording), and the front tab (the app now reports it to `POST /state/front`). Writes need the `X-Eagle-Live-Write` header to match the file named by `EAGLE_LIVE_WRITE_SECRET_FILE` (mode 0640, group `fleet-eagle-live-write`; read per request, never logged); without it the server stays read-only. Every write is appended to `$EAGLE_LIVE_DATA/script-writes.jsonl` (who, when, sha) and the previous text is kept, last 20, with `POST /<tab>/undo` to restore it. An empty text is refused so a bad call cannot blank the tab. `scripts/eagle-live-say` is the CLI: no args reads `/state`, a file or stdin writes the speaker script, `--horus` the cue sheet, `--undo` restores.
- **Voice follow: the prompter highlights the word you are saying, from open-source parts**. Vosk runs in
  the window as WebAssembly on the mic; a cadence clock (your measured words per second, paused by a voice-activity
  detector) moves the highlight and the recognized words correct it, placing it on or ahead of your voice. Replayed on a
  recorded 146 s read in the real page: median lag -576 ms (ahead), p95 403 ms, no move during a 2.4 s pause. It replaces
  the agent-side follower that jumped whole lines from final utterances about 3 s behind. `scripts/fetch-voice.sh` fetches
  the recognizer and the model (pinned by SHA-256); `scripts/follow-bench.mjs` and `scripts/follow-e2e.py` measure it.

### Changed
- **HORUS SCRIPT lights the current cue within 0.4 s, not 2 s**: the tab polls `/horus-script` every 400 ms while it is open, so the lit row follows vsl-follow's `state.json` instead of trailing it by up to a 2 s poll.
- **No 'changed HH:MM' marks on the SPEAKER SCRIPT and HORUS SCRIPT tabs.** The server sends `changed: null` on every line and cue and the page renders nothing for it. The app embeds `app/ui/index.html`, so the exe needs a rebuild to drop the marks it already shows.
- **The window is the reader's: drag it by its header, resize it by its edges, minimize it and it stays minimized.** The
  header is a drag region (`data-tauri-drag-region`), the window has a 480x270 floor, and every move and resize is written
  to `window.json` beside the exe, which the next launch opens at (a rect that meets no monitor falls back to the bottom-left
  slot). The 2 s keeper no longer un-minimizes: a minimize by Alt+V, the taskbar or Win+D sticks until Alt+V or the taskbar
  brings it back (the reader, 2026-11-17: "when I do Alt+V to minimize Eagle Live, it comes back after 10 seconds"; "I would
  like to be able to move Eagle Live around... and change the size of it"). `scripts/windows/eagle-live-pin.ps1` matches: it keeps
  Eagle Live running and topmost, never its place, size or minimized state, and remembers the rect in the same file.

### Fixed
- **The talk room is joined once at a time, and a failed join backs off.** A failed connect scheduled a retry in 5 s and
  its own cleanup disconnect scheduled another in 3 s, so the joins doubled every round: 2855 "join failed" lines in 73 s
  (about 100 a second) while the room's server was unreachable on 2026-11-17, and the WebView2 renderer crashed, leaving a
  dead bar. Now one join is in flight at a time, one retry is armed at a time, the wait is 5 s doubling to 60 s with up to
  25% jitter, and a successful join resets it (`app/ui/backoff.js`, unit-tested with `node --test app/ui/backoff.test.mjs`).
- **`POST /prompter/snap` works in every mode** (issue 14117). The app wrote `live.png` only while RECORD showed a
  script, because the snap check sat inside the RECORD-only goto poll; on any other tab, or with no script, a snap request
  only moved the counter. It now has its own 400 ms poll, so laptop-eye on Ra (which bumps it every 2 s and draws
  `live.png` into its frame of the laptop, the window being excluded from capture) sees what Eagle Live shows, whatever tab.
- **The SCRIPT tab shows only the spoken lines, at a readable size, in a smaller window** (2026-11-16,
  recording a custom VSL from an outline: "I'm barely able to read the script. The text is extremely large... literally taking
  up half the screen... there's this section called coach on part... build", eagle-live#15; #16-#20). The coach bar, build log,
  part heading and on-screen cues are hidden on SCRIPT. The type size is 22 px by default under a new store key (a drifted
  stored size is dropped), capped at 40 px; the reading line sits at 10 %. The window opens as the bottom-left quarter of the
  primary monitor, is resizable, and stays where the reader puts it. `parse_takes` (and the page, the same rule) drops
  headings, `>` coaching notes, `Coach:` / `Coach on part N:` / `Note:` / `Direction:` / `Cue:` labels, rules, whole-line
  `[...]` / `(...)` directions and `[show]` / `[scout]` cues inside a part, and strips list markers, so an agent's line numbers
  stay the screen's and the arrows never step onto a hidden paragraph. Header HUD and key legend are one row each. A part
  built while the prompter was hidden is built again when it shows. Replay test `server/tests/test_spoken_lines.py`; the
  smoke test checks only spoken lines render and counts the rows that fit.

### Added
- **Talk: device self-check** (`eagleLiveTalk.selfCheck()`). Runs on joining the room, on every device change and on every
  entry to the agent's `conversation` mode. It checks three things. **Playback:** the agent's audio plays on a speaker
  output, never a Hands-Free, headset or DJI one, and is pinned there with `setSinkId`. **Mic:** Ears uses the DJI mic,
  above digital silence. **Heard:** the raw mic rises 10 dB within 1 s of the agent's next line. No tone is played: the
  agent's own voice is the probe. Rows go to `POST /talk/selfcheck` (kept in `DATA/talk-selfcheck.jsonl`; `GET` returns
  the last run). The server adds a floor row (`EAGLE_LIVE_FLOOR`, `EAGLE_LIVE_FLOOR_OTHER`) and has the voice agent speak one
  fixed line (`EAGLE_LIVE_VOICE_URL` `/say`) only for a failure with no fix. `POST /talk/selfcheck/run` asks the app to
  run it.
- **A smoke test every build runs before it is staged** (`scripts/smoke/smoke.py`): the built exe on the real Windows box
  with `--smoke` (WebView2 DevTools port, own profile, no global shortcuts; `smoke_key` presses Alt+V / Alt+R / Alt+E /
  Alt+M through the same `hotkey()` the shortcuts run), driven with real key and wheel input against a throwaway server
  with a dry VSL switch. Screenshot per step; exit 0 only when all pass.

### Fixed
- **Tab reaches SCRIPT**: TALK, SETTINGS, DESKS, AGENTS, SCRIPT, then TALK again. Tab works on SCRIPT with no script loaded.
- **The selected row follows the arrows** in SETTINGS and DESKS (`scrollIntoView({block: "nearest"})` each time the
  selection moves, clear of the key legend); before, Down moved the selection below the window and the list stayed put.
- **Ears publishes with DTX and RED off** (plus `voiceIsolation`, mono, the speech preset; echo cancellation, noise
  suppression and AGC stay on). What the agent decoded from a quiet laptop mic was 536 Hz bursts at -30.7 dBFS RMS.
- **Alt+R records a VSL take** from any app, and the SETTINGS panel's first row ("Recording") does the same by keyboard. 
  Both, and an agent's own "record", `POST /vsl` (`{"toggle": true}` or `{"on": bool}`): the server answers at once and
  runs `EAGLE_LIVE_VSL_START_CMD` / `EAGLE_LIVE_VSL_STOP_CMD` in the background, one at a time; `EAGLE_LIVE_VSL_STATE` (a file that
  exists while a take records) is the truth, and `/health` carries it as `vsl`, so the red REC pill and the row always
  agree. Alt+R is native (main.rs POSTs on its own thread); the page paints the asked-for state in the same frame.

### Fixed
- **Tab, Alt+E, Alt+M and the arrows act at once while another app is in front.** WebView2 treated the on-screen,
  always-on-top window as backgrounded/occluded behind the foreground app: timers parked and frames not drawn, so a key's
  eval ran but nothing showed until a window change woke the page (Alt+V, a native minimize/restore, was the one key that
  did). The WebView now runs with occlusion backgrounding and timer throttling off, the 2 s keeper re-marks it visible
  if it drifted, every poll waits for its own last answer (no request pile-up on the page's connections), and SETTINGS
  changes show in the same frame and sync in the background.
- **Alt+V Alt+V minimizes Eagle Live** from any app; the same again brings it back. Before, the window keeper un-minimized
  the window every 2 s, so a minimize never stuck. Parked this way, the keeper leaves it minimized (content protection
  still holds); restored from the taskbar, it is kept on screen as before after 3 s. One Alt+V does nothing. No rule
  about when Eagle Live shows: it still opens on screen. Tests: `app/src/park.rs` (`rustc --test`), `server/tests/test_minimize.py`.

### Fixed
- **The prompter's script survives a restart.** `POST /script` records its choice in `$EAGLE_LIVE_DATA/current-script` and a
  restarted server shows it again, instead of falling back to `EAGLE_LIVE_SCRIPTS` (a deploy-time default that had become a
  past client's script and kept coming back on top). `POST /script {"clear": true}` takes a script down: the prompter
  shows "no script yet". Replay test: `server/tests/test_script_survives_restart.py`.

### Added
- **Talk: loopback check.** `await eagleLiveTalk.loopback()` plays a short tone through each audio output (`setSinkId`) and
  measures it on the mic, raw and with echo cancellation on: per device `heard` (12 dB over the room) and `cancelled_db`.
  The last report is on the server at `GET /talk/loopback`. It shows which speaker the agent's voice leaks back from.

### Added
- TALK mode: the overlay's default when no take is recording and no call is live (it said CALL while you were only talking to
  your agent). A plain live transcript, your speech and the agent's spoken replies, newest at the bottom, partials shown
  live and replaced by the final. `GET/POST /talk/transcript` on the server; `connectors/talk/lines_forwarder.py` (+ a
  systemd user unit) feeds it from a voice gateway's `lines.jsonl`. The CALL and RECORD tabs are unchanged.
- MCP connector: `EAGLE_LIVE_MCP_PUSH_CH` picks which sides are pushed as channel events (`me,them` by default). Set it to
  `them` when the agent already hears the user's own speech another way, so ME lines are not delivered twice.

### Fixed
- MCP connector: the first lines of a call were never pushed. `POST /lines` starts a call, and the pusher skipped
  every new call to its current end. Now only a call that was already running when the connector started is skipped.

## [0.2.0] - 2026-11-13

First public release. The repository starts a fresh history at this version.

### Changed
- **Eagle Live is now only a display.** The server no longer listens, transcribes or calls a model: it shows what is
  posted to its API. Removed: the `/ears/*` audio endpoints, the built-in speech-to-text and the Claude bullet writer,
  the take review, `scripts/desk-ears.sh` and every credential setting (`ANTHROPIC_API_KEY`, `EAGLE_LIVE_CREDS`,
  `EAGLE_LIVE_MODEL`, `EAGLE_LIVE_USER_NAME`, `EAGLE_LIVE_RULES_EXTRA`, `EAGLE_LIVE_KEYTERMS`).
- Take recording is off unless `EAGLE_LIVE_CAM` is set (it was on, against a default stream URL).
- The app's CLIENT tab is gone, and so is its built-in list of author names to hide: list them in the app's config
  as `"hideLabels": [...]`.

### Added
- Display API: `POST /lines`, `GET /transcript`, `POST /bullets`, `POST /status`, `POST /script`,
  `POST /prompter/note`, and an OpenAPI 3.1 spec (`docs/openapi.yaml`, served at `/openapi.yaml`).
- `EAGLE_LIVE_TOKEN`: a bearer token required on every POST.
- `connectors/mcp/`: an MCP server (standard library only) with tools to post lines and bullets, set the script,
  status and note, and read the transcript; `EAGLE_LIVE_MCP_PUSH=1` pushes new lines into a Claude Code session.
- `connectors/livekit/`: a bridge from a LiveKit room's standard transcription to `/lines`, and a page that publishes
  both sides of a call (mic = `me`, screen-share audio = `them`) into a room.
- `examples/` (curl, a minimal agent loop) and `docs/architecture.md`.
- A window that connects mid-call receives the call's last 8 lines; the app and the browser view dedupe by `seq`.
- Desktop app: talk to an agent in a LiveKit room. **Alt+E** toggles Ears (your mic into the room), **Alt+M** toggles
  Voice (the agent's replies); both persist across restarts, publish as participant attributes, and every switch is
  logged through `POST /talk/log`. The agent's audio is muted while you speak (barge-in).
- Prompter: global keys (Alt+↓/↑ from any app; plain Tab, ↑, ↓, ←, → global, released and retaken with Alt+K),
  Alt+T next tab, a key legend, cue styling for `[show]` lines, 32 px type.
- Prompter driving API for agents: `POST/GET /prompter/position` (where the reader is), `POST /prompter/goto` (jump to a
  part and line), `POST /prompter/follow` (Alt+F toggles speech-follow), `POST /prompter/snap` (the app writes a
  picture of the prompter, since the window is hidden from screen capture).

## [0.1.1] - 2026-11-12

### Added
- App prompter for recording: continuous scroll at a set speed (px/s) with a reading line and the current line
  highlighted; keyboard and presenter-clicker control (play/pause, line step, speed, type size); see README.
- App RECORD tabs SCRIPT | CONTEXT | DO NOT SAY (`/prompter/context`), a BUILD strip (`/buildlog`), and a CLIENT tab
  shown when the server serves `/prompter/clients`.
- `eagle-live.exe --selftest` times each prompter key (keydown to painted frame), reports the window's display affinity,
  and writes `selftest.png` from WebView2's CapturePreview.
- Cargo profile `fast` (`EAGLE_LIVE_PROFILE=fast app/build.sh`): a rebuild recompiles only the app crate.

### Changed
- Prompter type: SCRIPT and CONTEXT share one smaller size (18 px default, CSS `--type`, Ctrl +/− moves both); the
  2nd part of a real script shows 10 lines where 44 px showed 5. The reading line sits a fifth of the way down.
- A recording take never starts on its own: Space only plays/pauses the scroll; R starts a take (app and
  `prompter.html`).
- Mouse wheel / trackpad scroll pauses the auto-scroll (manual always wins); wheel line-mode deltas scale to the type.
- Author attribution ("(name, …)" in a title, "name:" before a line) is never shown.
- Less work behind the cursor: the scroll's animation loop runs only while playing (0 frames/s paused, was 60), and the
  2 s window check reads first and re-applies capture exclusion / topmost only when they drifted (was
  SetWindowDisplayAffinity + SetWindowPos every tick).
- `--selftest` also reports the idle frame rate.
- The app window is always hidden from screen capture (WDA_EXCLUDEFROMCAPTURE), checked every 2 s; the toggle is
  gone. The script poll is every 2 s (was 5 s).

## [0.1.0] - 2026-11-12

### Added
- First release as its own repository: the server (`server/eagle_live.py`), the desktop app (`app/`, Tauri, Windows x64
  build), the prompter and desk-link pages.
- Configuration by environment variables or a `KEY=VALUE` file (`--config`, `$EAGLE_LIVE_CONFIG`, `./eagle-live.env`),
  with a single data directory (`EAGLE_LIVE_DATA`).
- `ANTHROPIC_API_KEY` support for the Claude calls, besides the OAuth credentials file.
- Desktop app reads its server/media URLs from `EAGLE_LIVE_SERVER` / `eagle-live.json` / its config dir.
- CI: server tests, a secret and private-path scrub, and a Windows cross-build; tagged releases are Authenticode-signed.
