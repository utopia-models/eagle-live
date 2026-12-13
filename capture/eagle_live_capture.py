"""eagle_live_capture.py: the capture agent. Publishes a call's audio into that call's own LiveKit room.

  them = what this computer PLAYS (the other side of a Meet/Zoom/Upwork call in a browser or an app): WASAPI loopback of the
         default output device on Windows, the monitor source on Linux (PulseAudio/PipeWire). No screen-share picker, no click.
  me   = the microphone (--mic), a separate track so the two voices never mix.

The room and the token come from the Eagle Live server, per call: `POST /calls` opens a call `c_<uuid>` with its own room
`call-<uuid>` and a capture token for that room only (publish `me`/`them`, subscribe nothing). `--join c_<uuid>` joins a
call that is already open. The agent refuses any token whose room is not `call-<uuid>`: it never publishes into a shared
or an agent room. When the call ends the server deletes the room and the agent exits.

config (environment, else capture.json beside this script, keys in brackets):
  EAGLE_LIVE_URL                  [url]         the Eagle Live server (default http://127.0.0.1:8786, a standalone install)
  EAGLE_LIVE_WRITE                [write]       the server's write secret (X-Eagle-Live-Write)
  EAGLE_LIVE_WRITE_FILE           [write_file]  a file holding it instead
  EAGLE_LIVE_LIVEKIT_CLIENT_URL   [livekit_url] the LiveKit URL as THIS machine reaches it, when it differs from the server's
                                            (a tunnel, NAT); default: the URL the server returns with the token
With EAGLE_LIVE_MEDIA=local on the server there is no room: the agent says so and exits 2.

  python eagle_live_capture.py --title "Call with Ann"      open a call and publish `them` until the call ends
  python eagle_live_capture.py --join c_<uuid> --mic        join the open call, publish `them` and `me`
  python eagle_live_capture.py --wav them.wav --end         publish a WAV (16 kHz mono PCM16) as `them` in real time, then end
deps: pip install -r capture/requirements.txt (livekit, numpy; soundcard for live devices).
Log: stdout (Windows: also EAGLE_LIVE_CAPTURE_LOG, default %PUBLIC%\\eagle-live-capture.log).
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

RATE, BLOCK = 16000, 1600            # 100 ms blocks from the recorder, 10 ms frames into LiveKit
FRAME = RATE // 100
WIN = sys.platform == "win32"
ROOM_RE = re.compile(r"^call-[0-9a-f]{32}$")
CALL_RE = re.compile(r"^c_[0-9a-f]{32}$")
DEFAULT_URL = "http://127.0.0.1:8786"
LOG = os.environ.get("EAGLE_LIVE_CAPTURE_LOG") or (os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "eagle-live-capture.log") if WIN else "")


class Refused(SystemExit):
    pass


def log(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {msg}"
    print(line, flush=True)
    if LOG:
        try:
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass


# ---------------------------------------------------------------- config + the server's call API


def config(env: dict | None = None, here: Path | None = None) -> dict:
    env = os.environ if env is None else env
    f = (here or Path(__file__).resolve().parent) / "capture.json"
    c = json.loads(f.read_text()) if f.exists() else {}
    if env.get("LIVEKIT_TOKEN") or c.get("token"):
        raise Refused("a fixed LiveKit token is not used: the room and its token come from the Eagle Live server per call "
                      "(POST /calls). Remove LIVEKIT_TOKEN / capture.json \"token\" and set EAGLE_LIVE_URL + EAGLE_LIVE_WRITE.")
    write = env.get("EAGLE_LIVE_WRITE") or c.get("write") or ""
    wf = env.get("EAGLE_LIVE_WRITE_FILE") or c.get("write_file") or ""
    if not write and wf:
        write = Path(wf).expanduser().read_text().strip()
    return {"url": (env.get("EAGLE_LIVE_URL") or c.get("url") or DEFAULT_URL).rstrip("/"), "write": write,
            "livekit_url": env.get("EAGLE_LIVE_LIVEKIT_CLIENT_URL") or c.get("livekit_url") or ""}


def api(cfg: dict, path: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(cfg["url"] + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Eagle-Live-Write": cfg["write"]})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {"error": f"HTTP {e.code}"}


def room_of(token: str) -> str:
    try:
        p = token.split(".")[1]
        return str((json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4))).get("video") or {}).get("room") or "")
    except (IndexError, ValueError, AttributeError):
        return ""


def check(grant: dict) -> dict:
    """The token the server handed out, if its room is a per-call room; else Refused (never an agent or shared room)."""
    room = room_of(grant.get("token", ""))
    if not ROOM_RE.match(room) or room != grant.get("room"):
        raise Refused(f"refused: the token is for room {room or '?'!r}, not a per-call room call-<uuid>")
    return grant


def open_call(cfg: dict, title: str = "") -> dict:
    """POST /calls: a new call with its own room -> {call_id, room, url, token}."""
    st, j = api(cfg, "/calls", {"title": title, "roles": ["capture"]})
    if st != 200:
        raise Refused(f"POST /calls: HTTP {st}: {j.get('error', j)}")
    if j.get("media") != "livekit" or not j.get("room"):
        raise Refused(f"the server's media plane is {j.get('media')!r}: there is no room to publish into "
                      "(set EAGLE_LIVE_MEDIA=livekit on the server, or post lines to /calls/transcript)")
    t = j["tokens"]["capture"]
    return check({"call_id": j["call_id"], "room": j["room"], "url": cfg["livekit_url"] or j["url"], "token": t["token"]})


def join_call(cfg: dict, call_id: str) -> dict:
    """POST /calls/<id>/token role capture: a fresh token for an open call's room (also how a dropped agent reconnects)."""
    if not CALL_RE.match(call_id):
        raise Refused(f"not a call id: {call_id!r} (want c_<uuid>)")
    st, j = api(cfg, f"/calls/{call_id}/token", {"role": "capture"})
    if st == 404:
        raise Refused(f"call {call_id} is not open (ended): stopping")
    if st != 200:
        raise Refused(f"POST /calls/{call_id}/token: HTTP {st}: {j.get('error', j)}")
    return check({"call_id": call_id, "room": j["room"], "url": cfg["livekit_url"] or j["url"], "token": j["token"]})


