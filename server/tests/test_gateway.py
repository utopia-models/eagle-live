"""The gateway (server/gateway.py): many tenants on one host, one real eagle_live.py process each, nothing shared.
These tests start real tenant processes, so they also prove an unchanged eagle_live.py runs behind the prefix."""
import asyncio
import json
import os
import sys
from pathlib import Path

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gateway as gw  # noqa: E402

ADMIN = "admin-token-for-tests"
A = {"Authorization": f"Bearer {ADMIN}"}


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("EAGLE_LIVE_GATEWAY_ROOT", str(tmp_path / "gw"))
    monkeypatch.setenv("EAGLE_LIVE_GATEWAY_ADMIN_TOKEN", ADMIN)
    return tmp_path


def run(fn):
    async def go():
        async with TestClient(TestServer(gw.make_app())) as c:
            return await fn(c)
    return asyncio.run(go())


async def add(c, tid):
    r = await c.post("/hub/api/tenants", json={"id": tid}, headers=A)
    assert r.status == 201, await r.text()
    return await r.json()


def bear(t):
    return {"Authorization": f"Bearer {t['token']}"}


def test_admin_api_needs_the_admin_token_and_shows_no_token(env):
    async def f(c):
        no = await c.post("/hub/api/tenants", json={"id": "ann"})
        bad = await c.post("/hub/api/tenants", json={"id": "Bad Id!"}, headers=A)
        ann = await add(c, "ann")
        dup = await c.post("/hub/api/tenants", json={"id": "ann"}, headers=A)
        lst = await (await c.get("/hub/api/tenants", headers=A)).json()
        health = await (await c.get("/hub/health")).json()
        return no.status, bad.status, ann, dup.status, lst, health
    no, bad, ann, dup, lst, health = run(f)
    assert (no, bad, dup) == (401, 400, 409)
    assert ann["token"].startswith("vzt_") and ann["write_secret"].startswith("vzw_") and ann["url"].endswith("/t/ann")
    assert ann["token"] not in json.dumps(lst) and lst["tenants"][0]["id"] == "ann"
    stored = (env / "gw" / "tenants.json").read_text()
    assert ann["token"] not in stored and gw.sha(ann["token"]) in stored   # only a hash is kept
    assert health == {"ok": True, "tenants": 1, "running": 0}


def test_two_tenants_share_nothing(env):
    async def f(c):
        ann, bob = await add(c, "ann"), await add(c, "bob")
        wa = {**bear(ann), "X-Eagle-Live-Write": ann["write_secret"]}
        assert (await c.post("/t/ann/calls/start", json={"title": "Ann's call"}, headers=wa)).status == 200
        assert (await c.post("/t/ann/lines", json={"ch": "them", "text": "What is your rate?"}, headers=bear(ann))).status == 200
        q = await c.post("/t/ann/queue", headers=wa, json={"source": "t", "items": [{"id": "s1", "title": "Ann", "text": "## [Me] Intro\nHi Sam,"}]})
        assert q.status == 200, await q.text()
        a_txt = await (await c.get("/t/ann/transcript?format=text", headers=bear(ann))).text()
        b_txt = await (await c.get("/t/bob/transcript?format=text", headers=bear(bob))).text()
        b_q = await (await c.get("/t/bob/queue", headers=bear(bob))).json()
        a_q = await (await c.get("/t/ann/queue", headers=bear(ann))).json()
        # Ann's write secret does not write to Bob, and Ann's token does not open Bob's path
        cross_w = await c.post("/t/bob/queue", headers={**bear(bob), "X-Eagle-Live-Write": ann["write_secret"]},
                               json={"source": "t", "items": [{"id": "x", "title": "x", "text": "## x\nhi"}]})
        cross_t = await c.get("/t/bob/health", headers=bear(ann))
        return a_txt, b_txt, a_q, b_q, cross_w.status, cross_t.status
    a_txt, b_txt, a_q, b_q, cross_w, cross_t = run(f)
    assert a_txt == "THEM: What is your rate?\n" and b_txt == ""
    assert json.dumps(a_q).count("s1") and "s1" not in json.dumps(b_q)
    assert cross_w in (401, 403) and cross_t == 401
    assert (env / "gw" / "tenants" / "ann" / "calls.json").exists()
    assert not (env / "gw" / "tenants" / "bob" / "calls.json").exists() or "rate" not in (env / "gw" / "tenants" / "bob" / "calls.json").read_text()


