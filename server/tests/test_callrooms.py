"""One LiveKit room per call (UTO-12646): POST /calls opens c_<uuid> with room call-<uuid>, tokens are per room and per role,
the room is deleted at call end, and no token is ever minted for any other room (an agent room like `horus` included).
The default for a standalone user is EAGLE_LIVE_MEDIA=local: no media server, no keys."""
import asyncio
import base64
import hashlib
import hmac
import json
import sys
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

SERVER = Path(__file__).resolve().parents[1]
REPO = SERVER.parent
sys.path.insert(0, str(SERVER))
sys.path.insert(0, str(REPO / "capture"))
from test_calls import H, load  # noqa: E402

import callrooms as cr  # noqa: E402
import eagle_live_capture as cap  # noqa: E402

KEY, SECRET = "APIkey123", "a-secret-that-is-long-enough-for-livekit-0123"


def verify(token: str, secret: str = SECRET) -> dict:
    h, b, s = token.split(".")
    want = base64.urlsafe_b64encode(hmac.new(secret.encode(), f"{h}.{b}".encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
    assert hmac.compare_digest(s, want), "bad signature"
    return json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))


class FakeLiveKit:
    """RoomService over Twirp, as LiveKit serves it: records CreateRoom/DeleteRoom and checks the admin token."""

    def __init__(self):
        self.calls, self.rooms = [], set()

    def app(self):
        a = web.Application()
        a.router.add_post("/twirp/livekit.RoomService/{m}", self.handle)
        return a

    async def handle(self, req):
        m, b = req.match_info["m"], await req.json()
        c = verify(req.headers["Authorization"].removeprefix("Bearer "))
        room = b.get("name") or b.get("room")
        assert c["iss"] == KEY and c["video"]["room"] == room and c["video"]["roomCreate"]
        self.calls.append((m, room))
        if m == "CreateRoom":
            self.rooms.add(room)
            return web.json_response({"name": room, "sid": "RM_x"})
        if room not in self.rooms:
            return web.json_response({"code": "not_found", "msg": "room not found"}, status=404)
        self.rooms.discard(room)
        return web.json_response({})


def run_lk(v, mp, fn):
    async def go():
        fake = FakeLiveKit()
        async with TestServer(fake.app()) as lk:
            base = str(lk.make_url("")).rstrip("/")
            mp.setenv("EAGLE_LIVE_MEDIA", "livekit")
            mp.setenv("EAGLE_LIVE_LIVEKIT_URL", base.replace("http", "ws", 1))
            mp.setenv("EAGLE_LIVE_LIVEKIT_API_KEY", KEY)
            mp.setenv("EAGLE_LIVE_LIVEKIT_API_SECRET", SECRET)
            async with TestClient(TestServer(v.make_app())) as c:
                return await fn(c, fake)
    return asyncio.run(go())


@pytest.fixture
def vz(tmp_path, monkeypatch):
    return load(tmp_path, monkeypatch), tmp_path, monkeypatch


# ---------------------------------------------------------------- the module


def test_no_agent_room_or_fleet_host_in_product_code():
    for f in (SERVER / "callrooms.py", REPO / "capture" / "eagle_live_capture.py"):
        src = f.read_text().lower()
        for marker in ("horus", "architect", "utopia", "fleet-infra", "17880", "7900", "infisical", "100.127."):
            assert marker not in src, (f.name, marker)


def test_ids_and_room_gate():
    call, room = cr.new_call()
    assert cr.CALL_RE.match(call) and cr.ROOM_RE.match(room) and call[2:] == room[5:]
    assert cr.room_for(call) == room
    for bad in ("horus", "architect", "eagle", "call-", "call-xyz", "call-" + "0" * 31, room + "x", " " + room):
        with pytest.raises(cr.MediaError) as e:
            cr.check_room(bad)
        assert e.value.status == 403


@pytest.mark.parametrize("agent_room", ["horus", "architect", "eagle"])
def test_never_mints_for_an_agent_room(agent_room):
    cfg = {"url": "ws://x", "key": KEY, "secret": SECRET, "ttl": 60}
    for role in cr.ROLES:
        with pytest.raises(cr.MediaError):
            cr.mint(role, agent_room, cfg=cfg)


def test_role_grants_are_scoped_to_one_room():
    cfg = {"url": "wss://lk.example", "key": KEY, "secret": SECRET, "ttl": 600}
    _, room = cr.new_call()
    g = {r: verify(cr.mint(r, room, cfg=cfg, now=1000)["token"]) for r in cr.ROLES}
    for r, c in g.items():
        assert c["iss"] == KEY and c["video"]["room"] == room and c["video"]["roomJoin"] is True
        assert c["exp"] == 1600 and c["attributes"]["role"] == r
        assert not any(c["video"].get(k) for k in ("roomCreate", "roomAdmin", "roomList"))
    assert g["capture"]["video"]["canPublish"] and not g["capture"]["video"]["canSubscribe"]
    assert set(g["capture"]["video"]["canPublishSources"]) == {"microphone", "screen_share_audio"}
    assert g["stt"]["video"]["canSubscribe"] and not g["stt"]["video"]["canPublish"] and g["stt"]["video"]["canPublishData"]
    v = g["viewer"]["video"]
    assert not v["canPublish"] and not v["canSubscribe"] and not v["canPublishData"]
    with pytest.raises(cr.MediaError):
        cr.mint("admin", room, cfg=cfg)


