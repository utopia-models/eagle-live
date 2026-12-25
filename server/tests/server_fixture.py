"""The scratch-server fixture the prep tests share (it lived in test_queue.py, which went with the prompter: fleet#18802)."""
import asyncio, importlib, os, sys
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

W = {"X-Eagle-Live-Write": "s3cret"}


@pytest.fixture
def vz(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    (tmp_path / "secret").write_text("s3cret\n")
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("EAGLE_LIVE_WRITE_SECRET_FILE", str(tmp_path / "secret"))
    import eagle_live
    return importlib.reload(eagle_live), tmp_path


def run(v, fn):
    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            return await fn(c)
    return asyncio.run(go())
