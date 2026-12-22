"""Spec 001 T005: /health "commit" is the commit the running process started from, not what is on disk now."""
import asyncio
import importlib
import os
import sys
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test_health_commit_is_the_process_start_commit(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path))
    import eagle_live
    v = importlib.reload(eagle_live)
    started = v.PROCESS_COMMIT
    monkeypatch.setattr(v, "git_head", lambda root=v.ROOT: "f" * 40)   # a pull moved the checkout after the process started

    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            return await (await c.get("/health")).json()
    h = asyncio.run(go())
    assert h["commit"] == started != "f" * 40
    assert h["ui"]["commit"] == "f" * 40