def test_standalone_default_is_local(monkeypatch):
    for k in ("EAGLE_LIVE_MEDIA", "EAGLE_LIVE_LIVEKIT_URL", "EAGLE_LIVE_LIVEKIT_API_KEY", "EAGLE_LIVE_LIVEKIT_API_SECRET"):
        monkeypatch.delenv(k, raising=False)
    assert cr.settings() == {"media": "local", "room_per_call": False, "room_pattern": "call-<uuid>", "ready": True}


def test_livekit_config_names_missing_setting(monkeypatch, tmp_path):
    monkeypatch.setenv("EAGLE_LIVE_MEDIA", "livekit")
    for k in ("EAGLE_LIVE_LIVEKIT_URL", "EAGLE_LIVE_LIVEKIT_API_KEY", "EAGLE_LIVE_LIVEKIT_API_SECRET", "EAGLE_LIVE_LIVEKIT_API_SECRET_FILE"):
        monkeypatch.delenv(k, raising=False)
    s = cr.settings()
    assert s["ready"] is False and "EAGLE_LIVE_LIVEKIT_URL" in s["error"]
    monkeypatch.setenv("EAGLE_LIVE_LIVEKIT_URL", "wss://lk.example")
    monkeypatch.setenv("EAGLE_LIVE_LIVEKIT_API_KEY", KEY)
    (tmp_path / "s").write_text(SECRET + "\n")
    monkeypatch.setenv("EAGLE_LIVE_LIVEKIT_API_SECRET_FILE", str(tmp_path / "s"))
    c = cr.livekit_config()
    assert c["secret"] == SECRET and c["api_url"] == "https://lk.example"
    assert SECRET not in json.dumps(cr.settings())


# ---------------------------------------------------------------- the server


def test_local_mode_opens_call_without_room(vz):
    v, *_ = vz
    async def f(c):
        r = await c.post("/calls", json={"title": "Ann"}, headers=H)
        j = await r.json()
        m = await (await c.get("/calls/media")).json()
        t = await c.post(f"/calls/{j['call_id']}/token", json={"role": "capture"}, headers=H)
        st = await (await c.get("/calls/state")).json()
        return r.status, j, m, t.status, st
    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            return await f(c)
    st, j, m, tst, state = asyncio.run(go())
    assert st == 200 and j["media"] == "local" and j["room"] is None and j["tokens"] == {}
    assert cr.CALL_RE.match(j["call_id"]) and m["media"] == "local" and m["call"]["room"] is None
    assert tst == 409 and state["active"] is True and state["title"] == "Ann"


def test_room_per_call_lifecycle(vz):
    v, _, mp = vz
    async def f(c, fake):
        a = await (await c.post("/calls", json={"title": "A", "roles": ["capture", "stt"]}, headers=H)).json()
        media = await (await c.get("/calls/media")).json()
        view = await c.post(f"/calls/{a['call_id']}/token", json={"role": "viewer"}, headers=H)
        b = await (await c.post("/calls", json={"title": "B"}, headers=H)).json()      # a new call: the old room goes
        old = await c.post(f"/calls/{a['call_id']}/token", json={"role": "capture"}, headers=H)
        end = await (await c.post(f"/calls/{b['call_id']}/end", json={}, headers=H)).json()
        after = await c.post(f"/calls/{b['call_id']}/token", json={"role": "capture"}, headers=H)
        return a, media, view.status, await view.json(), b, old.status, end, after.status, fake
    a, media, vst, vj, b, old, end, after, fake = run_lk(v, mp, f)
    assert a["media"] == "livekit" and a["room"] == "call-" + a["call_id"][2:] and a["url"].startswith("ws://")
    assert set(a["tokens"]) == {"capture", "stt"}
    for role, t in a["tokens"].items():
        cl = verify(t["token"])
        assert cl["video"]["room"] == a["room"] and cl["attributes"]["role"] == role
    assert media["media"] == "livekit" and media["ready"] and media["call"]["room"] == a["room"] and SECRET not in json.dumps(media)
    assert vst == 200 and verify(vj["token"])["video"]["room"] == a["room"] and vj["role"] == "viewer"
    assert b["room"] != a["room"] and old == 404
    assert end == {"ok": True, "call_id": b["call_id"], "room": b["room"], "room_deleted": True} and after == 404
    assert fake.calls == [("CreateRoom", a["room"]), ("CreateRoom", b["room"]), ("DeleteRoom", a["room"]), ("DeleteRoom", b["room"])]
    assert fake.rooms == set()
    assert not any(r in ("horus", "architect", "eagle") for _, r in fake.calls)


