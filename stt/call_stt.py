#!/usr/bin/env python3
"""call_stt.py: the call's STT worker. Follows the open call, joins that call's own LiveKit room, transcribes the `me` and
`them` tracks and posts the lines to the Eagle Live server.

  capture agent (laptop)  --publishes me / them-->  room call-<uuid>  --subscribes-->  this worker  --POST /calls/transcript-->  Eagle Live

The worker polls GET /calls/media. While a call has a room it asks POST /calls/<id>/token {"role": "stt"} for a hidden,
subscribe-only token for that room alone (never an agent room), joins, and runs one streaming recognizer per audio track
(sherpa-onnx, NeMo FastConformer streaming transducer, CPU). Each utterance is one transcript line: its interim text updates
the same line (`id`), the final closes it. The side is the track's name (`me` -> ME, `them` -> THEM), never a guess (Granola's way: microphone = Me, system audio = Them), with one
exception: a `me` line that repeats a recent `them` line is the speakers heard by the mic, and is dropped. Second exception, a phone on
speaker (12-11, the Kyle call: the phone lay on the desk on speaker, the `them` track was silent and every line was ME, so "Asked" quoted
Tyler): while the `them` track carries no speech, each `me` segment is judged by its sound, not by whose voice it is. A voice that
comes out of a phone's speaker is band-limited (the phone network passes about 300-3400 Hz, wideband calls up to ~7 kHz, and a phone
speaker plays almost nothing under ~250 Hz), while Tyler talking into the laptop's mic carries his voice's fundamental there. A segment
with almost no energy under 250 Hz is THEM (class Phone). Each track has its own decode worker. While
audio arrives it POSTs /calls/heartbeat {"source": "THEM:loop"} every ~2 s, so a dead chain shows NOT LISTENING and a quiet
room does not. When the call ends (or a new call opens) it leaves the room; between calls it holds nothing.

Prior art: LiveKit Agents transcription (per-room tracks to STT) | https://docs.livekit.io/agents/ | copy

env (or stt.json beside this file):
  EAGLE_LIVE_URL                 the Eagle Live server (default http://127.0.0.1:18787)
  EAGLE_LIVE_WRITE / EAGLE_LIVE_WRITE_FILE   Eagle Live's own `calls` token (fleet#18644; on eagle-host /etc/eagle-stt/write-secret),
                                             not the shared write secret, which stops working with fleet#18802
  EAGLE_LIVE_LIVEKIT_CLIENT_URL  the LiveKit URL as THIS machine reaches it (default: the URL the server returns)
  EAGLE_LIVE_STT_MODEL           sherpa-onnx streaming transducer directory (tokens.txt, encoder/decoder/joiner .onnx)
  EAGLE_LIVE_STT_THREADS (2) · EAGLE_LIVE_STT_RMS (450: PCM16 RMS that opens an utterance) · EAGLE_LIVE_STT_MAX_S (8: a segment never runs longer)
  EAGLE_LIVE_STT_QUIET_S (0.5: how long below the track's noise floor x EAGLE_LIVE_STT_FLOOR_MULT (1.5) closes a segment; the floor is the 20th
  percentile of the track's RMS over the last 10 s, so a noisy speakerphone room closes on its own pauses, not on the fixed RMS)
  EAGLE_LIVE_STT_ECHO_S (12: a `me` line whose words are >= EAGLE_LIVE_STT_ECHO_OVERLAP (0.7) found in one `them` line of the last this-many seconds is the
  far end coming back through the room mic: it is dropped, never shown as ME)
  EAGLE_LIVE_STT_SPEAKERPHONE (auto: judge `me` segments by band while the `them` track has had no speech for EAGLE_LIVE_STT_THEM_QUIET_S (60) s;
  off: the track's name only; on: always judge). EAGLE_LIVE_STT_PHONE_DB (-20: a segment whose 80-250 Hz energy is under this many dB
  below its 300-3400 Hz energy is the phone; once both kinds have been heard, at least EAGLE_LIVE_STT_PHONE_GAP_DB (6) dB apart, the cut
  is the midpoint between them, learned from the call). Every score is logged ("band -9.1 dB -> ME"), so the cut is tuned from the journal.
  EAGLE_LIVE_STT_LAG_LIGHT_S (5: when the decode queue is this far behind, skip interims and decode finals only)
  Every final logs its decode lag (now minus the segment's end). The unit is Type=notify with WatchdogSec: the main loop pings systemd.
deps: pip install livekit numpy sherpa-onnx
"""
from __future__ import annotations

