"""screen_stream.py: the receiver for the laptop screen stream (UTO-23068, Tyler card c38e359d).

The laptop's capture/screen_sender.py POSTs JPEG frames to /frame. This receiver frame-diffs them against the last KEPT
frame and drops frames under the change threshold, so an agent (Eagle, Thoth) reads only frames that changed.

  POST /frame            body = JPEG; header X-Capture-Ts = sender clock ms (optional); X-Screen-Write = secret (when set)
  GET  /latest.jpg       the latest changed frame (404 before the first)
  GET  /latest           JSON meta of the latest changed frame
  GET  /changes?since=N&wait=S   change feed: entries with seq > N; waits up to S seconds (long poll) when there are none
  GET  /events           server-sent events, one `data: <meta>` per changed frame
  GET  /healthz          counters: received, kept, dropped, last_seq

Meta: {seq, ts_ms (receiver clock), sent_ms, latency_ms (receiver minus sender clock: exact only on a synced clock),
       w, h, bytes, changed_pct (share of the 96x54 grid cells that moved), url}.
Config (env or flags): SCREEN_STREAM_HOST (127.0.0.1), SCREEN_STREAM_PORT (8790), SCREEN_STREAM_WRITE (secret; required
when the host is not loopback), SCREEN_STREAM_THRESHOLD (min changed_pct to keep, default 0.2).
Run: python3 server/screen_stream.py [--host 100.127.249.81] [--port 8790]
"""
from __future__ import annotations

import argparse
import hmac
import io
import json
import os
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import numpy as np
from PIL import Image

GRID = (96, 54)
CELL_DELTA = 16          # a grid cell counts as moved when its gray level differs by more than this (of 255)
MAX_BODY = 20 * 1024 * 1024
FEED_KEEP = 500


def _ms() -> int:
    return int(time.time() * 1000)


def _grid(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("L").resize(GRID, Image.BILINEAR), dtype=np.int16)


class Stream:
    def __init__(self, threshold: float = 0.2):
        self.threshold = threshold
        self.cond = threading.Condition()
        self.seq = 0
        self.received = 0
        self.dropped = 0
        self.latest: bytes | None = None
        self.feed: deque = deque(maxlen=FEED_KEEP)
        self._ref: np.ndarray | None = None

    def ingest(self, jpeg: bytes, sent_ms: int | None = None) -> dict:
        """Diff one frame against the last kept frame. Returns {kept, changed_pct, seq}."""
        img = Image.open(io.BytesIO(jpeg))
        img.load()
        g = _grid(img)
        with self.cond:
            self.received += 1
            pct = 100.0 if self._ref is None else float((np.abs(g - self._ref) > CELL_DELTA).mean() * 100)
            if self._ref is not None and pct < self.threshold:
                self.dropped += 1
                return {"kept": False, "changed_pct": round(pct, 3), "seq": self.seq}
            self._ref = g
            self.seq += 1
            now = _ms()
            meta = {"seq": self.seq, "ts_ms": now, "sent_ms": sent_ms, "latency_ms": (now - sent_ms) if sent_ms else None,
                    "w": img.width, "h": img.height, "bytes": len(jpeg), "changed_pct": round(pct, 3),
                    "url": "/latest.jpg"}
            self.latest = jpeg
            self.feed.append(meta)
            self.cond.notify_all()
            return {"kept": True, "changed_pct": meta["changed_pct"], "seq": self.seq}

    def changes(self, since: int, wait: float = 0.0) -> list:
        end = time.monotonic() + wait
        with self.cond:
            while True:
                out = [m for m in self.feed if m["seq"] > since]
                left = end - time.monotonic()
                if out or left <= 0:
                    return out
                self.cond.wait(left)

    def stats(self) -> dict:
        with self.cond:
            return {"received": self.received, "kept": self.seq, "dropped": self.dropped, "last_seq": self.seq,
                    "threshold_pct": self.threshold}


def make_handler(stream: Stream, write: str):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, code: int, body: bytes, ctype: str = "application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj):
            self._send(code, json.dumps(obj).encode())

        def do_POST(self):
            if urlparse(self.path).path != "/frame":
                return self._json(404, {"error": "not found"})
            if write and not hmac.compare_digest(self.headers.get("X-Screen-Write", ""), write):
                return self._json(401, {"error": "bad write secret"})
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_BODY:
                return self._json(413, {"error": "bad body size"})
            body = self.rfile.read(n)
            try:
                sent = int(self.headers.get("X-Capture-Ts") or 0) or None
                self._json(200, stream.ingest(body, sent))
            except (OSError, ValueError):
                self._json(400, {"error": "not an image"})

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == "/latest.jpg":
                if stream.latest is None:
                    return self._json(404, {"error": "no frame yet"})
                return self._send(200, stream.latest, "image/jpeg")
            if u.path == "/latest":
                with stream.cond:
                    return self._json(200, stream.feed[-1] if stream.feed else {"seq": 0})
            if u.path == "/healthz":
                return self._json(200, stream.stats())
            if u.path == "/changes":
                since = int(q.get("since", ["0"])[0])
                wait = min(float(q.get("wait", ["0"])[0]), 30.0)
                return self._json(200, {"changes": stream.changes(since, wait), **stream.stats()})
            if u.path == "/events":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                since = int(q.get("since", [str(stream.seq)])[0])
                try:
                    while True:
                        got = stream.changes(since, 15.0)
                        if not got:
                            self.wfile.write(b": keepalive\n\n")
                        for m in got:
                            since = m["seq"]
                            self.wfile.write(b"data: " + json.dumps(m).encode() + b"\n\n")
                        self.wfile.flush()
                except OSError:
                    return
            self._json(404, {"error": "not found"})

    return H


def serve(host: str, port: int, write: str = "", threshold: float = 0.2):
    if host not in ("127.0.0.1", "localhost", "::1") and not write:
        raise SystemExit("refused: a non-loopback host needs SCREEN_STREAM_WRITE (the sender's secret)")
    stream = Stream(threshold)
    srv = ThreadingHTTPServer((host, port), make_handler(stream, write))
    srv.daemon_threads = True
    return srv, stream


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--host", default=os.environ.get("SCREEN_STREAM_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("SCREEN_STREAM_PORT", "8790")))
    ap.add_argument("--threshold", type=float, default=float(os.environ.get("SCREEN_STREAM_THRESHOLD", "0.2")))
    a = ap.parse_args()
    srv, _ = serve(a.host, a.port, os.environ.get("SCREEN_STREAM_WRITE", ""), a.threshold)
    print(f"screen stream receiver on http://{a.host}:{a.port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
