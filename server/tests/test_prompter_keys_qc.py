"""ask 821: follow OFF by default, a lead marker one line ahead, his own keys step the lines, and a QC tab
(QA checklist + the last vsl_qa verdict) read from GET /qc."""
import asyncio, importlib, os, sys
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
HTML = (ROOT / "app" / "ui" / "app.html").read_text()
MAIN = (ROOT / "app" / "src" / "main.rs").read_text()


@pytest.fixture
def vz(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path / "data"))
    import eagle_live
    return importlib.reload(eagle_live), tmp_path, monkeypatch


def run(v, fn):
    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            return await fn(c)
    return asyncio.run(go())


async def _get(c, path):
    return await (await c.get(path)).json()


def test_qc_tab_is_wired_into_the_page():
    assert 'id="tab-qc"' in HTML and 'id="m-qc"' in HTML and 'readPanel("qc", "qc"' in HTML


def test_his_global_keys_are_registered():
    for k in ("KeyV", "KeyT", "ArrowDown", "ArrowUp"):
        assert f"Code::{k}" in MAIN, k
    for name in ('"alt+v"', '"alt+t"', '"down" | "up"'):
        assert name in MAIN, name