import asyncio
import collections
import json
import logging
import os
import queue
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

log = logging.getLogger("eagle-live-stt")
ROOM_RE = re.compile(r"^call-[0-9a-f]{32}$")
SIDES = {"me": "ME", "them": "THEM"}
HB_SOURCE = {"me": "ME:mic", "them": "THEM:loop"}
PREROLL_S = 0.3


def cfg() -> dict:
    here = Path(__file__).with_name("stt.json")
    c = {}
    try:
        c = json.loads(here.read_text())
    except (OSError, ValueError):
        pass
    e = os.environ.get
    write = e("EAGLE_LIVE_WRITE") or c.get("write") or ""
    wf = e("EAGLE_LIVE_WRITE_FILE") or c.get("write_file") or ""
    if not write and wf:
        write = Path(wf).expanduser().read_text().strip()
    return {"url": (e("EAGLE_LIVE_URL") or c.get("url") or "http://127.0.0.1:18787").rstrip("/"), "write": write,
            "livekit_url": e("EAGLE_LIVE_LIVEKIT_CLIENT_URL") or c.get("livekit_url") or "",
            "model": Path(e("EAGLE_LIVE_STT_MODEL") or c.get("model") or Path.home() / ".cache/eagle-ears/nemo-streaming-fast-conformer-en-80ms"),
            "dump_dir": e("EAGLE_LIVE_STT_DUMP_DIR"),
            "echo_s": float(e("EAGLE_LIVE_STT_ECHO_S", "12")), "echo_overlap": float(e("EAGLE_LIVE_STT_ECHO_OVERLAP", "0.7")),
            "lag_light_s": float(e("EAGLE_LIVE_STT_LAG_LIGHT_S", "5")),
            "speakerphone": (e("EAGLE_LIVE_STT_SPEAKERPHONE") or c.get("speakerphone") or "auto").lower(),
            "them_quiet_s": float(e("EAGLE_LIVE_STT_THEM_QUIET_S", "60")),
            "rearm_after_quiet": e("EAGLE_LIVE_STT_REARM_AFTER_QUIET", "1").lower() not in ("0", "false", "no"),
            "phone_db": float(e("EAGLE_LIVE_STT_PHONE_DB", "-20")), "phone_gap_db": float(e("EAGLE_LIVE_STT_PHONE_GAP_DB", "6")),
            "floor_mult": float(e("EAGLE_LIVE_STT_FLOOR_MULT", "1.5")),
            "threads": int(e("EAGLE_LIVE_STT_THREADS", "2")), "rms": float(e("EAGLE_LIVE_STT_RMS", "450")),
            "quiet": float(e("EAGLE_LIVE_STT_QUIET_S", "0.5")), "max_s": float(e("EAGLE_LIVE_STT_MAX_S", "8"))}


def api(c: dict, path: str, body: dict | None = None, timeout: float = 8.0) -> tuple[int, dict]:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(c["url"] + path, data=data, method="GET" if body is None else "POST",
                                 headers={"Content-Type": "application/json", "X-Eagle-Live-Write": c["write"]})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except (urllib.error.URLError, OSError, ValueError) as e:
        return 0, {"error": str(e)}


def recognizer(c: dict):
    import sherpa_onnx
    m = c["model"]
    pick = lambda stem: str(next(iter(sorted(m.glob(f"{stem}*.onnx"))), m / f"{stem}.onnx"))
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(m / "tokens.txt"), encoder=pick("encoder"), decoder=pick("decoder"), joiner=pick("joiner"),
        num_threads=c["threads"], sample_rate=16000, feature_dim=80, decoding_method="greedy_search")


WORD = re.compile(r"[a-z0-9']+")


def words(text: str) -> list[str]:
    return WORD.findall(text.lower())


