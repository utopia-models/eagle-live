#!/usr/bin/env python3
"""call_stt.py: the call's STT worker. Follows the open call, joins that call's own LiveKit room, transcribes the `me` and
`them` tracks and posts the lines to the Vizier server.

  capture agent (laptop)  --publishes me / them-->  room call-<uuid>  --subscribes-->  this worker  --POST /calls/transcript-->  Eagle Live

The worker polls GET /calls/media. While a call has a room it asks POST /calls/<id>/token {"role": "stt"} for a hidden,
subscribe-only token for that room alone (never an agent room), joins, and runs one streaming recognizer per audio track
(sherpa-onnx, NeMo FastConformer streaming transducer, CPU). Each utterance is one transcript line: its interim text updates
the same line (`id`), the final closes it. The side is the track's name (`me` -> ME, `them` -> THEM), never a guess. While
audio arrives it POSTs /calls/heartbeat {"source": "THEM:loop"} every ~2 s, so a dead chain shows NOT LISTENING and a quiet
room does not. When the call ends (or a new call opens) it leaves the room; between calls it holds nothing.

Prior art: LiveKit Agents transcription (per-room tracks to STT) | https://docs.livekit.io/agents/ | copy

env (or stt.json beside this file):
  VIZIER_URL                 the Vizier server (default http://127.0.0.1:18787)
  VIZIER_WRITE / VIZIER_WRITE_FILE   the server's write secret (X-Vizier-Write)
  VIZIER_LIVEKIT_CLIENT_URL  the LiveKit URL as THIS machine reaches it (default: the URL the server returns)
  VIZIER_STT_MODEL           sherpa-onnx streaming transducer directory (tokens.txt, encoder/decoder/joiner .onnx)
  VIZIER_STT_ME_PROFILE      a speaker profile json ({"centroid": [...]}, WeSpeaker CAM++): speakerphone mode. The `me` track is then the ONE room
                             microphone, and each of its finals is scored against this voice: close enough = ME, else THEM (the other side
                             of the call, coming out of the phone's speaker). Without it every `me` line is ME.
  VIZIER_STT_SPEAKER_MODEL   the CAM++ onnx (default /opt/voice-v3/models/speaker/wespeaker_en_voxceleb_CAM++.onnx)
  VIZIER_STT_ME_THRESHOLD    cosine score that counts as the enrolled voice (default 0.5; every score is logged, so the cutoff is tuned from the journal)
  VIZIER_STT_DUMP_DIR        keep every scored 3 s window of the `me` track there as <ms>-<n>_<score>.npy (re-enroll from the call's own mic:
                             speaker_enroll.py enroll --dump DIR --min-score S --out tyler.json)
  VIZIER_STT_THREADS (2) · VIZIER_STT_RMS (450: PCM16 RMS that opens an utterance) · VIZIER_STT_MAX_S (8: a segment never runs longer)
  VIZIER_STT_QUIET_S (0.5: how long below the track's noise floor x VIZIER_STT_FLOOR_MULT (1.5) closes a segment; the floor is the 20th
  percentile of the track's RMS over the last 10 s, so a noisy speakerphone room closes on its own pauses, not on the fixed RMS)
  VIZIER_STT_WIN_S (3: the `me` track is scored per window this long and split into ME / THEM runs where the label flips)
  VIZIER_STT_LAG_LIGHT_S (5: when the decode queue is this far behind, skip interims and decode finals only)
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

log = logging.getLogger("vizier-stt")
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
    write = e("VIZIER_WRITE") or c.get("write") or ""
    wf = e("VIZIER_WRITE_FILE") or c.get("write_file") or ""
    if not write and wf:
        write = Path(wf).expanduser().read_text().strip()
    return {"url": (e("VIZIER_URL") or c.get("url") or "http://127.0.0.1:18787").rstrip("/"), "write": write,
            "livekit_url": e("VIZIER_LIVEKIT_CLIENT_URL") or c.get("livekit_url") or "",
            "model": Path(e("VIZIER_STT_MODEL") or c.get("model") or Path.home() / ".cache/eagle-ears/nemo-streaming-fast-conformer-en-80ms"),
            "profile": e("VIZIER_STT_ME_PROFILE") or c.get("profile") or "",
            "speaker_model": e("VIZIER_STT_SPEAKER_MODEL") or "/opt/voice-v3/models/speaker/wespeaker_en_voxceleb_CAM++.onnx",
            "dump_dir": e("VIZIER_STT_DUMP_DIR"),
            "me_threshold": float(e("VIZIER_STT_ME_THRESHOLD", "0.5")),
            "win_s": float(e("VIZIER_STT_WIN_S", "3")), "lag_light_s": float(e("VIZIER_STT_LAG_LIGHT_S", "5")),
            "floor_mult": float(e("VIZIER_STT_FLOOR_MULT", "1.5")),
            "threads": int(e("VIZIER_STT_THREADS", "2")), "rms": float(e("VIZIER_STT_RMS", "450")),
            "quiet": float(e("VIZIER_STT_QUIET_S", "0.5")), "max_s": float(e("VIZIER_STT_MAX_S", "8"))}


def api(c: dict, path: str, body: dict | None = None, timeout: float = 8.0) -> tuple[int, dict]:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(c["url"] + path, data=data, method="GET" if body is None else "POST",
                                 headers={"Content-Type": "application/json", "X-Vizier-Write": c["write"]})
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


class Voice:
    """Who is speaking on the one room microphone? One CAM++ embedding per `win_s` window (>= 1 s of speech), cosine to the profile's
    centroid; a segment is split into ME / THEM runs where the window labels flip. Every score is logged. A segment too short to score
    (< 1 s) is attached to the previous segment's label if that ended under 2 s ago, else it is THEM (never a stale label)."""
    MIN_S = 1.0
    STALE_S = 2.0

    def __init__(self, c: dict):
        import numpy as np
        import sherpa_onnx
        self.np, self.thr = np, c["me_threshold"]
        self.win_s = c.get("win_s", 3.0)
        self.dump = c.get("dump_dir") or ""
        d = json.loads(Path(c["profile"]).read_text())
        self.centroid = np.array(d["centroid"], dtype=np.float32)
        self.centroid /= np.linalg.norm(self.centroid)
        self.ex = sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=c["speaker_model"], num_threads=1, provider="cpu"))
        self.last, self.last_t, self.n = True, 0.0, 0

    def score(self, x) -> float | None:
        np = self.np
        if len(x) < self.MIN_S * 16000:
            return None
        s = self.ex.create_stream()
        s.accept_waveform(16000, np.ascontiguousarray(x[-12 * 16000:], dtype=np.float32))
        s.input_finished()
        e = np.array(self.ex.compute(s), dtype=np.float32)
        n = float(np.linalg.norm(e))
        return float(e @ self.centroid) / n if n else 0.0

    def windows(self, x) -> list[tuple[int, int]]:
        """Equal windows of about win_s covering the segment (k = round(dur / win_s), at least 1)."""
        n = len(x)
        k = max(1, int(round(n / 16000 / self.win_s)))
        return [(n * i // k, n * (i + 1) // k) for i in range(k)]

    def runs(self, x, now: float | None = None) -> list[dict]:
        """[{label: bool ME, t0, t1 (s), scores}] consecutive same-label windows merged, in order."""
        np = self.np
        now = time.monotonic() if now is None else now
        out: list[dict] = []
        for a, b in self.windows(x):
            sc = self.score(x[a:b])
            if sc is None:
                if now - self.last_t <= self.STALE_S:
                    lab, why = self.last, "short, previous label"
                else:
                    lab, why = False, "short, unknown -> THEM"
                log.info("speaker score none -> %s (%.1f-%.1f s, %s)", "ME" if lab else "THEM", a / 16000, b / 16000, why)
            else:
                lab = sc >= self.thr
                log.info("speaker score %.2f -> %s (%.1f-%.1f s, cutoff %.2f)", sc, "ME" if lab else "THEM", a / 16000, b / 16000, self.thr)
                self._dump(x[a:b], sc)
            if out and out[-1]["label"] == lab:
                out[-1]["t1"] = b / 16000
                out[-1]["scores"].append(sc)
            else:
                out.append({"label": lab, "t0": a / 16000, "t1": b / 16000, "scores": [sc]})
        self.last, self.last_t = out[-1]["label"], now
        return out

    def _dump(self, x, sc: float) -> None:
        if not self.dump:
            return
        self.n += 1
        try:   # keep the window (16 kHz float32) so the profile can be re-enrolled from the real call mic: speaker_enroll.py enroll --dump
            Path(self.dump).mkdir(parents=True, exist_ok=True)
            self.np.save(Path(self.dump) / f"{int(time.time() * 1000)}-{self.n % 100}_{sc:.2f}.npy", self.np.asarray(x, dtype=self.np.float32))
        except OSError:
            pass


def split_words(res, np_len_s: float, runs: list[dict]) -> list[str]:
    """The text of each run. Words come from the decoder's token timestamps (a token starting with a space opens a word); without
    timestamps the words are shared out by the run's length."""
    toks, ts = list(getattr(res, "tokens", []) or []), list(getattr(res, "timestamps", []) or [])
    words: list[list] = []   # [start_s, text]
    if toks and len(toks) == len(ts):
        for t, w in zip(ts, toks):
            if w.startswith(" ") or not words:
                words.append([float(t), w.strip()])
            else:
                words[-1][1] += w
    else:
        ws = res.text.split()
        words = [[np_len_s * i / max(1, len(ws)), w] for i, w in enumerate(ws)]
    texts = [[] for _ in runs]
    for t, w in words:
        j = len(runs) - 1
        for k, r in enumerate(runs):
            if t < r["t1"]:
                j = k
                break
        texts[j].append(w)
    return [" ".join(x) for x in texts]


class Ears:
    """One recognizer, one utterance state per audio track. Audio in on the loop, decode on a worker thread, lines out through
    `emit(side, utterance_key, text, final)` (called on the loop)."""

    def __init__(self, c: dict, loop, emit, rec=None):
        import numpy as np
        self.np, self.c, self.loop, self.emit = np, c, loop, emit
        self.rec = rec or recognizer(c)
        self.q: queue.Queue = queue.Queue()
        self.n = 0
        self.heard: dict[str, float] = {}   # side -> monotonic time of the last audio frame
        self.busy = False
        self.progress = time.monotonic()   # the decode thread's last sign of life (the watchdog reads it)
        self.voice = None
        if c.get("profile"):
            try:
                self.voice = Voice(c)
                log.info("speakerphone mode: the `me` track is split ME / THEM by voice per %.0f s window, cutoff %.2f (%s)",
                         self.voice.win_s, self.voice.thr, Path(c["profile"]).name)
            except Exception as e:  # noqa: BLE001 - no profile / no model: every `me` line stays ME
                log.warning("no speaker profile (%s): `me` lines are all ME", e)
        threading.Thread(target=self.work, name="decode", daemon=True).start()

    def put(self, op: str, u: dict, f) -> None:
        self.q.put((op, u, f, time.monotonic()))

    def stalled(self, after: float = 45.0) -> bool:
        return (self.busy or not self.q.empty()) and time.monotonic() - self.progress > after

    async def drain(self, timeout: float) -> bool:
        """Wait until every queued segment is decoded and emitted (or the timeout)."""
        end = time.monotonic() + timeout
        while (self.busy or not self.q.empty()) and time.monotonic() < end:
            await asyncio.sleep(0.1)
        await asyncio.sleep(0)   # the loop callbacks the worker scheduled
        return not (self.busy or not self.q.empty())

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

    def work(self) -> None:
        np = self.np
        streams: dict[str, tuple] = {}
        while True:
            op, u, f, t_enq = self.q.get()
            self.busy, self.progress = True, time.monotonic()
            try:
                if op == "open":
                    streams[u["key"]] = (self.rec.create_stream(), [""])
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
                while self.rec.is_ready(stream):
                    self.rec.decode_stream(stream)
                if op == "close":
                    streams.pop(u["key"], None)
                    res = self.rec.get_result_all(stream)
                    text = res.text.strip()
                    if text:
                        self.finish(u, res, text, time.monotonic() - t_dec)
                    else:
                        log.info("line %s empty (lag %.1f s)", u["key"], time.monotonic() - u.get("end", time.monotonic()))
                else:
                    text = self.rec.get_result(stream).strip()
                    if text and text != last[0]:
                        last[0] = text
                        self.loop.call_soon_threadsafe(self.emit, u["side"], u["key"], text, False)
            except Exception:  # noqa: BLE001
                log.exception("decode")
            finally:
                self.busy, self.progress = False, time.monotonic()

    def finish(self, u: dict, res, text: str, dec_s: float) -> None:
        """A closed segment's text becomes one line, or, on the speakerphone `me` track, one line per ME/THEM run."""
        np = self.np
        audio = np.concatenate(u["buf"])
        dur = len(audio) / 16000
        side = u["side"]
        lines = [(side, text)]
        if self.voice and side == "me":
            runs = self.voice.runs(audio, u.get("end"))
            texts = split_words(res, dur, runs)
            lines = [("me" if r["label"] else "them", t) for r, t in zip(runs, texts) if t]
            if len(lines) > 1:
                # merge a run that lost its words into its neighbour: adjacent same-side lines are one line
                merged: list[tuple[str, str]] = []
                for sd, t in lines:
                    if merged and merged[-1][0] == sd:
                        merged[-1] = (sd, merged[-1][1] + " " + t)
                    else:
                        merged.append((sd, t))
                lines = merged
            if not lines:
                lines = [("them", text)]
        for i, (sd, t) in enumerate(lines):
            key = u["key"] if i == 0 else f"{u['key']}.{i}"
            self.loop.call_soon_threadsafe(self.emit, sd, key, t, True)
        lag = time.monotonic() - u.get("end", time.monotonic())
        log.info("line %s %s audio %.1f s decode %.1f s (rtf %.2f) lag %.1f s -> %s", u["key"], "+".join(sd.upper() for sd, _ in lines),
                 dur, dec_s, dec_s / dur if dur else 0.0, lag, text[:60])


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
            if final:
                self.spill(side, text)
        self.pending.clear()

    def spill(self, side: str, text: str) -> None:
        log.warning("unposted final kept in the spill file: %s %s", side.upper(), text[:60])
        d = self.c.get("dump_dir")
        try:
            with open(Path(d).parent / "unposted.jsonl" if d else Path.home() / ".local/state/vizier-call-stt/unposted.jsonl", "a") as fh:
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
                    await loop.run_in_executor(None, api, c, "/calls/heartbeat", {"source": HB_SOURCE[side]})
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
        raise SystemExit("no VIZIER_WRITE / VIZIER_WRITE_FILE: the worker needs the server's write secret")
    shared: dict = {}
    wd = Watchdog()

    def factory(loop, emit):
        # the model loads once; each call gets its own utterance state on the same recognizer
        if "ears" not in shared:
            shared["ears"] = Ears(c, loop, emit)
        e = shared["ears"]
        e.loop, e.emit, e.heard = loop, emit, {}
        return e

    log.info("vizier call STT: server %s, model %s, max segment %.0f s, quiet %.1f s", c["url"], c["model"].name, c["max_s"], c["quiet"])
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
