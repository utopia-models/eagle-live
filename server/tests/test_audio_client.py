"""capture/audio_client.py (spec 006 T012): reconnect with jitter, session resume, frames held while down are replayed."""
import asyncio, sys
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "capture"))
import audio_client as AC


def test_backoff_is_full_jitter_capped():
    assert AC.backoff(0, lambda: 1.0) == 0.1 and AC.backoff(3, lambda: 1.0) == 0.8
    assert AC.backoff(50, lambda: 1.0) == 5.0 and AC.backoff(4, lambda: 0.0) == 0.0


def test_link_reconnects_resumes_session_and_replays():
    got, queries = [], []

    async def audio(req):
        queries.append(req.query.get("session", ""))
        ws = web.WebSocketResponse(); await ws.prepare(req)
        await ws.send_json({"type": "ready", "session": "s1", "stt": {}})
        n = 0
        async for m in ws:
            if m.type == web.WSMsgType.BINARY:
                got.append(m.data); n += 1
                if len(queries) == 1 and n == 2:
                    await ws.close()   # the drop, after two frames
        return ws

    async def go():
        app = web.Application(); app.router.add_get("/audio", audio)
        srv = TestServer(app); await srv.start_server()
        link = AC.Link({"url": f"http://127.0.0.1:{srv.port}", "write": "w"}, rnd=lambda: 0.01)
        t = asyncio.ensure_future(link.run())
        await asyncio.wait_for(link.up.wait(), 5)
        for i in range(6):
            link.send(i % 2, bytes([i]) * 4)
            await asyncio.sleep(0.15)
        await asyncio.sleep(0.5)
        link.stop(); t.cancel(); await srv.close()
        return link
    link = asyncio.run(go())
    assert link.connects == 2 and queries == ["", "s1"]          # reconnected on its own, resumed the session
    assert sorted(g[1:] for g in got)[-1] == bytes([5]) * 4      # nothing after the drop was lost
    assert len({g for g in got}) >= 6


def test_follow_streams_only_while_call_open():
    states = iter([False, False, True, True, None, False, False])
    made, logs = [], []

    class FakeLink:
        def __init__(self, cfg): made.append(1); self.pending = []
        async def run(self): await asyncio.sleep(60)
        def send(self, ch, pcm): pass
        def stop(self): pass

    def src(q, loop, stop):
        stop.wait(5)

    async def go():
        old = AC.cap.log; AC.cap.log = logs.append
        try:
            t = asyncio.ensure_future(AC.follow({}, {0: src}, poll=0.05, is_open=lambda c: next(states, False), mk_link=FakeLink))
            await asyncio.sleep(0.6); t.cancel()
        finally:
            AC.cap.log = old
    asyncio.run(go())
    assert len(made) == 1 and logs == ["audio: call open, streaming", "audio: call closed, idle"]