def test_call_end_and_reset_delete_the_room(vz):
    v, _, mp = vz
    async def f(c, fake):
        a = await (await c.post("/calls", json={}, headers=H)).json()
        await c.post("/call/end", json={})
        b = await (await c.post("/calls", json={}, headers=H)).json()
        await c.post("/calls/reset", json={}, headers=H)
        return a, b, fake
    a, b, fake = run_lk(v, mp, f)
    assert ("DeleteRoom", a["room"]) in fake.calls and ("DeleteRoom", b["room"]) in fake.calls and fake.rooms == set()


def test_auth_and_policy(vz):
    v, _, mp = vz
    async def f(c, fake):
        no = await c.post("/calls", json={}, headers={})
        off = await c.post("/calls", json={"title": "AI interview with Zorblax"}, headers=H)
        badrole = await c.post("/calls", json={"roles": ["admin"]}, headers=H)
        a = await (await c.post("/calls", json={}, headers=H)).json()
        tok_noauth = await c.post(f"/calls/{a['call_id']}/token", json={"role": "capture"})
        viewer_noauth = await c.post(f"/calls/{a['call_id']}/token", json={"role": "viewer"})
        horus = await c.post("/calls/horus/token", json={"role": "capture"}, headers=H)
        return no.status, off.status, badrole.status, tok_noauth.status, viewer_noauth.status, horus.status, fake
    no, off, badrole, tna, vna, horus, fake = run_lk(v, mp, f)
    assert (no, off, badrole, tna, vna) == (403, 200, 400, 403, 403)   # #208: an 'AI interview' title is a call like any other
    assert horus in (404, 405)                       # not even a route: only c_<uuid> ids have tokens
    assert len([m for m, _ in fake.calls if m == "CreateRoom"]) == 2


def test_media_off_and_misconfigured(vz):
    v, _, mp = vz
    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            mp.setenv("EAGLE_LIVE_MEDIA", "off")
            off = await c.post("/calls", json={}, headers=H)
            mp.setenv("EAGLE_LIVE_MEDIA", "livekit")
            mis = await c.post("/calls", json={}, headers=H)
            return off.status, mis.status, await mis.json()
    off, mis, j = asyncio.run(go())
    assert off == 409 and mis == 500 and "EAGLE_LIVE_LIVEKIT_URL" in j["error"]


# ---------------------------------------------------------------- the capture agent


def test_capture_refuses_a_fixed_token(tmp_path):
    with pytest.raises(cap.Refused):
        cap.config({"LIVEKIT_TOKEN": "x.y.z"}, here=tmp_path)
    (tmp_path / "capture.json").write_text(json.dumps({"token": "x.y.z"}))
    with pytest.raises(cap.Refused):
        cap.config({}, here=tmp_path)


def test_capture_default_config_is_standalone(tmp_path):
    assert cap.config({}, here=tmp_path) == {"url": "http://127.0.0.1:8786", "write": "", "livekit_url": ""}


@pytest.mark.parametrize("room", ["horus", "architect", "eagle", "call-1"])
def test_capture_refuses_a_token_for_another_room(room):
    tok = cr.jwt_hs256({"video": {"room": room, "roomJoin": True}}, SECRET)
    with pytest.raises(cap.Refused):
        cap.check({"room": room, "token": tok})
    _, good = cr.new_call()
    with pytest.raises(cap.Refused):        # the token's room must be the room the server said
        cap.check({"room": good, "token": tok})


def test_capture_opens_joins_and_ends_through_the_server(vz):
    v, _, mp = vz
    async def f(c, fake):
        cfg = {"url": str(c.make_url("")).rstrip("/"), "write": H["X-Eagle-Live-Write"], "livekit_url": ""}
        loop = asyncio.get_running_loop()
        g = await loop.run_in_executor(None, cap.open_call, cfg, "Ann")
        j = await loop.run_in_executor(None, cap.join_call, cfg, g["call_id"])
        await loop.run_in_executor(None, cap.end_call, cfg, g["call_id"])
        try:
            await loop.run_in_executor(None, cap.join_call, cfg, g["call_id"])
            gone = False
        except cap.Refused:
            gone = True
        cfg2 = {**cfg, "livekit_url": "ws://127.0.0.1:9999"}
        g2 = await loop.run_in_executor(None, cap.open_call, cfg2, "B")
        return g, j, gone, g2, fake
    g, j, gone, g2, fake = run_lk(v, mp, f)
    assert cr.ROOM_RE.match(g["room"]) and g["room"] == j["room"] and verify(g["token"])["video"]["canPublish"]
    assert gone and ("DeleteRoom", g["room"]) in fake.calls
    assert g2["url"] == "ws://127.0.0.1:9999" and g2["room"] != g["room"]


def test_capture_says_local_mode_has_no_room(vz):
    v, *_ = vz
    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            cfg = {"url": str(c.make_url("")).rstrip("/"), "write": H["X-Eagle-Live-Write"], "livekit_url": ""}
            try:
                await asyncio.get_running_loop().run_in_executor(None, cap.open_call, cfg, "")
            except cap.Refused as e:
                return str(e)
    assert "'local'" in asyncio.run(go())
