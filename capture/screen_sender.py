"""screen_sender.py: stream the laptop screen to the Ra receiver (server/screen_stream.py). UTO-23068.

Grabs the primary monitor ~8x a second, skips a frame locally when nothing moved (so an idle screen sends nothing), and
POSTs the changed ones as JPEG with the capture clock in X-Capture-Ts. The receiver diffs again and serves the agents.

config (environment): SCREEN_STREAM_URL (default http://127.0.0.1:8790), SCREEN_STREAM_WRITE (secret)
  python screen_sender.py --fps 8 --width 1280 --quality 70
deps: pip install pillow numpy mss   (mss is optional: Pillow ImageGrab is the Windows fallback)
"""
from __future__ import annotations

import argparse
import io
import os
import sys
import time
import urllib.request

import numpy as np
from PIL import Image


def grabber():
    try:
        import mss
        sct = mss.mss()
        mon = sct.monitors[1]

        def grab() -> Image.Image:
            s = sct.grab(mon)
            return Image.frombytes("RGB", s.size, s.rgb)
        return grab
    except ImportError:
        from PIL import ImageGrab
        return lambda: ImageGrab.grab().convert("RGB")


def encode(img: Image.Image, width: int, quality: int) -> bytes:
    if img.width > width:
        img = img.resize((width, round(img.height * width / img.width)), Image.BILINEAR)
    b = io.BytesIO()
    img.save(b, "JPEG", quality=quality)
    return b.getvalue()


def moved(a: np.ndarray | None, b: np.ndarray, pct: float) -> bool:
    return a is None or float((np.abs(a - b) > 16).mean() * 100) >= pct


def post(url: str, write: str, jpeg: bytes, ts_ms: int) -> None:
    req = urllib.request.Request(url + "/frame", data=jpeg, method="POST",
                                 headers={"Content-Type": "image/jpeg", "X-Capture-Ts": str(ts_ms), "X-Screen-Write": write})
    urllib.request.urlopen(req, timeout=5).read()


def run(url: str, write: str, fps: float, width: int, quality: int, local_pct: float = 0.1, grab=None, stop=lambda: False):
    grab = grab or grabber()
    ref, sent, tick = None, 0, 1.0 / fps
    while not stop():
        t0 = time.monotonic()
        ts = int(time.time() * 1000)
        img = grab()
        g = np.asarray(img.convert("L").resize((96, 54), Image.BILINEAR), dtype=np.int16)
        if moved(ref, g, local_pct):
            try:
                post(url, write, encode(img, width, quality), ts)
                ref, sent = g, sent + 1
            except OSError as e:
                print(f"post failed: {e}", file=sys.stderr, flush=True)
        time.sleep(max(0.0, tick - (time.monotonic() - t0)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("SCREEN_STREAM_URL", "http://127.0.0.1:8790"))
    ap.add_argument("--fps", type=float, default=8)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--quality", type=int, default=70)
    a = ap.parse_args()
    run(a.url.rstrip("/"), os.environ.get("SCREEN_STREAM_WRITE", ""), a.fps, a.width, a.quality)
