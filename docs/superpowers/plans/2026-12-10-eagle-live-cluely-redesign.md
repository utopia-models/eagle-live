# Eagle Live Cluely redesign (2026-12-10, UTO-11765)

Prior art: Cluely desktop app | https://cluely.com | copy. Research (measured from Cluely 2.0.214 and Hello Interview / Final Round AI):
`eagle-live-ui-research/cluely-handson.md`, `prep-copy-spec.md`, mockup A. Decisions are Tyler's card 12-10 ~13:35 Cairo.

Boundary: PR eagle-live#65 (`eagle/talk-modes`) owns voice modes / talk-to-Eagle (`talk.ts`, `TalkToEagle.tsx`, `talk_eagle.py`). This plan mounts
`TalkToEagle` unchanged and never edits its logic; every PR rebases on main first.

## 1. LOOK (mockup A: Cluely's own glass)
- [ ] `theme.json` palette replaced by A's measured values: glass `hsla(252,10%,10%,.8)` (opaque `#18171c` base on the phone/web page), ring `rgba(207,226,255,.24)`,
  grey button gradient `#2e3039 -> #272a31`, blue button gradient `#0544a9 -> #022c70`, blue text accent `#81b6ff`. `theme.test.ts` keeps contrast (AA) and "no old palette".
- [ ] Shell = Cluely's shape: a pill (logo, tab chips, state, menu) and one glass card under it, 6 px gap, 22 px radius, 5-layer shadow.
- [ ] Wide window: the card fills the space (no `maxWidth` caps in `App.tsx`, no black bars); phone: same pill + card, edge to edge.

## 2. WINDOW (Tauri shell, `app/src/main.rs`, `park.rs`, `tauri.conf.json`)
- [ ] Never minimizes: `skipTaskbar`, `minimizable:false`, the 2 s keeper un-minimizes, Alt+V hides/shows (`hide()`/`show()`), no minimize button.
- [ ] Click-through by default: `set_ignore_cursor_events(true)` + 30 ms hit-test thread over rects the page reports (`hit_rects`); Alt+C = Interact.
- [ ] Close/quit from a small menu on the pill and the tray (tray: Show/Hide, Interact, Quit); the X is gone from the window frame.
- [ ] Rebuild with `scripts/deploy-app.sh`, reload the Eagle Live window so it shows the new build.

## 3. CALLS (Final Round / LockedIn live layout)
- [ ] Live: transcript one side, ONE big suggested answer the other; older suggestions fade (opacity steps), mark used; the brief before the call.

## 4. PREP (Hello Interview + Final Round AI, `prep-copy-spec.md`)
- [ ] S1 home: next interview from the calendar + "Start mock"; gaps with "Drill"; company cards. S2 company card (format, rules, what they test, stories mapped).
- [ ] S3 mock room: follow-ups (max 2 per question, challenges checked against the story bank), silence waited through, no running score.
- [ ] S4 debrief: verdict, rubric (Structure, Specificity, Ownership, Relevance, Story Fit) quoting his words, replay, top gaps with Drill. Model answers behind "Read answers".
- [ ] Reuse TTS/STT/practice storage and `/voice/talk`; no coding editor, whiteboard, peer matching.

## Tests and proof per PR
Unit (`npm test`, `pytest server/tests`, `rustc --test park.rs`), headless Chromium screenshots at 1084x590 and 390x844, merged with `gh pr merge --squash --admin`.
`app/expo-web` is rebuilt (`mobile/scripts/build-web.sh`) in every PR that touches `mobile/`.
