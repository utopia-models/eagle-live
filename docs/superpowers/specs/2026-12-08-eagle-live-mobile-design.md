# Eagle Live mobile: phone reader + camera-take link (design)

Status: decided 2026-12-08. Settled from the owner's answers to the research cards (they override the card defaults), not from a meeting.
Research behind it: the 2026-12-07 research set (app, cards, camera, camera-phone notes), kept privately by the fleet.

## Intent

The owner records VSLs away from the desk: one phone is the script reader, a second device (a camera phone or a
DJI Osmo Action 5 Pro on a tripod) films. Recording must work anywhere, offline, and every camera file must end up
in the existing take pipeline as a take of the right script, with no step by the owner.

## Goals

1. A reader app on the reader phone that opens the script queue from its own cache with no network.
2. One toggle that switches how the script moves: Auto (voice-follow), Scroll, Tap.
3. Each take's start and stop are logged on the reader phone and reach the Eagle Live server when a link exists.
4. Each camera file is matched to its script by time (take log) and confirmed by words (transcript), then fed to
   the take hub like an OBS take.
5. Camera files reach the fleet without the owner doing anything.

## Non-goals

- Controlling the camera from the reader phone (no public DJI API; not needed).
- A slate, QR code or spoken script number.
- Living inside the Eagle Eye app.

## Anti-goals (a failure even if it works)

- Any gate on recording: no required mic, no required network, no approval step, no spinner before the text shows.
- A pull that moves the script on screen while the owner is reading.
- Deleting anything from the owner's photo library.

## Decisions (the owner's, quoted in the private notes)

| topic | decision |
|---|---|
| where the app lives | a SEPARATE app (`com.utopia.eagle-live`), not inside Eagle Eye |
| Auto mode | Auto means voice-follow (on-device speech); a fixed-speed scroll is not what "auto" means |
| movement controls | one toggle: Auto / Scroll / Tap |
| take to script | time + words |
| where | anywhere (offline first, sync later) |
| mic | whatever is attached to the camera; never gated |
| camera files | the fleet gets full access to the photo library, through a browser desk if needed |

## Approaches considered (take to script)

1. **Time + words (chosen).** The reader logs `{script_id, sha, t_start, t_stop}`; a camera file's
   `[created - duration, created]` window is overlapped with the log (tolerance +/-120 s for camera clock drift);
   `take_match.verdict` then checks the transcript and re-links to the named `other` script on a mismatch.
2. Audible chirp at take start. Exact, but an attached mic may not hear the phone speaker. Deferred, never required.
3. Spoken or shown script id. Rejected: a step the owner can forget, and the transcript already identifies the script.

## Approaches considered (camera files in)

1. **Photo-library desk download (chosen by the owner).** Both cameras end up in the owner's photo library (camera
   phone backup; Osmo via the Mimo app onto a phone). A browser desk signed into the library downloads each new video,
   newer than a cursor, never deleting, preserving capture time as the file mtime, into the phone inbox.
2. adb pull from the camera phone on Wi-Fi. Works for the camera phone only and needs adb up; kept as the fallback.
3. A "Camera files" screen in the reader app uploading from its gallery. Only if 1 and 2 both fail.

## Constraints

- APK builds run on the build host in a copy (worktree or `/var/tmp`), `nice`, `--no-daemon`, through `apk-build-run`.
- The release APK is signed with the vaulted keystore, never a throwaway key (a throwaway key pins the phone to it).
- Phone installs follow the phone rules: lease the phone, thermal check first (pause above 40 C), one PNG as proof.
- The photo library has no whole-library API for new apps (2025 scope change), hence the desk.
- `on_take` ignores takes under 10 s and takes without an `item_id`.

## Already built (main, 2026-12-08)

- Server: `POST /api/eagle-live/sync` (idempotent outbox: `mark`, `take_log`), `GET /api/eagle-live/take-log?since=<ms>`,
  `GET /api/eagle-live/queue` (eagle-live#26).
- App: `mobile/` Expo app, SQLite queue cache, Auto/Scroll/Tap reader, voice-follow (`voice.ts`, `follow.ts`),
  take log, outbox sync (eagle-live#27, #29, #30).
- Desktop restyle on shared tokens + React/shadcn page (eagle-live#31-#33).

## Left to the builder

Chunk sizes, retry backoff, the exact desk navigation, and the downloader's cadence (measure it, write the
measurement next to the number).
