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
  VIZIER_STT_ME_THRESHOLD    cosine score that counts as the enrolled voice (default 0.6: his own voice at the mic scores 0.8+, a phone speaker well under)
  VIZIER_STT_DUMP_DIR        keep every scored `me` utterance there as <epoch>_<score>.npy (enroll from the call's own mic: stt/speaker_enroll.py)
  VIZIER_STT_THREADS (2) · VIZIER_STT_RMS (450: PCM16 RMS that opens an utterance) · VIZIER_STT_QUIET_S (0.8) · VIZIER_STT_MAX_S (30)
deps: pip install livekit numpy sherpa-onnx
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import re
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
            "me_threshold": float(e("VIZIER_STT_ME_THRESHOLD", "0.6")),
            "threads": int(e("VIZIER_STT_THREADS", "2")), "rms": float(e("VIZIER_STT_RMS", "450")),
            "quiet": float(e("VIZIER_STT_QUIET_S", "0.8")), "max_s": float(e("VIZIER_STT_MAX_S", "30"))}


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
    """Is this utterance the enrolled voice? One CAM++ embedding per final (>= 1 s of speech), cosine to the profile's centroid.
    A shorter utterance ("yes", "right") is no verdict: it keeps the side of the last long one."""
    MIN_S = 1.0

    def __init__(self, c: dict):
        import numpy as np
        import sherpa_onnx
        self.np, self.thr = np, c["me_threshold"]
        self.dump = c.get("dump_dir") or ""
        d = json.loads(Path(c["profile"]).read_text())
        self.centroid = np.array(d["centroid"], dtype=np.float32)
        self.centroid /= np.linalg.norm(self.centroid)
        self.ex = sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=c["speaker_model"], num_threads=1, provider="cpu"))
        self.last = True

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

    def is_me(self, x) -> bool:
        sc = self.score(x)
        if sc is not None:
            self.last = sc >= self.thr
            log.info("speaker score %.2f -> %s (%.1f s)", sc, "ME" if self.last else "THEM", len(x) / 16000)
            if self.dump:   # keep the utterance (16 kHz float32) so the profile can be re-enrolled from the real call mic: speaker_enroll.py
                try:
                    Path(self.dump).mkdir(parents=True, exist_ok=True)
                    self.np.save(Path(self.dump) / f"{int(time.time())}_{sc:.2f}.npy", self.np.asarray(x, dtype=self.np.float32))
                except OSError:
                    pass
        return self.last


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
        self.voice = None
        if c.get("profile"):
            try:
                self.voice = Voice(c)
                log.info("speakerphone mode: the `me` track is split ME / THEM by voice (%s)", Path(c["profile"]).name)
            except Exception as e:  # noqa: BLE001 - no profile / no model: every `me` line stays ME
                log.warning("no speaker profile (%s): `me` lines are all ME", e)
        threading.Thread(target=self.work, name="decode", daemon=True).start()

    def feed(self, side: str, s: dict, x) -> None:
        np, c = self.np, self.c
        now = time.monotonic()
        self.heard[side] = now
        rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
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
            self.q.put(("open", u, np.concatenate(s["pre"])))
            s.update(pre=[], pre_s=0.0)
            return
        u = s["u"]
        u["buf"].append(f)
        self.q.put(("audio", u, f))
        if rms >= c["rms"]:
            u["loud"] = now
        if now - u["loud"] > c["quiet"] or now - u["t0"] > c["max_s"]:
            self.q.put(("close", u, None))
            s["u"] = None

    def work(self) -> None:
        np = self.np
        streams: dict[str, tuple] = {}
        while True:
            op, u, f = self.q.get()
            try:
                if op == "open":
                    streams[u["key"]] = (self.rec.create_stream(), [""])
                st = streams.get(u["key"])
                if st is None:
                    continue
                stream, last = st
                if op == "close":
                    stream.input_finished()
                if f is not None and len(f):
                    stream.accept_waveform(16000, f)
                while self.rec.is_ready(stream):
                    self.rec.decode_stream(stream)
                text = self.rec.get_result(stream).strip()
                if op == "close":
                    streams.pop(u["key"], None)
                    if text:
                        side = u["side"]
                        if self.voice and side == "me" and not self.voice.is_me(np.concatenate(u["buf"])):
                            side = "them"   # one microphone hears both people: this voice is not the enrolled one
                        self.loop.call_soon_threadsafe(self.emit, side, u["key"], text, True)
                elif text and text != last[0]:
                    last[0] = text
                    self.loop.call_soon_threadsafe(self.emit, u["side"], u["key"], text, False)
            except Exception:  # noqa: BLE001
                log.exception("decode")


