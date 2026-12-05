"""Tyler 2026-12-03: the agent's mode (Live / Listen only / Idle) is the voice gateway's, one source of truth. Alt+E / Alt+M ask it
through this server (/talk/mode: the URL and bearer token stay here), the answer is READ BACK from the gateway's GET /switch, and
a failed switch is an error, never a faked state."""
import asyncio
import importlib
import os
import sys
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
TOKEN = "t0ken"


def load(tmp_path, monkeypatch, **env):
    for k in list(os.environ):
        if k.startswith("VIZIER_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("VIZIER_DATA", str(tmp_path))
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import vizier
    return importlib.reload(vizier)


def gateway(state, refuse=None, ignore=False):
    """ears.py's /switch: GET reads, POST {"mode"} sets (bearer). refuse = a status+error; ignore = answers 200 but keeps the mode."""
    def view():
        m = state["mode"]
        return {"mode": m, "ears": m != "idle", "mouth": m == "conversation", "room": "eagle", "state": "on"}

    @web.middleware
    async def auth(req, handler):
        if req.headers.get("Authorization") != "Bearer " + TOKEN:
            return web.json_response({"error": "bearer token required"}, status=401)
        return await handler(req)

    async def get(_):
        return web.json_response(view())

    async def post(req):
        b = await req.json()
        state["posts"].append(b)
        if refuse:
            return web.json_response({"error": refuse[1], "mode": state["mode"]}, status=refuse[0])
        if not ignore:
            state["mode"] = b["mode"]
        return web.json_response(view())
    app = web.Application(middlewares=[auth])
    app.router.add_get("/switch", get)
    app.router.add_post("/switch", post)
    return app


def run(vz, gw_app, fn, **env):
    async def go():
        async with TestClient(TestServer(gw_app)) as g:
            vz.SWITCH_URL = str(g.make_url("")).rstrip("/")
            vz.SWITCH_TOKEN = env.get("token", TOKEN)
            async with TestClient(TestServer(vz.make_app())) as c:
                return await fn(c)
    return asyncio.run(go())


def test_not_configured_says_so(tmp_path, monkeypatch):
    vz = load(tmp_path, monkeypatch)

    async def go():
        async with TestClient(TestServer(vz.make_app())) as c:
            d = await (await c.get("/talk/mode")).json()
            assert d["configured"] is False and d["mode"] is None and "VIZIER_SWITCH_URL" in d["error"]
            d = await (await c.post("/talk/mode", json={"mode": "idle"})).json()
            assert d["configured"] is False and d["ok"] is False
    asyncio.run(go())


def test_get_reads_the_gateway(tmp_path, monkeypatch):
    vz = load(tmp_path, monkeypatch)
    st = {"mode": "recording", "posts": []}

    async def fn(c):
        d = await (await c.get("/talk/mode")).json()
        assert d["ok"] and d["mode"] == "recording" and d["label"] == "Listen only"
        assert d["ears"] is True and d["mouth"] is False and d["room"] == "eagle"
    run(vz, gateway(st), fn)


def test_a_switch_is_posted_then_read_back(tmp_path, monkeypatch):
    vz = load(tmp_path, monkeypatch)
    st = {"mode": "conversation", "posts": []}

    async def fn(c):
        r = await c.post("/talk/mode", json={"mode": "idle", "src": "hotkey:ears"})
        d = await r.json()
        assert r.status == 200 and d["ok"] and d["mode"] == "idle" and d["label"] == "Idle" and d["ears"] is False
        assert st["posts"] == [{"mode": "idle"}]
        d = await (await c.post("/talk/mode", json={"mode": "Listen only"})).json()
        assert d["ok"] and d["mode"] == "recording"
    run(vz, gateway(st), fn)


def test_a_gateway_that_keeps_the_old_mode_is_an_error_not_a_success(tmp_path, monkeypatch):
    vz = load(tmp_path, monkeypatch)
    st = {"mode": "conversation", "posts": []}

    async def fn(c):
        r = await c.post("/talk/mode", json={"mode": "idle"})
        d = await r.json()
        assert r.status == 502 and d["ok"] is False
        assert d["mode"] == "conversation", "the state shown is the one the gateway reports, not the one asked for"
        assert "asked Idle" in d["error"] and "Live" in d["error"]
    run(vz, gateway(st, ignore=True), fn)


def test_a_refusal_shows_the_gateways_own_error(tmp_path, monkeypatch):
    vz = load(tmp_path, monkeypatch)
    st = {"mode": "idle", "posts": []}

    async def fn(c):
        r = await c.post("/talk/mode", json={"mode": "conversation"})
        d = await r.json()
        assert r.status == 502 and not d["ok"] and "wake-only" in d["error"] and d["mode"] == "idle"
    run(vz, gateway(st, refuse=(409, "wake-only: only the wake phrase changes the mode")), fn)


def test_a_bad_token_is_an_error(tmp_path, monkeypatch):
    vz = load(tmp_path, monkeypatch)
    st = {"mode": "idle", "posts": []}

    async def fn(c):
        d = await (await c.get("/talk/mode")).json()
        assert d["ok"] is False and d["mode"] is None and "bearer" in d["error"]
        r = await c.post("/talk/mode", json={"mode": "idle"})
        assert r.status == 502 and (await r.json())["mode"] is None
    run(vz, gateway(st), fn, token="wrong")


def test_an_unreachable_gateway_is_an_error(tmp_path, monkeypatch):
    vz = load(tmp_path, monkeypatch, VIZIER_SWITCH_URL="http://127.0.0.1:9", VIZIER_SWITCH_TOKEN=TOKEN)

    async def go():
        async with TestClient(TestServer(vz.make_app())) as c:
            d = await (await c.get("/talk/mode")).json()
            assert d["configured"] and not d["ok"] and d["mode"] is None and d["error"]
            r = await c.post("/talk/mode", json={"mode": "idle"})
            assert r.status == 502
    asyncio.run(go())


def test_the_token_can_come_from_a_file(tmp_path, monkeypatch):
    f = tmp_path / "tok"
    f.write_text(TOKEN + "\n")
    vz = load(tmp_path, monkeypatch, VIZIER_SWITCH_TOKEN_FILE=str(f))
    assert vz.SWITCH_TOKEN == TOKEN


def test_an_unknown_mode_is_a_400(tmp_path, monkeypatch):
    vz = load(tmp_path, monkeypatch)
    st = {"mode": "idle", "posts": []}

    async def fn(c):
        r = await c.post("/talk/mode", json={"mode": "party"})
        assert r.status == 400 and st["posts"] == []
    run(vz, gateway(st), fn)