def test_auth_forms_cookie_capability_url_and_redirects(env):
    async def f(c):
        ann = await add(c, "ann")
        none = await c.get("/t/ann/health")
        first = await c.get(f"/t/ann/?token={ann['token']}", allow_redirects=False)
        after = await c.get("/t/ann/health")                       # the cookie the first visit set
        page = await c.get("/t/ann/")
        cap = await c.get(f"/k/{ann['token']}/health")
        wrongkey = await c.get("/k/nope/health")
        app = await c.get("/t/ann/app", allow_redirects=False)     # eagle_live.py redirects /app -> /app/
        return none.status, first.status, first.headers.get("Location"), first.cookies, after.status, \
            await page.text(), cap.status, wrongkey.status, app.headers.get("Location")
    none, st, loc, cookies, after, page, cap, wrongkey, app_loc = run(f)
    assert none == 401 and st == 302 and loc == "/t/ann/" and "eagle_live_t_ann" in cookies
    assert cookies["eagle_live_t_ann"]["path"] == "/t/ann/" and cookies["eagle_live_t_ann"]["httponly"]
    assert after == 200 and "<title>Eagle Live</title>" in page
    assert cap == 200 and wrongkey == 401
    assert app_loc == "/t/ann/app/"


def test_feed_websocket_through_the_gateway(env):
    async def f(c):
        ann = await add(c, "ann")
        await c.post("/t/ann/calls/start", json={}, headers={**bear(ann), "X-Eagle-Live-Write": ann["write_secret"]})
        ws = await c.ws_connect(f"/k/{ann['token']}/feed")
        first = await ws.receive_json(timeout=5)
        await c.post("/t/ann/lines", json={"ch": "me", "text": "hello there"}, headers=bear(ann))
        frame = await ws.receive_json(timeout=5)
        while frame["type"] == "status":   # "call ... live" comes before the first line
            frame = await ws.receive_json(timeout=5)
        await ws.close()
        return first, frame
    first, frame = run(f)
    assert first["type"] == "status" and frame["type"] == "line" and frame["text"] == "hello there"


def test_tenant_process_is_isolated_from_the_operator(env, monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_SPEAKER_SCRIPT", "/etc/operator-only.md")
    monkeypatch.setenv("EAGLE_LIVE_STT", "off")
    monkeypatch.setenv("EAGLE_LIVE_GATEWAY_PASS_ENV", "EAGLE_LIVE_STT")
    reg = gw.Registry(env / "gw")
    reg.add("ann")
    e = gw.tenant_env(reg, "ann", 1234, "internal")
    assert "EAGLE_LIVE_SPEAKER_SCRIPT" not in e and e["EAGLE_LIVE_STT"] == "off"
    assert e["EAGLE_LIVE_DATA"] == str(env / "gw" / "tenants" / "ann") and e["EAGLE_LIVE_HOST"] == "127.0.0.1"
    assert e["EAGLE_LIVE_TOKEN"] == "internal"

    async def f(c):
        ann = await add(c, "bob")
        await c.get("/t/bob/health", headers=bear(ann))
        t = c.app[gw.HUB].live["bob"]
        async with aiohttp.ClientSession() as s:   # the tenant process refuses a write without the gateway's internal token
            r = await s.post(f"http://127.0.0.1:{t.port}/call/start", json={})
            direct = r.status
        stop = await c.post("/hub/api/tenants/bob/stop", headers=A)
        running = t.running
        again = await c.get("/t/bob/health", headers=bear(ann))       # starts again on the next request
        rot = await (await c.post("/hub/api/tenants/bob/rotate", headers=A)).json()
        old = await c.get("/t/bob/health", headers=bear(ann))
        new = await c.get("/t/bob/health", headers=bear(rot))
        gone = await c.delete("/hub/api/tenants/bob?purge=1", headers=A)
        return direct, stop.status, running, again.status, old.status, new.status, gone.status
    direct, stop, running, again, old, new, gone = run(f)
    assert direct == 401 and stop == 200 and running is False and again == 200
    assert old == 401 and new == 200 and gone == 200 and not (env / "gw" / "tenants" / "bob").exists()


def test_cli_add_list_rotate_remove(env, capsys):
    assert gw.main(["add", "cara"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["id"] == "cara" and out["token"].startswith("vzt_")
    assert gw.main(["add", "cara"]) == 1
    assert gw.main(["list"]) == 0 and json.loads(capsys.readouterr().out)[0]["id"] == "cara"
    assert gw.main(["rotate", "cara"]) == 0 and json.loads(capsys.readouterr().out)["token"] != out["token"]
    assert gw.main(["remove", "cara", "--purge"]) == 0
    assert gw.main(["rotate", "cara"]) == 1