class Poster:
    """Posts lines to /calls/transcript one at a time, oldest utterance first. An utterance keeps one line id (its interim text
    replaces it, the final closes it), and while one is waiting to be sent a newer text for the same utterance replaces it, so a
    slow server never builds a backlog of stale interims."""

    def __init__(self, c: dict):
        self.c, self.ids, self.pending, self.ev, self.task = c, {}, {}, None, None

    def put(self, side: str, key: str, text: str, final: bool) -> None:
        if self.ev is None:
            self.ev = asyncio.Event()
            self.task = asyncio.ensure_future(self.run())
        self.pending[key] = (side, text, final)   # replaces an unsent older text of the same utterance, keeps its place
        self.ev.set()

    def close(self) -> None:
        if self.task:
            self.task.cancel()

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            await self.ev.wait()
            if not self.pending:
                self.ev.clear()
                continue
            key = next(iter(self.pending))
            side, text, final = self.pending.pop(key)
            body = {"speaker": SIDES[side], "text": text, "final": final}
            if key in self.ids:
                body["id"] = self.ids[key]
            st, j = await loop.run_in_executor(None, api, self.c, "/calls/transcript", body)
            if st == 200 and j.get("id"):
                self.ids[key] = j["id"]
                if final:
                    self.ids.pop(key, None)
            elif st not in (0, 200):
                log.warning("POST /calls/transcript: HTTP %s %s", st, str(j.get("error", ""))[:120])
                self.ids.pop(key, None)
                if st == 409:
                    self.pending.clear()   # no call is open any more: nothing more to say


async def serve_call(c: dict, call_id: str, ears_factory) -> None:
    """Join the call's room as `stt` and transcribe until the call is over (or the connection drops)."""
    from livekit import rtc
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
                ears.q.put(("close", s["u"], None))
            await stream.aclose()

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
    await room.connect(url, j["token"], rtc.RoomOptions(auto_subscribe=False))
    for p in room.remote_participants.values():
        for pub in p.track_publications.values():
            want(pub)
    log.info("joined %s as stt for %s", room_name, call_id)
    try:
        while not lost.is_set():
            await asyncio.sleep(2)
            now = time.monotonic()
            for side, t in list(ears.heard.items()):
                if now - t < 3:
                    await loop.run_in_executor(None, api, c, "/calls/heartbeat", {"source": HB_SOURCE[side]})
            st, m = await loop.run_in_executor(None, api, c, "/calls/media")
            if st == 200 and (m.get("call") or {}).get("call_id") != call_id:
                break   # the call ended, or another one opened
    finally:
        for t in readers.values():
            t.cancel()
        await asyncio.sleep(1.5)   # the last utterance's final is still being decoded and posted
        poster.close()
        await room.disconnect()
        log.info("left %s", room_name)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    c = cfg()
    if not c["write"]:
        raise SystemExit("no VIZIER_WRITE / VIZIER_WRITE_FILE: the worker needs the server's write secret")
    shared: dict = {}

    def factory(loop, emit):
        # the model loads once; each call gets its own utterance state on the same recognizer
        if "ears" not in shared:
            shared["ears"] = Ears(c, loop, emit)
        e = shared["ears"]
        e.loop, e.emit, e.heard = loop, emit, {}
        return e

    log.info("vizier call STT: server %s, model %s", c["url"], c["model"].name)
    loop = asyncio.get_running_loop()
    factory(loop, lambda *a: None)   # load the model now, not when the first call opens (it took ~10 s and lost the start of the call)
    while True:
        st, m = await loop.run_in_executor(None, api, c, "/calls/media")
        call = (m.get("call") or {}) if st == 200 else {}
        if call.get("room") and ROOM_RE.match(call["room"]):
            try:
                await serve_call(c, call["call_id"], factory)
            except Exception:  # noqa: BLE001
                log.exception("call %s", call.get("call_id"))
            await asyncio.sleep(2)
        else:
            await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(main())
