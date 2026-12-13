# Eagle Live Mobile: ship the reader, link camera takes — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A VSL recorded offline on a camera device, with the script read on the reader phone, shows up as a take of the right script with no step by the owner.

**Architecture:** The reader app (`mobile/`, built) logs take windows to the Eagle Live server through its outbox (built). On the take side (fleet repo, `eagle/recorder/`), a pure `take_link` module matches a camera file's time window to the take log, `phone_pull` uses it in place of its "what Eagle Live shows now" guess for every item type, and a photo-library desk downloader fills the phone inbox. `take_match.verdict` stays the decisive check.

**Tech Stack:** Expo / React Native (reader, built), Python 3 aiohttp (Eagle Live server), Python 3 stdlib + ffprobe (take side), Chrome desk automation (downloader).

**Spec:** `docs/superpowers/specs/2026-12-08-eagle-live-mobile-design.md`

## Global Constraints

- Package id `com.utopia.eagle-live`; release APK signed with the vaulted keystore only.
- APK builds: in a copy, `nice`, `--no-daemon`, through `mobile/scripts/build-apk.sh` (which calls `apk-build-run`).
- Take-log times are epoch **milliseconds**, UTC, from the reader phone's clock (`t_start`, `t_stop`).
- Link tolerance: **+/-120 s** around the camera window.
- Link method recorded on every take as `meta.link` in `{"log+match", "match-only"}` (`"chirp"` reserved).
- Never delete from the photo library; downloader keeps a cursor; capture time preserved as file mtime.
- No gates: a missing mic, network or log never stops a take from being created.
- Fleet-repo tasks (2-5) are committed in `utopia-models/fleet`, not here; this plan lives with the spec.

## Review Focus

