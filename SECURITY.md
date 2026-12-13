# Security policy

## Reporting a vulnerability

Please do **not** open a public issue. Use GitHub's private vulnerability reporting (the **Security** tab →
**Report a vulnerability**) on this repository. We reply within 3 business days and keep you updated until a fix ships.

## Supported versions

Only the latest release receives fixes.

## What Eagle Live handles, and how

- **Transcripts** of your calls, as posted to the server. It keeps the open call's lines in memory and drops them when
  the call ends or the server stops; the event log (`$EAGLE_LIVE_LOG`) records timings and counts, not text. A script you
  post is written to `$EAGLE_LIVE_DATA/posted-script.md`; take recordings go to `$EAGLE_LIVE_TAKES`.
- **Audio and model keys.** Call audio never reaches the server: the capture agent publishes it to the call's own
  LiveKit room and the STT worker posts text. Practice answers are uploaded as audio and kept in
  `$EAGLE_LIVE_DATA/practice/<run>/`. Model calls (mock interviewer, debrief, Prep packs) use the provider and key set in
  `EAGLE_LIVE_LLM*`; with `EAGLE_LIVE_LLM=off` the server holds no model key.
- **Network exposure**: the server binds `127.0.0.1` by default. Set `EAGLE_LIVE_TOKEN` and every POST then needs
  `Authorization: Bearer <token>`; GETs (the transcript, the feed) stay open, so beyond localhost also put it behind
  something that authenticates (a VPN, a tailnet, an authenticating reverse proxy). CORS only admits the desktop
  app's origins plus any you add in `EAGLE_LIVE_ALLOWED_ORIGINS`.
- **Signed releases**: `eagle-live.exe` is Authenticode-signed; verify it against [`signing/`](signing/) before running a
  binary from anywhere other than this repository's Releases page.

## Secrets in this repository

None. CI runs `scripts/scrub-check.sh` (gitleaks over the tree and full history, plus a private-path grep) on every
push.
