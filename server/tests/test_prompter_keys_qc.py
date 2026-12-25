"""ask 821: follow OFF by default, a lead marker one line ahead, his own keys step the lines, and a QC tab
(QA checklist + the last vsl_qa verdict) read from GET /qc."""
import asyncio, importlib, json, os, re, sys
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


def test_current_line_is_lit_no_next_marker_and_only_keys_and_clicks_move_the_cursor():
    fn = HTML[HTML.index("function drawTscript("):HTML.index("async function loadTscript()")]
    assert "i === tsCur" in fn and "NEXT" not in fn and "lead" not in fn   # the CURRENT line is lit; the next one is only dimmed (no NEXT marker)
    step = HTML[HTML.index("function panelStep(d)"):][:700]
    assert 'mode === "tscript"' in step and "tsSetCur(Math.max(0, Math.min(n - 1, tsCur + d)))" in step
    # nothing else assigns the cursor (no voice, no timer)
    # the declaration, the clamp when the script shrinks, the keyed step, and a click on a row, the take reset (/prompter/goto),
        # and a new script from the queue (showScript: line 1); the key step and a click go through tsSetCur, the one assignment of the move
    assert len(re.findall(r"\btsCur\s*=[^=]", HTML)) == 5


def test_his_global_keys_are_registered():
    for k in ("KeyV", "KeyT", "ArrowDown", "ArrowUp"):
        assert f"Code::{k}" in MAIN, k
    for name in ('"alt+v"', '"alt+t"', '"down" | "up"'):
        assert name in MAIN, name