1. **Retakes of one script back to back** — the camera file must link to the take-log row it overlaps most, not the first row for that script. Test in Task 2.
2. **Camera file lands before the reader phone has synced its log** (owner was offline) — `phone_pull` must wait, not stamp a guess; after a 6 h grace it links `match-only`. Test in Task 3.
3. **Camera file with no `creation_time` tag** (re-encoded or renamed) — fall back to file mtime (the downloader sets it from the library's capture time). Test in Task 2.
4. **Script edited on the server after an offline take** — the take keeps the logged `sha`; it is not re-linked to the new text. Test in Task 3.
5. **Full VSL items, not only `clip:` items** — a camera file for an `employer:...` item must go through with that item's script and type. Test in Task 3.

---

### Task 1: Release APK on the reader phone (the reader the owner asked for)

**Files:**
- Modify: none expected (`mobile/scripts/build-apk.sh` already reads the keystore from env)

**Interfaces:**
- Consumes: vault items for the upload keystore and its password; adb to the reader phone.
- Produces: `com.utopia.eagle-live` installed with the release key.

- [ ] **Step 1:** Build in a copy: `git worktree add /var/tmp/vz-rel origin/main && nice mobile/scripts/build-apk.sh` with the keystore env set from the vault in the same command. Expected: exit 0, `eagle-live-*.apk`, `apksigner verify --print-certs` shows the vaulted cert (not the throwaway one).
- [ ] **Step 2:** Lease the reader phone, thermal check (< 40 C), `adb install -r`. Expected: `Success`.
- [ ] **Step 3:** Acceptance on the phone: airplane mode on, open the app → queue renders from cache; toggle Auto/Scroll/Tap; Record then Stop one take; airplane mode off. Expected: `GET /api/eagle-live/take-log?since=<t0>` on the server returns that row. One PNG of the reader as proof.

### Task 2: `take_link` — match a camera file to a take-log row (fleet repo)

**Files:**
- Create: `eagle/recorder/take_link.py`
- Test: `eagle/recorder/tests/test_take_link.py`

**Interfaces:**
- Produces:
  - `probe(path: Path) -> dict` → `{"created_ms": int, "duration_ms": int, "created_from": "tag" | "mtime"}` (ffprobe `format.tags.creation_time` and `format.duration`; mtime when the tag is missing).
  - `link(file: dict, rows: list[dict], tol_ms: int = 120_000) -> dict | None` → the take-log row with the largest overlap between `[created_ms - duration_ms - tol_ms, created_ms + tol_ms]` and `[t_start, t_stop]`; rows with `redo: true` are skipped; `None` when nothing overlaps.

- [ ] **Step 1: Write the failing tests**

```python
def test_picks_largest_overlap_among_retakes():
    rows = [{"cid": "a", "script_id": "s1", "t_start": 0, "t_stop": 60_000},
            {"cid": "b", "script_id": "s1", "t_start": 70_000, "t_stop": 130_000}]
    f = {"created_ms": 131_000, "duration_ms": 60_000}
    assert link(f, rows)["cid"] == "b"

def test_camera_clock_drift_within_tolerance():
    rows = [{"cid": "a", "script_id": "s1", "t_start": 0, "t_stop": 60_000}]
    assert link({"created_ms": 60_000 + 110_000, "duration_ms": 60_000}, rows)["cid"] == "a"

def test_nothing_overlaps_returns_none():
    rows = [{"cid": "a", "script_id": "s1", "t_start": 0, "t_stop": 60_000}]
    assert link({"created_ms": 900_000, "duration_ms": 60_000}, rows) is None

def test_redo_rows_are_skipped():
    rows = [{"cid": "a", "script_id": "s1", "t_start": 0, "t_stop": 60_000, "redo": True}]
    assert link({"created_ms": 60_000, "duration_ms": 60_000}, rows) is None

def test_probe_falls_back_to_mtime(tmp_path):   # a file ffprobe reads but with no creation_time tag
    p = make_untagged_mp4(tmp_path)             # ffmpeg -f lavfi testsrc, -map_metadata -1, 2 s
    os.utime(p, (1_700_000_000, 1_700_000_000))
    r = probe(p)
    assert r["created_from"] == "mtime" and r["created_ms"] == 1_700_000_000_000 and 1500 < r["duration_ms"] < 2500
```

- [ ] **Step 2:** `cd eagle/recorder && python -m pytest tests/test_take_link.py -v` → FAIL (module missing).
- [ ] **Step 3:** Implement `probe` and `link` in `eagle/recorder/take_link.py` (stdlib + `subprocess` ffprobe, JSON output).
- [ ] **Step 4:** Same command → PASS.
- [ ] **Step 5:** Commit `take_link: match a camera file to the reader's take log by time (+/-120 s)`.

### Task 3: `phone_pull` links by log + words, for every item type (fleet repo)

**Files:**
- Modify: `eagle/recorder/phone_pull.py` (`target`, `script_of`, `push`, `once`)
- Test: `eagle/recorder/tests/test_phone_pull_link.py` (uses `fakes.FakeEagle Live` serving `/queue` and `/api/eagle-live/take-log`)

**Interfaces:**
- Consumes: `take_link.probe`, `take_link.link` (Task 2); Eagle Live `GET /api/eagle-live/take-log?since=<ms>` → `{"rows": [...]}`; Eagle Live `GET /queue?views=1` item `view.sections[].lines[]`; `oneshot.take_match.verdict(rows, words, others)`.
- Produces: `target(env, f: Path) -> tuple[dict | None, str]` → `(item, link_method)`; `link_method` is `"log+match"`, `"match-only"` or `"wait"`. `push(...)` writes `meta.link` and uses the item's own `type` (Full VSL types pass through; `touch` is `"intro_clip"` only for `clip:` items). `script_of(item)` builds the script from the item's queue `view` (intro clips keep the YAML path).

- [ ] **Step 1: Write the failing tests**

```python
def test_full_vsl_item_links_by_take_log(env_with_fakes):      # item id "employer:acme:01", type "Full VSL"
    took = once(env_with_fakes)["took"][0]
    assert took["item"] == "employer:acme:01" and hub_events()[0]["payload"]["meta"]["link"] == "log+match"

def test_waits_when_no_log_row_yet_then_match_only_after_grace(env_with_fakes, clock):
    assert once(env_with_fakes)["took"] == []                    # file 1 h old, no log row: wait
    clock.advance(hours=6)
    assert len(once(env_with_fakes)["took"]) == 1
    assert hub_events()[0]["payload"]["meta"]["link"] == "match-only"

def test_stamped_sha_is_the_logged_one_not_the_current(env_with_fakes):   # server sha changed after the take
    once(env_with_fakes)
    assert hub_events()[0]["payload"]["script_sha"] == "sha-at-take"
```

- [ ] **Step 2:** `python -m pytest tests/test_phone_pull_link.py -v` → FAIL.
- [ ] **Step 3:** Implement. Grace before `match-only`: `PHONE_LINK_GRACE_S`, default `21600` (6 h). `match-only` stamps the first ready item in queue order with `meta.link="match-only"`; `on_take`'s existing `take_match` verdict names the `other` script and re-links it. No second transcription path is added here.
- [ ] **Step 4:** Same command → PASS; also `python -m pytest tests/ -q` → no new failures.
- [ ] **Step 5:** Commit `phone_pull: link camera files by take log + words, any item type`.

### Task 4: Photo-library desk downloader into the phone inbox (fleet repo)

**Files:**
- Create: `eagle/recorder/photos_pull.py`, `eagle/recorder/deploy/fleet-photos-pull.service`, `.timer`
- Test: `eagle/recorder/tests/test_photos_pull.py` (cursor + mtime logic against a fake listing; the desk driver is injected)

**Interfaces:**
- Produces: `new_videos(listing: list[dict], cursor_ms: int) -> list[dict]` (videos with `captured_ms > cursor_ms`, oldest first); `save(item: dict, data: bytes, inbox: Path) -> Path` (writes `<inbox>/<name>.part`, renames, `os.utime` to `captured_ms`); state file holds `cursor_ms`.
- Consumes: a signed-in browser desk on the photo library.

- [ ] **Step 1:** Tests: `new_videos` skips photos and items at or before the cursor; `save` leaves no `.part`, mtime equals `captured_ms // 1000`; a second run with the saved cursor downloads nothing.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement; the desk driver lists the library's newest videos and downloads originals; nothing is ever deleted. **Step 4:** Run → PASS.
- [ ] **Step 5:** Live: one real video recorded on the camera phone appears in the inbox with its capture time. Measure the end-to-end delay over 3 videos; set the timer cadence from it and write the numbers in the unit file comment.
- [ ] **Step 6:** Commit `photos_pull: copy new library videos into the phone inbox (cursor, never delete)`.

### Task 5: Turn it on and prove it end to end (fleet repo)

- [ ] **Step 1:** Install and enable `fleet-phone-pull.service` (`--loop`) and `fleet-photos-pull.timer` through the recorder deploy script, with `PHONE_INBOX` set to the inbox Task 4 writes.
- [ ] **Step 2:** P0 measurement: one real Osmo file and one camera-phone file — print `probe()` output and the offset against the reader phone's take-log row. Expected: offset < 120 s for both; otherwise raise `tol_ms` to measured offset + 30 s and note it.
- [ ] **Step 3:** Acceptance: a take recorded offline (reader phone in airplane mode, Osmo filming) shows on the board as the right script with `meta.link == "log+match"`, with nobody touching anything after Stop.

### Task 6: Voice-follow check on the reader phone

- [ ] **Step 1:** On the phone, `getSupportedLocales()` with on-device recognition; expected `en-US` offline available. If not: install the offline English pack through settings automation, re-check.
- [ ] **Step 2:** Read one script in Auto with the phone offline; expected: the reading line follows, holds on pauses, never jumps backward (`follow.test.ts` covers the alignment; this step is the device check).
- [ ] **Step 3:** Only if Step 1 cannot pass: add Vosk (`react-native-vosk`, small English model) behind the same `useListen` signature in `mobile/src/voice.ts`, with a test in `follow.test.ts` for the fallback path.

## Deferred (YAGNI until a task above fails)

Chirp at take start; DJI BLE record control; in-app "Camera files" upload screen; volume-key / clicker tap.
UI polish is tracked by its own research task and is not part of this plan.
