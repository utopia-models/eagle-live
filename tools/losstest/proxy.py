"""Fault-injecting TCP proxy (asyncio, stdlib only).

Prior art: toxiproxy (https://github.com/Shopify/toxiproxy), copied for its model: a proxy in front of one port,
named profiles made of toxics (latency, reset_peer, a hard outage), switched live while connections stay open.
toxiproxy itself is not used because its toxicity is decided once per connection, so it cannot emulate per-chunk
loss, and the harness needs one `pip install`, not a Go binary.

Profiles (switch live with Proxy.set_profile):
  cairo-wifi  400 ms added round trip (200 ms each way, +-25% jitter); 40% of chunks "lost" = delivered late by a
              TCP-style retransmit timeout (1 s, doubling while the retransmit is lost again, capped 8 s); each
              chunk has a 2% chance of resetting its whole connection (RST).
  outage-30s  nothing is forwarded for 30 s (new connections are accepted and held, open ones freeze), then the
              link comes back at cairo-wifi quality.
  clean       pass-through, for checking the harness itself.

Bytes are never dropped or reordered (TCP does not do that); loss shows up as delay, which is what an app sees.
"""
from __future__ import annotations

import asyncio
import random
import socket
import struct
import time
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Profile:
    name: str
    latency_ms: float = 0.0        # added round trip; half per direction
    jitter: float = 0.25           # +- fraction of the one-way delay
    loss: float = 0.0              # chance a chunk needs a retransmit
    rto_ms: float = 1000.0         # first retransmit timeout; doubles per repeat loss
    rto_cap_ms: float = 8000.0
    reset: float = 0.0             # chance per chunk that the connection is reset
    outage_s: float = 0.0          # >0: a hard outage of this length starts when the profile is applied
    after: str | None = None       # profile applied when the outage ends


PROFILES = {
    "clean": Profile("clean"),
    "cairo-wifi": Profile("cairo-wifi", latency_ms=400, loss=0.40, reset=0.02),
    "outage-30s": Profile("outage-30s", outage_s=30, after="cairo-wifi"),
}


class Proxy:
    def __init__(self, target_host: str, target_port: int, listen_host: str = "127.0.0.1", listen_port: int = 0, seed: int | None = None):
        self.target = (target_host, target_port)
        self.listen = (listen_host, listen_port)
        self.rng = random.Random(seed)
        self.profile = PROFILES["clean"]
        self.up = asyncio.Event()
        self.up.set()
        self.outage_until = 0.0
        self.server: asyncio.AbstractServer | None = None
        self.conns: set[asyncio.Task] = set()
        self.stats = {"conns": 0, "chunks": 0, "late": 0, "resets": 0, "bytes": 0}
        self._outage_task: asyncio.Task | None = None

    @property
    def port(self) -> int:
        return self.server.sockets[0].getsockname()[1]

    async def start(self) -> "Proxy":
        self.server = await asyncio.start_server(self._accept, *self.listen)
        return self

    async def stop(self) -> None:
        if self._outage_task:
            self._outage_task.cancel()
        if self.server:
            self.server.close()
        for t in list(self.conns):
            t.cancel()
        await asyncio.gather(*self.conns, return_exceptions=True)

    def set_profile(self, name: str) -> Profile:
        p = PROFILES[name]
        self.profile = p
        if self._outage_task:
            self._outage_task.cancel()
            self._outage_task = None
        if p.outage_s > 0:
            self.up.clear()
            self.outage_until = time.monotonic() + p.outage_s
            self._outage_task = asyncio.ensure_future(self._outage(p))
        else:
            self.up.set()
        return p

    async def _outage(self, p: Profile) -> None:
        await asyncio.sleep(p.outage_s)
        if p.after:
            self.profile = PROFILES[p.after]
        self.up.set()

    # ---- connections ----
    async def _accept(self, cr: asyncio.StreamReader, cw: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        self.conns.add(task)
        self.stats["conns"] += 1
        try:
            await self.up.wait()                      # an outage holds new connections too
            try:
                ur, uw = await asyncio.open_connection(*self.target)
            except OSError:
                self._rst(cw)
                return
            await asyncio.gather(self._pump(cr, uw, cw, uw), self._pump(ur, cw, cw, uw))
        except (asyncio.CancelledError, ConnectionError, OSError):
            pass
        finally:
            self.conns.discard(task)
            for w in (cw,):
                self._close(w)

    @staticmethod
    def _close(w: asyncio.StreamWriter) -> None:
        try:
            w.close()
        except Exception:
            pass

    @staticmethod
    def _rst(w: asyncio.StreamWriter) -> None:
        s = w.get_extra_info("socket")
        try:
            if s is not None:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))   # close() sends RST
        except OSError:
            pass
        Proxy._close(w)

    def _delay(self) -> float:
        p = self.profile
        d = p.latency_ms / 2 / 1000
        if d:
            d *= 1 + self.rng.uniform(-p.jitter, p.jitter)
        rto = p.rto_ms
        late = False
        while p.loss and self.rng.random() < p.loss:   # lost again -> wait the doubled timeout
            d += rto / 1000
            rto = min(rto * 2, p.rto_cap_ms)
            late = True
        if late:
            self.stats["late"] += 1
        return d

    async def _pump(self, r: asyncio.StreamReader, w: asyncio.StreamWriter, a: asyncio.StreamWriter, b: asyncio.StreamWriter) -> None:
        """Copy r -> w. Chunks keep their order and delays do not stack: each is released at max(previous release, arrival + its delay)."""
        q: asyncio.Queue = asyncio.Queue()

        async def read() -> None:
            last = 0.0
            try:
                while True:
                    chunk = await r.read(4096)
                    if not chunk:
                        break
                    await self.up.wait()                  # frozen during an outage
                    self.stats["chunks"] += 1
                    self.stats["bytes"] += len(chunk)
                    if self.profile.reset and self.rng.random() < self.profile.reset:
                        self.stats["resets"] += 1
                        self._rst(a); self._rst(b)
                        return
                    now = time.monotonic()
                    last = max(last, now + self._delay())
                    q.put_nowait((last, chunk))
            except (ConnectionError, OSError):
                pass
            finally:
                q.put_nowait(None)

        reader = asyncio.ensure_future(read())
        try:
            while True:
                item = await q.get()
                if item is None:
                    break
                release, chunk = item
                wait = release - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                await self.up.wait()
                w.write(chunk)
                await w.drain()
            if w.can_write_eof():
                w.write_eof()
        except (ConnectionError, OSError, RuntimeError):
            pass
        finally:
            reader.cancel()
