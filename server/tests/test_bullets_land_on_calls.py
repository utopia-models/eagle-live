"""UTO-8666 (the user 2026-12-06): Eagle Live has three tabs, VSLs / Calls / SETTINGS. POST /bullets (MCP post_bullets) and
POST /lines (MCP post_line) land in the Calls tab's store (GET /calls/state), the Clear button's POST /calls/clear works
without the write secret, the dead #m-call view is gone and ."""
import asyncio, importlib, os, re, sys
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
SECRET = "s3cret-for-tests"
H = {"X-Eagle-Live-Write": SECRET}
HTML = (ROOT / "app" / "ui" / "app.html").read_text()


@pytest.fixture
def v(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    (tmp_path / "secret").write_text(SECRET + "\n")
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("EAGLE_LIVE_WRITE_SECRET_FILE", str(tmp_path / "secret"))
    import eagle_live
    return importlib.reload(eagle_live)


def run(v, fn):
    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            return await fn(c)
    return asyncio.run(go())


def test_bullets_render_a_card_on_calls(v):
    async def f(c):
        await c.post("/calls/start", json={"title": "Demo call"}, headers=H)
        r = await c.post("/bullets", json={"bullets": ["Yes, Monday works.", "What is first?"], "for": "Can you start Monday?"})
        assert r.status == 200 and (await r.json())["sid"]
        return await (await c.get("/calls/state")).json()
    st = run(v, f)
    assert st["active"] is True and st["title"] == "Demo call"
    (card,) = st["cards"]
    assert card["asked"] == "Can you start Monday?" and card["say"] == "- Yes, Monday works.\n- What is first?" and card["next"] == ""


def test_lines_land_on_calls_and_an_interim_is_replaced(v):
    async def f(c):
        await c.post("/calls/start", json={"title": "Demo call"}, headers=H)
        await c.post("/lines", json={"ch": "them", "text": "Can you", "final": False})
        await c.post("/lines", json={"ch": "them", "text": "Can you start Monday?"})
        await c.post("/lines", json={"ch": "me", "text": "Yes."})
        return await (await c.get("/calls/state")).json()
    tr = run(v, f)["transcript"]
    assert [(l["speaker"], l["text"], l["final"]) for l in tr] == [("THEM", "Can you start Monday?", True), ("ME", "Yes.", True)]


def test_clear_needs_no_write_secret_and_keeps_the_call_open(v):
    async def f(c):
        await c.post("/calls/start", json={"title": "Demo call"}, headers=H)
        await c.post("/bullets", json={"bullets": ["a"]})
        await c.post("/lines", json={"ch": "me", "text": "hi"})
        r = await c.post("/calls/clear", json={})
        return r.status, await (await c.get("/calls/state")).json()
    status, st = run(v, f)
    assert status == 200 and st["cards"] == [] and st["transcript"] == [] and st["active"] is True and st["title"] == "Demo call"


def test_clear_honours_the_bearer_token(v, monkeypatch):
    monkeypatch.setattr(v, "TOKEN", "tok")
    async def f(c):
        return (await c.post("/calls/clear")).status, (await c.post("/calls/clear", headers={"Authorization": "Bearer tok"})).status
    assert run(v, f) == (401, 200)


def test_the_app_clear_button_calls_calls_clear():
    fn = HTML[HTML.index('$("callsclear").onclick'):]
    fn = fn[: fn.index("\n};")]
    assert 'api("calls/clear"' in fn and "calls/reset" not in fn


def test_tabs_in_order_calls_settings_and_no_vsls():
    tabs = re.findall(r'<span class="tab [^"]*" id="(tab-\w+)"[^>]*>([^<]+)</span>', HTML)
    assert tabs == [("tab-calls", "Calls"), ("tab-settings", "SETTINGS")], tabs   # Calendar is the <button> before them
    assert "Speaker Script</span>" not in HTML and 'id="tab-tscript"' not in HTML and ">VSLs<" not in HTML   # moved to Universe (fleet#18802)


def test_no_queue_bar_take_header_or_top_button():
    """the queue bar, the VSL / TAKE header and the Top button belonged to VSLs, which moved to Universe (fleet#18802)"""
    for el in ('id="qnav"', 'id="jobhdr"', 'id="topbtn"', 'id="clipbanner"', '"queue"', '"speaker-script"', 'getJSON("player/banner")'):
        assert el not in HTML, el


def test_dead_call_view_is_gone():
    assert 'id="m-call"' not in HTML and 'id="sugs"' not in HTML and 'id="tab-call"' not in HTML and '"call", "calls"' not in HTML



def test_capture_exclusion_untouched():
    main = (ROOT / "app" / "src" / "main.rs").read_text()
    assert "WDA_EXCLUDEFROMCAPTURE" in main or "content_protected" in main or "contentProtected" in main


def test_no_call_open_no_line_card_or_bullet_lands(v):
    """12-10: a fleet worker's post_line put 'Fleet worker asks Tyler...' on the Calls tab with no call open. Every writer is refused 409 until a call is open."""
    async def f(c):
        out = []
        out.append((await c.post("/lines", json={"ch": "me", "text": "Fleet worker asks Tyler: what questions do you have?"})).status)
        out.append((await c.post("/lines", json={"lines": [{"ch": "them", "text": "x"}]})).status)
        out.append((await c.post("/bullets", json={"bullets": ["a"]})).status)
        out.append((await c.post("/calls/transcript", json={"speaker": "ME", "text": "hi", "final": True}, headers=H)).status)
        out.append((await c.post("/calls/card", json={"asked": "q", "say": "a"}, headers=H)).status)
        st = await (await c.get("/calls/state")).json()
        return out, st
    out, st = run(v, f)
    assert out == [409] * 5 and st["transcript"] == [] and st["cards"] == [] and st["active"] is False


def test_the_refusal_logs_who_asked_and_a_call_re_opens_the_door(v):
    async def f(c):
        r = await c.post("/lines", json={"ch": "me", "text": "hello"}, headers={"User-Agent": "fleet-worker/1"})
        assert r.status == 409 and (await r.json())["refused"] is True
        await c.post("/calls/start", json={"title": "Real call"}, headers=H)
        ok = await c.post("/lines", json={"ch": "them", "text": "What is your rate?"})
        await c.post("/call/end", json={})
        after = await c.post("/lines", json={"ch": "me", "text": "late"})
        return ok.status, after.status
    ok, after = run(v, f)
    assert (ok, after) == (200, 409)
    ev = [__import__("json").loads(l) for l in v.LOG.read_text().splitlines()]
    (ref,) = [e for e in ev if e.get("ev") == "refused_no_call" and e["what"] == "line" and e["ua"] == "fleet-worker/1"][:1]
    assert ref["route"] == "/lines" and ref["peer"]
