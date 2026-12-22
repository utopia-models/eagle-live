"""audio_client.py: the laptop's direct audio client (spec 006 FR-005, T012). Granola's way: the microphone is Me, what the computer
plays is Them; both stream as PCM over ONE websocket to the Eagle Live server (`GET /audio`), which transcribes them (audio_stt.py).
No LiveKit room, no meeting bot. Prior art: https://www.granola.ai/blog/why-granola-doesnt-use-a-bot

  frame = 1 byte channel (0 Me / 1 Them) + PCM16 LE mono 16 kHz, 100 ms per frame

It reconnects on its own after any drop (tunnel, sleep, server restart): Full Jitter backoff, 100 ms doubling to a 5 s cap
(the same schedule the app's /feed uses), resumes the server session (?session=<id>) so the open line keeps its id, and sends the
last BUFFER_S seconds of audio it held while down, so a short drop loses no words.

  python audio_client.py --title "Call with Ann"        open a call, stream mic + system audio until Ctrl-C
  python audio_client.py --join                         the call is already open
  python audio_client.py --follow                       resident: stream while the server has a call open, idle quietly otherwise
  python audio_client.py --wav them.wav [--mic-wav me.wav]   stream WAV files in real time (16 kHz mono PCM16), then exit
config: EAGLE_LIVE_URL, EAGLE_LIVE_WRITE / EAGLE_LIVE_WRITE_FILE (or capture.json beside this file), as eagle_live_capture.py.
deps: pip install aiohttp numpy soundcard
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import json
import random
import sys
import threading
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eagle_live_capture as cap   # config(), loopback_blocks(), wav_blocks(), log(): one copy of the device code

BUFFER_S = 10.0
RATE = cap.RATE


def backoff(n: int, rnd=random.random) -> float:
    """Full Jitter: a random point under min(5 s, 100 ms * 2^n)."""
    return rnd() * min(5.0, 0.1 * 2 ** min(n, 10))


class Link:
    """One websocket to /audio that never gives up. send(ch, pcm) queues; frames held while down are replayed after the next ready."""

    def __init__(self, cfg: dict, sleep=asyncio.sleep, rnd=random.random):
        self.cfg, self.sleep, self.rnd = cfg, sleep, rnd
        self.session = ""
        self.up = asyncio.Event()
        self.pending: collections.deque = collections.deque(maxlen=int(BUFFER_S * 10 * 2))   # 10 frames/s x 2 channels
        self.tries = 0
        self.connects = 0
        self.on_transcript = lambda d: None
        self._ws = None
        self._stop = False

    def send(self, ch: int, pcm: bytes) -> None:
        self.pending.append(bytes([ch]) + pcm)

    async def _pump(self, ws):
        while not ws.closed:
            while self.pending:
                await ws.send_bytes(self.pending[0])
                self.pending.popleft()
            await self.sleep(0.02)

    async def run(self):
        import aiohttp
        url = self.cfg["url"].replace("http", "ws", 1) + "/audio"
        async with aiohttp.ClientSession() as http:
            while not self._stop:
                try:
                    q = f"?session={self.session}" if self.session else ""
                    async with http.ws_connect(url + q, headers={"X-Eagle-Live-Write": self.cfg["write"]}, heartbeat=15) as ws:
                        self._ws = ws
                        pump = None
                        async for m in ws:
                            if m.type != aiohttp.WSMsgType.TEXT:
                                continue
                            d = json.loads(m.data)
                            if d.get("type") == "ready":
                                self.session, self.tries = d["session"], 0
                                self.connects += 1
                                cap.log(f"audio: linked to {url} ({d.get('stt')}), session {self.session}")
                                self.up.set()
                                pump = asyncio.ensure_future(self._pump(ws))
                            elif d.get("type") == "transcript":
                                self.on_transcript(d)
                        if pump:
                            pump.cancel()
                        cap.log(f"audio: closed ({ws.close_code})")
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001 - refused, tunnel down, server restarting: all the same
                    cap.log(f"audio: {type(e).__name__}: {str(e)[:100]}")
                self.up.clear()
                if self._stop:
                    break
                await self.sleep(backoff(self.tries, self.rnd))
                self.tries += 1

    def stop(self):
        self._stop = True


def start_call(cfg: dict, title: str) -> None:
    req = urllib.request.Request(cfg["url"] + "/calls/start", data=json.dumps({"title": title}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Eagle-Live-Write": cfg["write"]})
    urllib.request.urlopen(req, timeout=10).read()


def call_open(cfg: dict) -> bool | None:
    """True/False from GET /calls/state `active`; None when the server cannot be asked (down, tunnel blip)."""
    req = urllib.request.Request(cfg["url"] + "/calls/state", headers={"X-Eagle-Live-Write": cfg["write"]})
    try:
        return bool(json.loads(urllib.request.urlopen(req, timeout=10).read()).get("active"))
    except Exception:  # noqa: BLE001
        return None


async def follow(cfg: dict, sources: dict, poll: float = 3.0, is_open=call_open, mk_link=Link) -> None:
    """Resident mode: stream mic + system audio while a call is open on the server, stop when it closes, idle quietly otherwise.
    One log line per state change; a server that cannot be reached keeps the current state (a blip must not cut a call)."""
    loop = asyncio.get_running_loop()
    state, run = False, None
    while True:
        o = await loop.run_in_executor(None, is_open, cfg)
        if o is not None and o != state:
            state = o
            cap.log("audio: call open, streaming" if o else "audio: call closed, idle")
            if o:
                link = mk_link(cfg)
                link.on_transcript = lambda d: None
                run = asyncio.ensure_future(stream(link, sources))
            elif run:
                run.cancel(); run = None
        await asyncio.sleep(poll)


async def stream(link: Link, sources: dict) -> None:
    """sources: {channel: fn(q, loop, stop)} like eagle_live_capture's; each block goes to link.send."""
    loop = asyncio.get_running_loop()
    stop = threading.Event()
    done = []

    async def one(ch, fn):
        q: asyncio.Queue = asyncio.Queue()
        threading.Thread(target=fn, args=(q, loop, stop), daemon=True).start()
        while True:
            pcm = await q.get()
            if not pcm:
                break
            link.send(ch, pcm)
        done.append(ch)

    task = asyncio.ensure_future(link.run())
    try:
        await asyncio.gather(*(one(ch, fn) for ch, fn in sources.items()))
        for _ in range(100):   # a file source ended: let the last frames and finals go out
            if not link.pending:
                break
            await asyncio.sleep(0.1)
        await asyncio.sleep(1.5)
    finally:
        stop.set(); link.stop(); task.cancel()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--title", help="open a call with this title first")
    ap.add_argument("--follow", action="store_true", help="resident: stream while a call is open on the server")
    ap.add_argument("--join", action="store_true", help="the call is already open")
    ap.add_argument("--wav", help="stream this WAV as Them, then exit")
    ap.add_argument("--mic-wav", help="stream this WAV as Me")
    ap.add_argument("--no-mic", action="store_true")
    a = ap.parse_args(argv)
    cfg = cap.config()
    if a.title:
        start_call(cfg, a.title)
    sources = {1: (lambda q, l, s: cap.wav_blocks(a.wav, q, l, s)) if a.wav else (lambda q, l, s: cap.loopback_blocks(q, l, s))}
    if a.mic_wav:
        sources[0] = lambda q, l, s: cap.wav_blocks(a.mic_wav, q, l, s)
    elif not a.wav and not a.no_mic:
        sources[0] = lambda q, l, s: cap.loopback_blocks(q, l, s, mic=True)
    if a.follow:
        srcs = {1: lambda q, l, s: cap.loopback_blocks(q, l, s), 0: lambda q, l, s: cap.loopback_blocks(q, l, s, mic=True)}
        try:
            asyncio.run(follow(cfg, srcs))
        except KeyboardInterrupt:
            pass
        return 0
    link = Link(cfg)
    link.on_transcript = lambda d: cap.log(f"{d['side']}{'' if d['final'] else '~'} {d['text']}")
    try:
        asyncio.run(stream(link, sources))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
