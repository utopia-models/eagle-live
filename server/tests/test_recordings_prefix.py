"""Past calls in the app's Calendar tab (UTO-16472): the web build on the laptop is served by Eagle Live itself and calls /api/eagle-live/calls/recordings
on the same origin, so the recordings reads answer under /api/eagle-live as well as at the bare path (they answered 404 there before)."""
import asyncio, importlib, os, sys
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))


def test_recordings_answer_with_and_without_the_app_prefix(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path / "data"))
    import eagle_live
    v = importlib.reload(eagle_live)

    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            out = {}
            for p in ("/calls/recordings", "/api/eagle-live/calls/recordings"):
                r = await c.get(p)
                out[p] = (r.status, (await r.json()).get("recordings"))
            r = await c.get("/api/eagle-live/calls/recordings/nope")
            out["missing"] = r.status
            return out

    out = asyncio.run(go())
    assert out["/calls/recordings"] == (200, [])
    assert out["/api/eagle-live/calls/recordings"] == (200, [])
    assert out["missing"] != 405 and out["missing"] < 500