def end_call(cfg: dict, call_id: str) -> None:
    st, j = api(cfg, f"/calls/{call_id}/end", {})
    log(f"end {call_id}: HTTP {st} room_deleted={j.get('room_deleted')}")


# ---------------------------------------------------------------- audio sources (threads feeding 100 ms PCM16 blocks)


def loopback_blocks(q, loop, stop: threading.Event, mic: bool = False) -> None:
    """The default output device's loopback (them) or the default mic (me), re-picked when the default device changes."""
    import numpy as np
    import soundcard as sc
    if WIN:
        import ctypes
        ctypes.windll.ole32.CoInitializeEx(None, 0)   # WASAPI from a worker thread
    tag = "me" if mic else "them"
    while not stop.is_set():
        try:
            if mic:
                dev = sc.default_microphone()
                name = dev.name
            else:
                spk = sc.default_speaker()
                dev, name = sc.get_microphone(id=str(spk.id), include_loopback=True), spk.name
            log(f"{tag}: {'mic' if mic else 'loopback of'} {name}")
            with dev.recorder(samplerate=RATE, channels=1, blocksize=BLOCK) as r:
                checked = time.time()
                while not stop.is_set():
                    d = r.record(numframes=BLOCK)
                    pcm = (np.clip(d[:, 0], -1.0, 1.0) * 32767).astype("<i2").tobytes()
                    loop.call_soon_threadsafe(q.put_nowait, pcm)
                    if time.time() - checked > 30:
                        checked = time.time()
                        now = (sc.default_microphone() if mic else sc.default_speaker()).name
                        if now != name:
                            log(f"{tag}: default device changed from {name}; re-picking")
                            break
        except Exception as e:  # noqa: BLE001 - device unplugged, dock change: retry
            log(f"{tag}: {type(e).__name__}: {e}")
            time.sleep(3)


def wav_blocks(path: str, q, loop, stop: threading.Event) -> None:
    with wave.open(path, "rb") as w:
        if not (w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2):
            raise SystemExit("--wav: 16 kHz mono PCM16 only")
        t0, n = time.monotonic(), 0
        while not stop.is_set():
            pcm = w.readframes(BLOCK)
            if not pcm:
                break
            n += len(pcm) // 2
            loop.call_soon_threadsafe(q.put_nowait, pcm)
            time.sleep(max(0.0, t0 + n / RATE - time.monotonic()))   # real time, like a device
    loop.call_soon_threadsafe(q.put_nowait, b"")                     # end of file


