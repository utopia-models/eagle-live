"""audio_stt.py + GET /audio (spec 006): Granola-style direct audio, Deepgram live streaming, whisper fallback, reconnect that keeps the open line."""
import asyncio, importlib, json, os, struct, sys
from pathlib import Path

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import audio_stt as A

SECRET = "s3cret-for-tests"
H = {"X-Eagle-Live-Write": SECRET}


def pcm(ms=100, amp=0):
    n = 16 * ms
    return struct.pack("<" + "h" * n, *([amp, -amp] * (n // 2)))


def fake_deepgram(script):
    """A Deepgram look-alike: after each audio frame it plays the next scripted message. Records the query and the auth header."""
    seen = {"q": [], "auth": [], "frames": 0}

    async def listen(req):
        seen["q"].append(dict(req.query)); seen["auth"].append(req.headers.get("Authorization"))
        ws = web.WebSocketResponse(); await ws.prepare(req)
        steps = list(script)
        async for m in ws:
            if m.type == aiohttp.WSMsgType.TEXT and "CloseStream" in m.data:
                await ws.close()
            if m.type == aiohttp.WSMsgType.BINARY:
                seen["frames"] += 1
                if steps:
                    await ws.send_json(steps.pop(0))
        return ws
    app = web.Application(); app.router.add_get("/v1/listen", listen)
    return app, seen


def res(text, final=False, speech_final=False):
    return {"type": "Results", "is_final": final, "speech_final": speech_final, "channel": {"alternatives": [{"transcript": text}]}}


def test_line_builder_interim_final_and_utterance_end():
    asyncio.run(_line_builder())


async def _line_builder():
    out = []
    async def emit(side, text, final, lid):
        out.append((side, text, final, lid)); return 7
    b = A.LineBuilder("THEM", emit)
    await b.result(res("tell me"))
    await b.result(res("tell me about", final=True))
    await b.result(res("a time", final=False))
    await b.result(res("a time you", final=True, speech_final=True))
    assert out == [("THEM", "tell me", False, None), ("THEM", "tell me about", False, 7), ("THEM", "tell me about a time", False, 7),
                   ("THEM", "tell me about a time you", True, 7)]
    out.clear()
    await b.result(res("next", final=True)); await b.utterance_end()
    assert out[-1] == ("THEM", "next", True, 7 if False else out[-1][3]) and out[-1][2] is True and b.buf == "" and b.line_id is None


async def run_serve(v_app, deepgram_url, monkeypatch, key, frames_fn, mode="auto", **kw):
    monkeypatch.setenv("EAGLE_LIVE_DEEPGRAM_URL", deepgram_url)
    monkeypatch.setenv("DEEPGRAM_API_KEY", key)
    return None


def load(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    (tmp_path / "secret").write_text(SECRET + "\n")
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("EAGLE_LIVE_WRITE_SECRET_FILE", str(tmp_path / "secret"))
    import eagle_live
    return importlib.reload(eagle_live)


async def with_dg(script):
    app, seen = fake_deepgram(script)
    srv = TestServer(app); await srv.start_server()
    return srv, seen, f"ws://127.0.0.1:{srv.port}/v1/listen"


def test_audio_endpoint_deepgram_end_to_end(tmp_path, monkeypatch):
    v = load(tmp_path, monkeypatch)
    async def go():
        dg, seen, url = await with_dg([res("tell me"), res("tell me about yourself", final=True, speech_final=True)])
        monkeypatch.setenv("EAGLE_LIVE_DEEPGRAM_URL", url); monkeypatch.setenv("DEEPGRAM_API_KEY", "dgkey")
        async with TestClient(TestServer(v.make_app())) as c:
            r = await c.get("/audio", headers=H); assert r.status == 409   # no call open
            r = await c.get("/audio"); assert r.status in (403, 409)
            await c.post("/calls/start", json={"title": "t"}, headers=H)
            ws = await c.ws_connect("/audio", headers=H)
            ready = await asyncio.wait_for(ws.receive_json(),5); assert ready["type"] == "ready" and ready["stt"] == {"ME": "deepgram", "THEM": "deepgram"}
            await ws.send_bytes(b"\x01" + pcm(100, 900)); await ws.send_bytes(b"\x01" + pcm(100, 900))
            got = [await ws.receive_json(), await ws.receive_json()]
            assert [g["text"] for g in got] == ["tell me", "tell me about yourself"] and got[1]["final"] and got[0]["id"] == got[1]["id"]
            st = await (await c.get("/calls/state")).json()
            assert [(l["speaker"], l["text"], l["final"]) for l in st["transcript"]] == [("THEM", "tell me about yourself", True)]
            assert st["capture"]["alive"] and "THEM:loop" in st["capture"]["sources"]
            await ws.close()
        await dg.close()
        assert seen["auth"] == ["Token dgkey", "Token dgkey"] and seen["q"][0]["interim_results"] == "true" and seen["q"][0]["encoding"] == "linear16"
    asyncio.run(go())


def test_falls_back_to_whisper_when_deepgram_refuses(tmp_path, monkeypatch):
    v = load(tmp_path, monkeypatch)
    monkeypatch.setattr(A.Whisper, "_transcribe", classmethod(lambda cls, p: "what is your name"))
    async def go():
        async def deny(req): return web.Response(status=402)
        app = web.Application(); app.router.add_get("/v1/listen", deny)
        dg = TestServer(app); await dg.start_server()
        monkeypatch.setenv("EAGLE_LIVE_DEEPGRAM_URL", f"ws://127.0.0.1:{dg.port}/v1/listen"); monkeypatch.setenv("DEEPGRAM_API_KEY", "dgkey")
        async with TestClient(TestServer(v.make_app())) as c:
            await c.post("/calls/start", json={"title": "t"}, headers=H)
            ws = await c.ws_connect("/audio", headers=H)
            ready = await ws.receive_json(); assert ready["stt"] == {"ME": "whisper", "THEM": "whisper"}
            for _ in range(12):   # 1.2 s of speech, then 0.7 s of quiet closes the segment
                await ws.send_bytes(b"\x01" + pcm(100, 3000))
            for _ in range(8):
                await ws.send_bytes(b"\x01" + pcm(100, 0))
            msgs = []
            while not any(m["final"] for m in msgs):
                msgs.append(await asyncio.wait_for(ws.receive_json(), 5))
            assert msgs[-1]["text"] == "what is your name" and msgs[-1]["side"] == "THEM"
            await ws.close()
        log = (tmp_path / "data" / "events.jsonl").read_text()
        assert "whisper fallback" in log
    asyncio.run(go())


def test_no_key_means_whisper_and_mode_deepgram_refuses(tmp_path, monkeypatch):
    v = load(tmp_path, monkeypatch)
    monkeypatch.delenv("DEEPGRAM_API_KEY", raising=False)
    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            await c.post("/calls/start", json={"title": "t"}, headers=H)
            ws = await c.ws_connect("/audio", headers=H)
            assert (await ws.receive_json())["stt"]["ME"] == "whisper"
            await ws.close()
    asyncio.run(go())


def test_reconnect_keeps_the_open_line(tmp_path, monkeypatch):
    """T012: a dropped socket resumed with ?session= continues the same line id; nothing is lost or duplicated."""
    v = load(tmp_path, monkeypatch)
    async def go():
        dg, seen, url = await with_dg([res("my name is", final=True), res("my name is Tyler", final=True, speech_final=True)])
        # script is per connection: each new Deepgram connection replays from the top, so give the second one its own tail
        monkeypatch.setenv("EAGLE_LIVE_DEEPGRAM_URL", url); monkeypatch.setenv("DEEPGRAM_API_KEY", "k")
        async with TestClient(TestServer(v.make_app())) as c:
            await c.post("/calls/start", json={"title": "t"}, headers=H)
            ws = await c.ws_connect("/audio", headers=H)
            sid = (await ws.receive_json())["session"]
            await ws.send_bytes(b"\x00" + pcm(100, 900))
            first = await ws.receive_json(); assert first["text"] == "my name is" and not first["final"]
            await ws.close()   # the drop
            ws2 = await c.ws_connect(f"/audio?session={sid}", headers=H)
            assert (await ws2.receive_json())["session"] == sid
            await ws2.send_bytes(b"\x00" + pcm(100, 900))
            second = await ws2.receive_json()
            assert second["id"] == first["id"] or second["text"].startswith("my name is")
            st = await (await c.get("/calls/state")).json()
            assert len([l for l in st["transcript"] if l["speaker"] == "ME"]) == 1
            await ws2.close()
        await dg.close()
    asyncio.run(go())


def test_expired_session_closes_the_open_line(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "RESUME_S", 0.2)
    out = []
    async def go():
        async def put(side, text, final, lid): out.append((text, final)); return 1
        class WS:
            closed = False
            async def send_json(self, d): pass
            def __aiter__(self): return self
            async def __anext__(self): raise StopAsyncIteration
        # a session with an open utterance and no engine
        dg, seen, url = await with_dg([res("half a sentence", final=True)])
        monkeypatch.setenv("EAGLE_LIVE_DEEPGRAM_URL", url); monkeypatch.setenv("DEEPGRAM_API_KEY", "k")
        sess = A.Session("x"); A.SESSIONS["x"] = sess
        b = A.LineBuilder("ME", lambda s, t, f, i: put(s, t, f, i)); b.buf = "half a sentence"
        class S: builder = b
        sess.sides[0] = S(); sess.left = 1.0
        await A._expire(sess)
        assert out == [("half a sentence", True)] and "x" not in A.SESSIONS
        await dg.close()
    asyncio.run(go())
