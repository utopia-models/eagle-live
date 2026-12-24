"""audio_stt.py: the direct audio path (spec 006 FR-004/FR-005, Tyler 12-22): the laptop streams PCM over ONE websocket (`/audio`),
this module turns it into transcript lines. No LiveKit room in the call path.

  laptop (capture/audio_client.py)  --ws /audio: binary frames = 1 byte channel (0 Me = mic, 1 Them = system audio) + PCM16 LE mono 16 kHz-->
  Eagle Live server  --one Deepgram live websocket per side (nova, interim + final, ~300 ms)--> transcript lines (same store as POST /calls/transcript)
                     --if Deepgram is down, over quota or has no key: faster-whisper on CPU (chunked, finals only), and the log says so

Granola's rule (https://www.granola.ai/blog/why-granola-doesnt-use-a-bot): microphone = Me, system audio = Them, by channel, never by guessing a voice.
Deepgram live streaming: https://developers.deepgram.com/docs/live-streaming-audio (interim_results, endpointing, utterance_end_ms, KeepAlive).
Cluely-style copilots (Open-Cluely, Natively) stream the same way. Prior art, copied.

Text frames from the client: {"type": "ping"}. Text frames to the client: {"type": "ready", "session", "stt"} then
{"type": "transcript", "side", "text", "final", "id", "ms"} (ms = audio-to-text delay of the first words of an utterance when known).
Reconnect (spec 006 T012): the client reconnects with ?session=<id>; for RESUME_S the server keeps that session's open utterances, so
the line that was being drawn keeps its id and a drop shows as nothing.

env: DEEPGRAM_API_KEY (or EAGLE_LIVE_DEEPGRAM_KEY / _FILE) · EAGLE_LIVE_DEEPGRAM_URL (default wss://api.deepgram.com/v1/listen)
     EAGLE_LIVE_DEEPGRAM_MODEL (nova-3) · EAGLE_LIVE_DEEPGRAM_ENDPOINTING_MS (300) · EAGLE_LIVE_STT_WHISPER_MODEL (small.en)
     EAGLE_LIVE_AUDIO_STT (deepgram | whisper | auto; auto = deepgram, whisper when it fails)
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Awaitable, Callable

import aiohttp

import echo_cancel

log = logging.getLogger("eagle-live-audio")
RATE = 16000
SIDES = {0: "ME", 1: "THEM"}
RESUME_S = float(os.environ.get("EAGLE_LIVE_AUDIO_RESUME_S", "60"))
DG_URL = "wss://api.deepgram.com/v1/listen"


def deepgram_key(env=None) -> str:
    e = os.environ if env is None else env
    k = e.get("EAGLE_LIVE_DEEPGRAM_KEY") or e.get("DEEPGRAM_API_KEY") or ""
    f = e.get("EAGLE_LIVE_DEEPGRAM_KEY_FILE")
    if not k and f:
        try:
            k = Path(f).expanduser().read_text().strip()
        except OSError:
            k = ""
    return k.strip()


class LineBuilder:
    """Turns Deepgram Results into one line per utterance: interims redraw it, speech_final / UtteranceEnd closes it."""

    def __init__(self, side: str, emit: Callable[[str, str, bool, int | None], Awaitable[int | None]]):
        self.side, self.emit, self.buf, self.line_id, self.t0 = side, emit, "", None, None

    async def _out(self, text: str, final: bool, ms=None):
        i = await self.emit(self.side, text, final, self.line_id)
        if i is not None:
            self.line_id = i
        if final:
            self.buf, self.line_id, self.t0 = "", None, None

    async def result(self, msg: dict):
        alts = ((msg.get("channel") or {}).get("alternatives") or [{}])
        text = (alts[0].get("transcript") or "").strip()
        if text and self.t0 is None:
            self.t0 = time.time()
        if msg.get("is_final"):
            if text:
                self.buf = (self.buf + " " + text).strip()
            if msg.get("speech_final") and self.buf:
                await self._out(self.buf, True)
            elif text:
                await self._out(self.buf, False)
        elif text:
            await self._out((self.buf + " " + text).strip(), False)

    async def utterance_end(self):
        if self.buf:
            await self._out(self.buf, True)

    async def flush(self):
        await self.utterance_end()


class Deepgram:
    """One live connection for one side. send(pcm) never blocks the reader; on any failure `failed` is set and the router falls back."""
    name = "deepgram"

    def __init__(self, side: str, builder: LineBuilder, key: str, http: aiohttp.ClientSession, url: str | None = None):
        self.side, self.b, self.key, self.http = side, builder, key, http
        self.url = url or os.environ.get("EAGLE_LIVE_DEEPGRAM_URL") or DG_URL
        self.ws = None
        self.failed: str | None = None
        self.tasks: list[asyncio.Task] = []
        self.first_audio = None

    async def start(self):
        q = {"model": os.environ.get("EAGLE_LIVE_DEEPGRAM_MODEL", "nova-3"), "encoding": "linear16", "sample_rate": RATE, "channels": 1,
             "interim_results": "true", "smart_format": "true", "punctuate": "true", "language": "en-US",
             "endpointing": os.environ.get("EAGLE_LIVE_DEEPGRAM_ENDPOINTING_MS", "300"), "utterance_end_ms": "1000", "vad_events": "true"}
        try:
            self.ws = await self.http.ws_connect(self.url, params=q, headers={"Authorization": f"Token {self.key}"}, timeout=aiohttp.ClientWSTimeout(ws_close=3.0), heartbeat=None)
        except Exception as e:  # noqa: BLE001 - 401/402/429 (no key, no credit, quota) and network all fall back the same way
            self.failed = f"connect: {type(e).__name__}: {str(e)[:120]}"
            raise
        self.tasks = [asyncio.create_task(self._read()), asyncio.create_task(self._keepalive())]

    async def send(self, pcm: bytes):
        if self.failed or self.ws is None or self.ws.closed:
            raise ConnectionError(self.failed or "deepgram closed")
        self.first_audio = self.first_audio or time.time()
        await self.ws.send_bytes(pcm)

    async def _keepalive(self):
        try:
            while not self.ws.closed:
                await asyncio.sleep(5)
                await self.ws.send_str('{"type":"KeepAlive"}')
        except Exception:  # noqa: BLE001
            pass

    async def _read(self):
        try:
            async for m in self.ws:
                if m.type != aiohttp.WSMsgType.TEXT:
                    continue
                d = json.loads(m.data)
                t = d.get("type")
                if t == "Results":
                    await self.b.result(d)
                elif t == "UtteranceEnd":
                    await self.b.utterance_end()
                elif t == "Error" or d.get("err_code"):
                    self.failed = f"deepgram: {str(d)[:160]}"
        except Exception as e:  # noqa: BLE001
            self.failed = self.failed or f"read: {type(e).__name__}: {e}"
            log.warning("deepgram read failed (%s): %s", self.side, self.failed, exc_info=True)
        finally:
            self.failed = self.failed or "deepgram closed"

    async def close(self):
        """CloseStream asks Deepgram to flush and hang up; the reader ends when it does. Cancel only what is still running after 1.5 s."""
        try:
            if self.ws and not self.ws.closed and self.tasks:
                await asyncio.wait_for(self.ws.send_str('{"type":"CloseStream"}'), 1)
                await asyncio.wait([self.tasks[0]], timeout=1.5)
        except Exception:  # noqa: BLE001
            pass
        for t in self.tasks:
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        try:
            if self.ws and not self.ws.closed:
                await asyncio.wait_for(self.ws.close(), 2)
        except Exception:  # noqa: BLE001
            pass


class Whisper:
    """faster-whisper on CPU: no native streaming, so it cuts an utterance on silence (energy) and transcribes the segment: finals only,
    plus a draft of the open segment every DRAFT_S so the line is not blank for seconds. T008."""
    name = "whisper"
    RMS_OPEN, QUIET_S, MAX_S, DRAFT_S = 450.0, 0.6, 12.0, 2.0
    _model = None

    def __init__(self, side: str, builder: LineBuilder, transcribe: Callable[[bytes], str] | None = None):
        self.side, self.b = side, builder
        self.transcribe = transcribe or self._transcribe
        self.pcm = bytearray()
        self.quiet = 0.0
        self.speaking = False
        self.last_draft = 0.0
        self.failed = None

    @classmethod
    def _transcribe(cls, pcm: bytes) -> str:
        import numpy as np
        if cls._model is None:
            from faster_whisper import WhisperModel
            cls._model = WhisperModel(os.environ.get("EAGLE_LIVE_STT_WHISPER_MODEL", "small.en"), device="cpu", compute_type="int8")
        a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        segs, _ = cls._model.transcribe(a, language="en", vad_filter=False, beam_size=1)
        return " ".join(s.text.strip() for s in segs).strip()

    async def start(self):
        pass

    @staticmethod
    def rms(pcm: bytes) -> float:
        n = len(pcm) // 2
        if not n:
            return 0.0
        import array
        a = array.array("h"); a.frombytes(pcm[: n * 2])
        return (sum(x * x for x in a) / n) ** 0.5

    async def send(self, pcm: bytes):
        sec = len(pcm) / 2 / RATE
        loud = self.rms(pcm) >= self.RMS_OPEN
        if loud:
            self.speaking, self.quiet = True, 0.0
        elif self.speaking:
            self.quiet += sec
        if self.speaking:
            self.pcm += pcm
            seg_s = len(self.pcm) / 2 / RATE
            if self.quiet >= self.QUIET_S or seg_s >= self.MAX_S:
                await self._cut(True)
            elif time.time() - self.last_draft >= self.DRAFT_S and seg_s >= 1.0:
                self.last_draft = time.time()
                await self._cut(False)

    async def _cut(self, final: bool):
        pcm = bytes(self.pcm)
        if final:
            self.pcm, self.speaking, self.quiet = bytearray(), False, 0.0
        text = await asyncio.get_running_loop().run_in_executor(None, self.transcribe, pcm)
        if text:
            self.b.buf = ""
            await self.b._out(text, final)
        elif final:
            self.b.line_id = None

    async def close(self):
        if self.speaking and self.pcm:
            await self._cut(True)


class Side:
    """One side (Me or Them) of a session: Deepgram first, whisper when Deepgram fails (and the log says so)."""

    def __init__(self, name: str, emit, mode: str, key: str, http, notify):
        self.name, self.mode, self.key, self.http, self.notify = name, mode, key, http, notify
        self.builder = LineBuilder(name, emit)
        self.engine = None
        self.engine_name = ""

    async def _use(self, kind: str, reason: str = ""):
        if self.engine is not None:
            await self.engine.close()
        if kind == "deepgram":
            e = Deepgram(self.name, self.builder, self.key, self.http)
            await e.start()
        else:
            e = Whisper(self.name, self.builder)
            await e.start()
            log.warning("stt fallback: faster-whisper on CPU for %s (%s)", self.name, reason or "configured")
            await self.notify(f"stt: whisper fallback on {self.name}: {reason or 'configured'}")
        self.engine, self.engine_name = e, kind

    async def open(self):
        if self.mode != "whisper" and self.key:
            try:
                await self._use("deepgram")
                return
            except Exception as e:  # noqa: BLE001
                if self.mode == "deepgram":
                    raise
                await self._use("whisper", f"deepgram connect failed: {e}")
                return
        if self.mode == "deepgram":
            raise RuntimeError("no Deepgram key")
        await self._use("whisper", "no Deepgram key" if not self.key else "configured")

    async def send(self, pcm: bytes):
        try:
            await self.engine.send(pcm)
        except ConnectionError as e:
            if self.mode == "deepgram" or self.engine_name == "whisper":
                raise
            await self.builder.flush()
            await self._use("whisper", f"deepgram dropped: {e}")
            await self.engine.send(pcm)

    async def close(self):
        if self.engine:
            await self.engine.close()
        await self.builder.flush()


class Session:
    def __init__(self, sid: str):
        self.id, self.sides, self.left, self.timer = sid, {}, None, None


SESSIONS: dict[str, Session] = {}


async def _expire(sess: Session):
    """Nobody came back inside RESUME_S: the utterance that was open closes as a final line, the session is forgotten."""
    if sess.left is None or SESSIONS.get(sess.id) is not sess:
        return
    SESSIONS.pop(sess.id, None)
    for s in sess.sides.values():
        try:
            await s.builder.flush()
        except Exception:  # noqa: BLE001
            pass


async def serve(ws: aiohttp.web.WebSocketResponse, *, put_line, beat, notify, gate=None, resume: str | None = None, mode: str | None = None,
                http: aiohttp.ClientSession | None = None) -> None:
    """Run one audio websocket (already prepared). put_line(side, text, final, id) -> id | None; beat(source, lag); notify(text);
    gate() -> reason | None (a refused capture: no call open, policy off) is asked per frame batch, the socket closes with it."""
    mode = (mode or os.environ.get("EAGLE_LIVE_AUDIO_STT") or "auto").lower()
    key = deepgram_key()
    own = http is None
    http = http or aiohttp.ClientSession()
    sess = SESSIONS.get(resume or "") if resume else None
    if sess is None:
        sess = Session(uuid.uuid4().hex[:12])
        SESSIONS[sess.id] = sess
    sess.left = None
    if sess.timer:
        sess.timer.cancel()
        sess.timer = None

    async def emit(side, text, final, lid):
        t = time.time()
        i = await put_line(side, text, final, lid)
        try:
            await ws.send_json({"type": "transcript", "side": side, "text": text, "final": final, "id": i, "t": t})
        except Exception:  # noqa: BLE001
            pass
        return i

    try:
        for ch, name in SIDES.items():
            old = sess.sides.get(ch)
            s = Side(name, emit, mode, key, http, notify)
            if old:   # a reconnect: the utterance that was open keeps its line id and its words
                s.builder.buf, s.builder.line_id = old.builder.buf, old.builder.line_id
            sess.sides[ch] = s
            await s.open()
        await ws.send_json({"type": "ready", "session": sess.id, "stt": {SIDES[c]: s.engine_name for c, s in sess.sides.items()}})
        aec = echo_cancel.EchoCanceller()   # Them out of Me before STT, so speakers work (fleet-rlp75u.1.12)
        last_beat = 0.0
        async for m in ws:
            if m.type == aiohttp.WSMsgType.BINARY and len(m.data) > 1:
                ch = m.data[0]
                if ch not in sess.sides:
                    continue
                why = gate() if gate else None
                if why:
                    await ws.close(code=4409, message=why.encode()[:120])
                    break
                pcm = bytes(m.data[1:])
                if ch == 1:
                    aec.feed_them(pcm)
                else:
                    pcm = aec.clean_me(pcm)
                if pcm:
                    await sess.sides[ch].send(pcm)
                now = time.time()
                if now - last_beat > 2:
                    last_beat = now
                    beat("ME:mic" if ch == 0 else "THEM:loop", None)
            elif m.type == aiohttp.WSMsgType.TEXT:
                try:
                    if json.loads(m.data).get("type") == "ping":
                        await ws.send_json({"type": "pong"})
                except ValueError:
                    pass
            elif m.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSE):
                break
    finally:
        sess.left = time.time()
        sess.timer = asyncio.get_running_loop().call_later(RESUME_S, lambda: asyncio.ensure_future(_expire(sess)))
        engines = [s.engine for s in sess.sides.values() if s.engine]   # the open utterance's words stay on the builder for a resume
        for s in sess.sides.values():
            s.engine = None

        async def shut():   # detached: a cancelled handler (server shutdown) must still hang up on Deepgram
            await asyncio.gather(*(e.close() for e in engines), return_exceptions=True)
            if own:
                await http.close()
        asyncio.ensure_future(shut())