# ---------------------------------------------------------------- publish


async def publish(g: dict, sources: dict) -> str:
    """Publish each source (track name -> thread target) into the call's room until a WAV ends or the room goes.
    Returns "eof" or "disconnected"."""
    from livekit import rtc
    room = rtc.Room()
    gone = asyncio.Event()
    room.on("disconnected", lambda *_: gone.set())
    await room.connect(g["url"], g["token"], rtc.RoomOptions(auto_subscribe=False))
    if room.name != g["room"] or not ROOM_RE.match(room.name):
        await room.disconnect()
        raise Refused(f"refused: connected to {room.name!r}, expected {g['room']!r}")
    loop = asyncio.get_running_loop()
    stop = threading.Event()
    pumps = []
    for name, target in sources.items():
        src = rtc.AudioSource(RATE, 1)
        kind = rtc.TrackSource.SOURCE_MICROPHONE if name == "me" else rtc.TrackSource.SOURCE_SCREENSHARE_AUDIO
        await room.local_participant.publish_track(rtc.LocalAudioTrack.create_audio_track(name, src), rtc.TrackPublishOptions(source=kind))
        q: asyncio.Queue[bytes] = asyncio.Queue(maxsize=200)
        threading.Thread(target=target, args=(q, loop, stop), daemon=True).start()
        pumps.append(asyncio.create_task(_pump(q, src, rtc)))
    log(f"published {', '.join(sources)} into {room.name} as {room.local_participant.identity} via {g['url']}")
    waiter = asyncio.create_task(gone.wait())
    try:
        done, _ = await asyncio.wait([waiter, *pumps], return_when=asyncio.FIRST_COMPLETED)
        why = "disconnected" if waiter in done else "eof"
        if why == "eof":
            await asyncio.sleep(1.5)        # let the last frames leave before hanging up
    finally:
        stop.set()
        for t in [waiter, *pumps]:
            t.cancel()
        await room.disconnect()
    return why


async def _pump(q, src, rtc) -> None:
    while True:
        pcm = await q.get()
        if not pcm:
            return
        for i in range(0, len(pcm) // 2 - FRAME + 1, FRAME):
            await src.capture_frame(rtc.AudioFrame(pcm[i * 2:(i + FRAME) * 2], RATE, 1, FRAME))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--title", default="", help="the new call's title (POST /calls)")
    ap.add_argument("--join", metavar="CALL_ID", help="join this open call (c_<uuid>) instead of opening one")
    ap.add_argument("--mic", action="store_true", help="also publish the microphone as track `me`")
    ap.add_argument("--wav", help="publish this WAV as `them` instead of the loopback, then exit (headless test)")
    ap.add_argument("--end", action="store_true", help="end the call (and delete its room) when done")
    a = ap.parse_args(argv)
    try:
        cfg = config()
        if not cfg["write"]:
            raise Refused("no write secret: set EAGLE_LIVE_WRITE or EAGLE_LIVE_WRITE_FILE (capture.json \"write\")")
        g = join_call(cfg, a.join) if a.join else open_call(cfg, a.title)
    except Refused as e:
        log(str(e))
        return 2
    log(f"call {g['call_id']} room {g['room']}")
    sources = {"them": (lambda q, l, s: wav_blocks(a.wav, q, l, s)) if a.wav else (lambda q, l, s: loopback_blocks(q, l, s))}
    if a.mic:
        sources["me"] = lambda q, l, s: loopback_blocks(q, l, s, mic=True)
    try:
        while True:
            try:
                why = asyncio.run(publish(g, sources))
            except Refused as e:
                log(str(e))
                return 2
            except Exception as e:  # noqa: BLE001 - LiveKit restarted, network blip: a fresh token, same room
                why = f"{type(e).__name__}: {e}"
            log(f"{g['room']}: {why}")
            if a.wav:
                return 0
            time.sleep(3)
            try:
                g = join_call(cfg, g["call_id"])
            except Refused as e:     # the call ended: its room is gone, so is the agent
                log(str(e))
                return 0
    finally:
        if a.end:
            end_call(cfg, g["call_id"])


if __name__ == "__main__":
    sys.exit(main())