class Echo:
    """The far end heard again by the room mic. Keeps the words of each recent `them` utterance (its newest text, interim or final);
    a `me` text is an echo when >= `overlap` of its words (3 or more) are in ONE of them. One utterance at a time, never the union of
    the last seconds, so Tyler answering with common words is not mistaken for the interviewer."""
    MIN_WORDS = 3

    def __init__(self, window_s: float, overlap: float):
        self.window_s, self.overlap, self.them = window_s, overlap, {}   # utterance key -> (monotonic time, set of words)

    def hear_them(self, key: str, text: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        self.them[key] = (now, set(words(text)))
        for k in [k for k, (t, _) in self.them.items() if now - t > self.window_s * 2]:
            del self.them[k]

    def is_echo(self, text: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        w = words(text)
        if len(w) < self.MIN_WORDS:
            return False
        mine = set(w)
        return any(now - t <= self.window_s and len(mine & ws) / len(mine) >= self.overlap for t, ws in self.them.values())


class Phone:
    """Is a `me` segment Tyler at the laptop's mic, or the far end playing out of a phone on speaker into that mic?

    Not a voiceprint (that was tried, d009d8e..214adb3, and lost to the room): the channel's sound. The far end reaches the room through the
    phone network and a phone's speaker: a narrowband call passes 300-3400 Hz, a wideband (HD voice) call up to 7 kHz, and in both a
    phone's small speaker plays almost nothing under 250 Hz. Tyler's own voice at the laptop mic has its fundamental (~100-150 Hz) and
    first harmonic there. The band over 4 kHz is not used: an HD-voice call has it. band_db = 10 log10(energy in 80-250 Hz / energy in
    300-3400 Hz), over the segment's loud frames with the segment's own quiet frames subtracted as the room's noise (fan, 60 Hz hum). Low = phone. The cut starts at `phone_db` and is learned per call: once the scores of the
    last segments form two groups at least `gap_db` apart (two-means), the cut is the midpoint between the groups."""
    N = 512
    MIN_S = 0.6
    KEEP = 200

    def __init__(self, c: dict):
        import numpy as np
        self.np = np
        self.mode = c.get("speakerphone", "auto")
        self.quiet_s = c.get("them_quiet_s", 60.0)
        self.rearm = c.get("rearm_after_quiet", True)
        self.cut0, self.gap = c.get("phone_db", -20.0), c.get("phone_gap_db", 6.0)
        self.scores: collections.deque = collections.deque(maxlen=self.KEEP)
        self.them_t = None   # monotonic time of the newest `them` utterance in this call (None: none yet)
        f = np.fft.rfftfreq(self.N, 1 / 16000)
        self.out_band = (f >= 80) & (f < 250)
        self.in_band = (f >= 300) & (f < 3400)
        self.win = np.hanning(self.N).astype(np.float32)

    def active(self, now: float) -> bool:
        """Judge `me` by band now? Only while the call's audio is not on its own `them` track."""
        if self.mode == "off":
            return False
        if self.mode == "on":
            return True
        return self.them_t is None or (self.rearm and now - self.them_t > self.quiet_s)

    def band_db(self, x) -> float | None:
        np = self.np
        x = np.asarray(x, dtype=np.float32)
        n = len(x) // self.N
        if n < int(self.MIN_S * 16000 / self.N):
            return None
        fr = x[: n * self.N].reshape(n, self.N) * self.win
        p = np.abs(np.fft.rfft(fr, axis=1)) ** 2
        e = p.sum(axis=1)
        loud = e >= np.percentile(e, 50)
        noise = p[e <= np.percentile(e, 15)].mean(axis=0)
        sp = np.maximum(p[loud].mean(axis=0) - noise, 0.0)
        ib = float(sp[self.in_band].sum())
        if ib <= 0:
            return None
        return float(10 * np.log10(max(float(sp[self.out_band].sum()), ib * 1e-5) / ib))   # floor -50 dB

    def cut(self) -> float:
        """The phone / Tyler cut: the midpoint of the two groups of recent scores when they are clearly two, else the default."""
        np = self.np
        if len(self.scores) < 6:
            return self.cut0
        v = np.array(self.scores, dtype=np.float32)
        lo, hi = float(v.min()), float(v.max())
        a, b = v, v[:0]
        for _ in range(20):
            m = (lo + hi) / 2
            a, b = v[v < m], v[v >= m]
            if not len(a) or not len(b):
                break
            lo, hi = float(a.mean()), float(b.mean())
        if len(a) >= 2 and len(b) >= 2 and hi - lo >= self.gap:
            return (lo + hi) / 2
        if len(v) >= 12 and float(np.median(v)) < self.cut0:
            # a dozen segments and every one sounds like a phone: it is the mic that is band-limited (a Bluetooth headset), not the
            # far end, because Tyler always talks in a call. Nothing is relabelled.
            return float("-inf")
        return self.cut0

    def judge(self, x, learn: bool = True) -> tuple[str, float | None]:
        """("them" | "me", band_db). Too short to judge is "me"."""
        db = self.band_db(x)
        if db is None:
            return "me", None
        side = "them" if db < self.cut() else "me"
        if learn:
            self.scores.append(db)
        return side, db


class Track:
    """One audio track's decode worker: its own queue, thread and recognizer, so `me` and `them` never wait for each other."""

    def __init__(self, side: str, rec):
        self.side, self.rec = side, rec
        self.q: queue.Queue = queue.Queue()
        self.busy = False
        self.progress = time.monotonic()   # the thread's last sign of life (the watchdog reads it)
        self.done_t = 0.0                  # enqueue time of the newest item this thread finished: how far in the audio it has got
        self.lag = 0.0                     # the newest final's lag (s)

    def idle(self) -> bool:
        return not (self.busy or not self.q.empty())


class Ears:
    """One recognizer, one decode thread and one utterance state per audio track. Audio in on the loop, decode on the track's worker
    thread, lines out through `emit(side, utterance_key, text, final)` (called on the loop; text None = take the utterance's line back)."""

    def __init__(self, c: dict, loop, emit, rec=None):
        import numpy as np
        self.np, self.c, self.loop, self.emit = np, c, loop, emit
        self.tracks = {side: Track(side, rec or recognizer(c)) for side in SIDES}
        self.n = 0
        self.heard: dict[str, float] = {}   # side -> monotonic time of the last audio frame
        self.echo = Echo(c.get("echo_s", 12.0), c.get("echo_overlap", 0.7))
        self.phone = Phone(c)
        for t in self.tracks.values():
            threading.Thread(target=self.work, args=(t,), name=f"decode-{t.side}", daemon=True).start()

    def put(self, op: str, u: dict, f) -> None:
        self.tracks[u["side"]].q.put((op, u, f, time.monotonic()))

    @property
    def busy(self) -> bool:
        return any(not t.idle() for t in self.tracks.values())

    @property
    def lag(self) -> float:
        return max(t.lag for t in self.tracks.values())

    def stalled(self, after: float = 45.0) -> bool:
        return any(not t.idle() and time.monotonic() - t.progress > after for t in self.tracks.values())

    async def drain(self, timeout: float) -> bool:
        """Wait until every queued segment is decoded and emitted (or the timeout)."""
        end = time.monotonic() + timeout
        while self.busy and time.monotonic() < end:
            await asyncio.sleep(0.1)
        await asyncio.sleep(0)   # the loop callbacks the workers scheduled
        return not self.busy

    def floor(self, s: dict, now: float, rms: float) -> float | None:
        """The track's noise floor: the 20th percentile of its frame RMS over the last 10 s (recomputed every 20 frames)."""
        h = s.setdefault("hist", collections.deque())
        h.append((now, rms))
        while h and now - h[0][0] > 10.0:
            h.popleft()
        s["k"] = s.get("k", 0) + 1
        if s["k"] % 20 == 0 and len(h) >= 50:   # at least 0.5 s of history
            s["floor"] = float(self.np.percentile([r for _, r in h], 20))
        return s.get("floor")

    def feed(self, side: str, s: dict, x, now: float | None = None) -> None:
        np, c = self.np, self.c
        now = time.monotonic() if now is None else now
        self.heard[side] = now
        rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
        fl = self.floor(s, now, rms)
        # below this RMS the segment is "quiet": the room's own floor x 1.5, never above the fixed opening level, never under 30
        quiet_rms = c["rms"] if fl is None else min(c["rms"], max(30.0, fl * c.get("floor_mult", 1.5)))
        f = (x / 32768.0).astype(np.float32)
        if s["u"] is None:
            s["pre"].append(f)
            s["pre_s"] += len(f) / 16000
            while s["pre_s"] > PREROLL_S and len(s["pre"]) > 1:
                s["pre_s"] -= len(s["pre"].pop(0)) / 16000
            if rms < c["rms"]:
                return
            self.n += 1
            if side == "them":
                self.phone.them_t = now   # the far end has its own track in this call: labels come from the track again
            u = {"key": f"{side}-{self.n}", "side": side, "loud": now, "t0": now, "buf": [f]}
            s["u"] = u
            u["buf"] = list(s["pre"]) + [f]
            self.put("open", u, np.concatenate(s["pre"]))
            s.update(pre=[], pre_s=0.0)
            return
        u = s["u"]
        u["buf"].append(f)
        self.put("audio", u, f)
        if rms >= quiet_rms:
            u["loud"] = now
        if now - u["loud"] > c["quiet"] or now - u["t0"] > c["max_s"]:
            u["end"] = now
            self.put("close", u, None)
            s["u"] = None

    def is_echo(self, u: dict, text: str) -> bool:
        return u["side"] == "me" and self.echo.is_echo(text, u["t0"])

    def label(self, u: dict, final: bool) -> str:
        """The side a line is drawn on: the track's name, except a `me` segment on a speakerphone call that sounds like the phone (Phone).
        Interims are judged on the audio so far (once per second of it, not learned from); the final on the whole segment."""
        if u["side"] != "me" or not self.phone.active(u["t0"]):
            return u["side"]
        buf = list(u["buf"])
        n = sum(len(b) for b in buf)
        if not final and u.get("judged_n", -16000) + 16000 > n:
            return u.get("label", "me")
        side, db = self.phone.judge(self.np.concatenate(buf) if buf else buf, learn=final)
        u["judged_n"], u["label"], u["db"] = n, side, db
        return side

    def work(self, tr: Track) -> None:
        streams: dict[str, tuple] = {}
        rec = tr.rec
        while True:
            op, u, f, t_enq = tr.q.get()
            tr.busy, tr.progress = True, time.monotonic()
            try:
                if op == "open":
                    streams[u["key"]] = (rec.create_stream(), [""])
                st = streams.get(u["key"])
                if st is None:
                    continue
                stream, last = st
                behind = time.monotonic() - t_enq
                light = behind > self.c.get("lag_light_s", 5.0)   # the queue is behind: finals only, no interims
                if op == "close":
                    stream.input_finished()
                if f is not None and len(f):
                    stream.accept_waveform(16000, f)
                if light and op != "close":
                    continue
                t_dec = time.monotonic()
                while rec.is_ready(stream):
                    rec.decode_stream(stream)
                if op == "close":
                    streams.pop(u["key"], None)
                    res = rec.get_result_all(stream)
                    text = res.text.strip()
                    if text:
                        self.finish(tr, u, text, time.monotonic() - t_dec)
                    else:
                        log.info("line %s empty (lag %.1f s)", u["key"], time.monotonic() - u.get("end", time.monotonic()))
                else:
                    text = rec.get_result(stream).strip()
                    if text and text != last[0]:
                        last[0] = text
                        if u["side"] == "them":
                            self.echo.hear_them(u["key"], text, u["t0"])
                        elif self.is_echo(u, text):
                            continue   # the far end through the mic: not drawn, not even as an interim
                        self.loop.call_soon_threadsafe(self.emit, self.label(u, False), u["key"], text, False)
                        u["shown"] = True
            except Exception:  # noqa: BLE001
                log.exception("decode")
            finally:
                tr.done_t = max(tr.done_t, t_enq)
                tr.busy, tr.progress = False, time.monotonic()

    def finish(self, tr: Track, u: dict, text: str, dec_s: float) -> None:
        """A closed segment's text becomes one line on its own track's side, unless it is the far end heard again by the mic."""
        dur = sum(len(b) for b in u["buf"]) / 16000
        side = u["side"]
        if side == "them":
            self.echo.hear_them(u["key"], text, u["t0"])
        else:
            other = self.tracks["them"]
            end = time.monotonic() + 4.0   # the `them` track must have decoded what played before this line, or its text is not known yet
            while other.done_t < u.get("end", 0) and not other.idle() and time.monotonic() < end:
                time.sleep(0.05)
        if self.is_echo(u, text):
            if u.get("shown"):
                self.loop.call_soon_threadsafe(self.emit, side, u["key"], None, True)   # an interim was drawn: take it back
            log.info("line %s ME dropped: echo of THEM (%s)", u["key"], text[:60])
        else:
            shown = self.label(u, True)
            if shown != side:
                log.info("line %s speakerphone: band %.1f dB (cut %.1f) -> %s", u["key"], u.get("db") or 0.0, self.phone.cut(), SIDES[shown])
            elif u.get("db") is not None:
                log.info("line %s speakerphone: band %.1f dB (cut %.1f) -> ME", u["key"], u["db"], self.phone.cut())
            side = shown
            self.loop.call_soon_threadsafe(self.emit, side, u["key"], text, True)
        tr.lag = time.monotonic() - u.get("end", time.monotonic())
        log.info("line %s %s audio %.1f s decode %.1f s (rtf %.2f) lag %.1f s -> %s", u["key"], side.upper(), dur, dec_s,
                 dec_s / dur if dur else 0.0, tr.lag, text[:60])


class Poster:
    """Posts lines to /calls/transcript one at a time, oldest utterance first. An utterance keeps one line id (its interim text
    replaces it, the final closes it), and while one is waiting to be sent a newer text for the same utterance replaces it, so a
    slow server never builds a backlog of stale interims. A final the server refuses (409, the call just ended) is kept and retried
    a few times, then written to the spill file so the call's last words are never silently lost."""
    RETRIES = 3

    def __init__(self, c: dict):
        self.c, self.ids, self.pending, self.ev, self.task, self.tries = c, {}, {}, None, None, {}
        self.posting = False
        self.refused = 0   # consecutive 409s: the server says no call is open

    def put(self, side: str, key: str, text: str, final: bool) -> None:
        if self.ev is None:
            self.ev = asyncio.Event()
            self.task = asyncio.ensure_future(self.run())
        self.pending[key] = (side, text, final)   # replaces an unsent older text of the same utterance, keeps its place
        self.ev.set()

    async def flush(self, timeout: float) -> bool:
        end = time.monotonic() + timeout
        while (self.pending or self.posting) and time.monotonic() < end:
            await asyncio.sleep(0.1)
        return not (self.pending or self.posting)

    def close(self) -> None:
        if self.task:
            self.task.cancel()
        for key, (side, text, final) in list(self.pending.items()):
            if final and text is not None:
                self.spill(side, text)
        self.pending.clear()

    def spill(self, side: str, text: str) -> None:
        log.warning("unposted final kept in the spill file: %s %s", side.upper(), text[:60])
        d = self.c.get("dump_dir")
        try:
            with open(Path(d).parent / "unposted.jsonl" if d else Path.home() / ".local/state/eagle-live-call-stt/unposted.jsonl", "a") as fh:
                fh.write(json.dumps({"t": time.time(), "speaker": SIDES[side], "text": text}) + "\n")
        except OSError:
            pass

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            await self.ev.wait()
            if not self.pending:
                self.ev.clear()
                continue
            key = next(iter(self.pending))
            side, text, final = self.pending[key]
            if text is None:   # take back the utterance's drawn interim (it turned out to be the far end heard by the mic)
                self.pending.pop(key, None)
                if key in self.ids:
                    self.posting = True
                    try:
                        await loop.run_in_executor(None, api, self.c, "/calls/transcript",
                                                   {"speaker": SIDES[side], "id": self.ids.pop(key), "drop": True})
                    finally:
                        self.posting = False
                continue
            self.posting = True
            try:
                body = {"speaker": SIDES[side], "text": text, "final": final}
                if key in self.ids:
                    body["id"] = self.ids[key]
                st, j = await loop.run_in_executor(None, api, self.c, "/calls/transcript", body)
                newer = self.pending.get(key) not in (None, (side, text, final))   # a newer text arrived while this one was in flight
                self.refused = self.refused + 1 if st == 409 else 0
                if st == 200 and j.get("id"):
                    self.tries.pop(key, None)
                    self.ids[key] = j["id"]
                    if newer:
                        continue   # post that one next, on the same line id
                    self.pending.pop(key, None)
                    if final:
                        self.ids.pop(key, None)
                elif newer:
                    continue
                elif st not in (0, 200):
                    log.warning("POST /calls/transcript: HTTP %s %s", st, str(j.get("error", ""))[:120])
                    if st == 409 and final and self.tries.get(key, 0) < self.RETRIES:
                        self.tries[key] = self.tries.get(key, 0) + 1   # keep it: the call may only be between states
                        await asyncio.sleep(1.5)
                        continue
                    self.pending.pop(key, None)
                    self.tries.pop(key, None)
                    self.ids.pop(key, None)
                    if final:
                        self.spill(side, text)
                else:
                    self.pending.pop(key, None)   # st == 0: the server is unreachable; an interim is stale, a final is spilled
                    if final:
                        self.spill(side, text)
            finally:
                self.posting = False


def notify(msg: str) -> None:
    """sd_notify without a library: one datagram to $NOTIFY_SOCKET (Type=notify, WatchdogSec)."""
    path = os.environ.get("NOTIFY_SOCKET")
    if not path:
        return
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sk:
            sk.connect("\0" + path[1:] if path.startswith("@") else path)
            sk.sendall(msg.encode())
    except OSError:
        pass


class Watchdog:
    """Pings systemd every 10 s while the main loop made progress in the last 45 s and the decode thread is not stuck. A hang anywhere
    (room.connect, a decode, the event loop itself) stops the pings and systemd restarts the unit after WatchdogSec."""

    def __init__(self):
        self.last = time.monotonic()
        self.ears = None

    def beat(self) -> None:
        self.last = time.monotonic()

    async def run(self) -> None:
        while True:
            ok = time.monotonic() - self.last < 45 and not (self.ears is not None and self.ears.stalled())
            if ok:
                notify("WATCHDOG=1")
            else:
                log.error("watchdog: no progress, withholding the ping")
            await asyncio.sleep(10)


async def serve_call(c: dict, call_id: str, ears_factory, wd: Watchdog | None = None) -> None:
    """Join the call's room as `stt` and transcribe until the call is over (or the connection drops)."""
    from livekit import rtc
    beat = wd.beat if wd else (lambda: None)
    loop = asyncio.get_running_loop()
    st, j = await loop.run_in_executor(None, api, c, f"/calls/{call_id}/token", {"role": "stt", "identity": "call-stt"})
    if st != 200:
        log.warning("token for %s: HTTP %s %s", call_id, st, str(j.get("error", ""))[:120])
        return
    room_name = j.get("room", "")
    if not ROOM_RE.match(room_name):
        log.error("refused: token room %r is not a per-call room", room_name)
        return
    url = c["livekit_url"] or j.get("url", "")
    poster = Poster(c)
    ears = ears_factory(loop, poster.put)
    if wd:
        wd.ears = ears
    room = rtc.Room()
    readers: dict[str, asyncio.Task] = {}
    lost = asyncio.Event()

    async def read(track, pub):
        side = pub.name
        s = {"u": None, "pre": [], "pre_s": 0.0}
        stream = rtc.AudioStream(track, sample_rate=16000, num_channels=1)
        try:
            async for ev in stream:
                ears.feed(side, s, ears.np.frombuffer(ev.frame.data, dtype=ears.np.int16).astype(ears.np.float32))
        finally:
            if s["u"] is not None:   # the track ended mid-utterance: close it so its final is not lost
                s["u"]["end"] = time.monotonic()
                ears.put("close", s["u"], None)
            try:
                await asyncio.wait_for(stream.aclose(), 10)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                log.warning("stream.aclose did not finish")

    def want(pub):
        if pub.kind == rtc.TrackKind.KIND_AUDIO and pub.name in SIDES:
            pub.set_subscribed(True)

    room.on("track_published", lambda pub, p: want(pub))

    @room.on("track_subscribed")
    def _sub(track, pub, p):
        if track.kind == rtc.TrackKind.KIND_AUDIO and pub.name in SIDES:
            log.info("listening to %s/%s", p.identity, pub.name)
            readers[pub.sid] = asyncio.ensure_future(read(track, pub))

    @room.on("track_unsubscribed")
    def _unsub(track, pub, p):
        t = readers.pop(pub.sid, None)
        if t:
            t.cancel()

    room.on("disconnected", lambda *_a: lost.set())
    try:
        await asyncio.wait_for(room.connect(url, j["token"], rtc.RoomOptions(auto_subscribe=False)), 10)
    except BaseException:
        poster.close()
        try:
            await asyncio.wait_for(room.disconnect(), 10)
        except Exception:  # noqa: BLE001
            pass
        raise
    for p in room.remote_participants.values():
        for pub in p.track_publications.values():
            want(pub)
    log.info("joined %s as stt for %s", room_name, call_id)
    try:
        while not lost.is_set():
            beat()
            await asyncio.sleep(2)
            now = time.monotonic()
            for side, t in list(ears.heard.items()):
                if now - t < 3:
                    await loop.run_in_executor(None, api, c, "/calls/heartbeat", {"source": HB_SOURCE[side], "stt_lag": round(ears.lag, 2)})
            st, m = await loop.run_in_executor(None, api, c, "/calls/media")
            if st == 200 and (m.get("call") or {}).get("call_id") != call_id:
                break   # the call ended, or another one opened
            if poster.refused >= 2:
                log.info("the server refuses our lines (no call is open): leaving %s", call_id)
                break
    finally:
        rs = list(readers.values())
        for t in rs:
            t.cancel()   # each reader closes its open utterance on the way out
        if rs:
            await asyncio.wait({*rs}, timeout=12)
        done = await ears.drain(20)   # every queued segment is decoded and handed to the poster before we leave
        sent = await poster.flush(10)
        log.info("drained decode queue: %s, posted every line: %s", done, sent)
        poster.close()
        try:
            await asyncio.wait_for(room.disconnect(), 10)
        except Exception:  # noqa: BLE001
            log.warning("room.disconnect did not finish")
        log.info("left %s", room_name)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    c = cfg()
    if not c["write"]:
        raise SystemExit("no EAGLE_LIVE_WRITE / EAGLE_LIVE_WRITE_FILE: the worker needs the server's write secret")
    shared: dict = {}
    wd = Watchdog()

    def factory(loop, emit):
        # the model loads once; each call gets its own utterance state on the same recognizer
        if "ears" not in shared:
            shared["ears"] = Ears(c, loop, emit)
        e = shared["ears"]
        e.loop, e.emit, e.heard = loop, emit, {}
        e.phone.them_t = None   # a new call: speakerphone until its `them` track carries speech
        return e

    log.info("eagle-live call STT: server %s, model %s, max segment %.0f s, quiet %.1f s", c["url"], c["model"].name, c["max_s"], c["quiet"])
    loop = asyncio.get_running_loop()
    factory(loop, lambda *a: None)   # load the model now, not when the first call opens (it took ~10 s and lost the start of the call)
    wd.ears = shared["ears"]
    wd_task = asyncio.ensure_future(wd.run())
    notify("READY=1")
    while True:
        wd.beat()
        st, m = await loop.run_in_executor(None, api, c, "/calls/media")
        call = (m.get("call") or {}) if st == 200 else {}
        if call.get("room") and ROOM_RE.match(call["room"]):
            try:
                await serve_call(c, call["call_id"], factory, wd)
            except Exception:  # noqa: BLE001
                log.exception("call %s", call.get("call_id"))
            await asyncio.sleep(2)
        else:
            await asyncio.sleep(2)
    wd_task.cancel()


if __name__ == "__main__":
    asyncio.run(main())
