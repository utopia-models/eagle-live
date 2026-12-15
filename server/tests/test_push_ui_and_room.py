"""Pushed UI updates and the status pill's source: a window on another bundle is told over /feed to reload; /calls/state carries the room's real state."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_calls import load, run  # noqa: E402


@pytest.fixture
def vz(tmp_path, monkeypatch):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text('<script src="/app/_expo/static/js/web/index-aaaa1111.js"></script>')
    monkeypatch.setenv("EAGLE_LIVE_WEB_DIST", str(web))
    v = load(tmp_path, monkeypatch)
    monkeypatch.setenv("EAGLE_LIVE_WEB_DIST", str(web))
    v.WEB_DIST = web
    return v, web


def test_window_on_an_old_bundle_is_told_to_reload_and_a_current_one_is_not(vz):
    v, web = vz
    async def f(c):
        old = await c.ws_connect("/feed?web=index-0000dead.js")
        await old.receive_json()                      # the status line
        told = await old.receive_json()
        cur = await c.ws_connect("/feed?web=index-aaaa1111.js")
        await cur.receive_json()
        return told, cur
    told, cur = run(v, f)
    assert told == {"type": "ui", "web": "index-aaaa1111.js"}


def test_calls_state_reads_the_room_from_ears_health(vz, monkeypatch):
    v, _ = vz
    async def f(c):
        r = await c.get("/calls/state"); return await r.json()
    monkeypatch.setattr(v, "ROOM_URL", "http://127.0.0.1:1/health")   # nothing answers: no room, the pill shows the call state only
    v._ROOM.update(t=0.0, v=None)
    assert run(v, f)["room"] is None


def test_app_ui_change_is_pushed_over_feed_with_its_hash(vz, tmp_path):
    """UTO-20429 (ask 9492): a change to app/ui reaches an open window as {"type":"ui","hash":...} on /feed, with no poll by the window."""
    v, web = vz
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "app.html").write_text("one")
    v.UI_DIR = ui
    async def f(c):
        ws = await c.ws_connect("/feed")
        await ws.receive_json()                       # the status line
        before = v.ui_version()["hash"]
        (ui / "app.html").write_text("two, longer")
        import asyncio
        while True:
            m = await asyncio.wait_for(ws.receive_json(), 8)
            if m.get("type") == "ui" and m.get("hash"):
                return before, m
    before, m = run(v, f)
    assert m["hash"] and m["hash"] != before
