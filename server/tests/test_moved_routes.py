"""Eagle Live does calls only (fleet#18802 phase B, R4-R7): the prompter moved to Universe.

Every old video/prompter route answers 410 {"moved_to": "universe"} on every method and logs the stray caller (route, peer,
user agent), the way refuse_no_call does. A call still opens, gets cards and closes. With the shared write secret dropped
from the unit, only a per-user token (the `calls` token) writes. No file under EAGLE_LIVE_DATA is removed.
"""
import asyncio, importlib, json, os, sys
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
OLD_SECRET = "the-old-shared-secret"
UA = "stray-caller/1.0"

MOVED = [
    ("POST", "/script"),
    ("GET", "/prompter"),
    ("GET", "/prompter/scripts"),
    ("GET", "/prompter/context"),
    ("POST", "/prompter/note"),
    ("POST", "/prompter/position"),
    ("POST", "/prompter/goto"),
    ("POST", "/prompter/record"),
    ("POST", "/prompter/key"),
    ("GET", "/speaker-script"),
    ("POST", "/speaker-script"),
    ("POST", "/speaker-script/undo"),
    ("GET", "/queue"),
    ("POST", "/queue"),
    ("DELETE", "/queue"),
    ("POST", "/queue/go"),
    ("POST", "/queue/mark"),
    ("GET", "/queue/item-context"),
    ("GET", "/queue/video"),
    ("POST", "/take/arm"),
    ("POST", "/take/start"),
    ("POST", "/take/stop"),
    ("GET", "/take/row_times"),
    ("GET", "/vsl"),
    ("POST", "/vsl"),
    ("GET", "/handoff"),
    ("POST", "/handoff"),
    ("POST", "/approve"),
    ("GET", "/approval"),
    ("GET", "/qc"),
    ("GET", "/beacon"),
    ("POST", "/beacon"),
    ("GET", "/cursor"),
    ("GET", "/events"),
    ("GET", "/api/eagle-live/queue"),
    ("GET", "/api/eagle-live/queue/status"),
    ("GET", "/api/eagle-live/queue/thumb"),
    ("POST", "/api/eagle-live/sync"),
    ("GET", "/api/eagle-live/take-log"),
]


def load(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path / "data"))   # EAGLE_LIVE_WRITE_SECRET_FILE stays unset (R6)
    import auth
    importlib.reload(auth)
    import eagle_live
    return importlib.reload(eagle_live)


@pytest.fixture
def vz(tmp_path, monkeypatch):
    return load(tmp_path, monkeypatch), tmp_path


def run(v, fn):
    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            return await fn(c)
    return asyncio.run(go())


def events(tmp_path) -> list[dict]:
    p = tmp_path / "data" / "events.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


@pytest.mark.parametrize("method,path", MOVED)
def test_moved_route_answers_410_and_logs_the_caller(vz, method, path):
    v, tmp = vz
    async def f(c):
        r = await c.request(method, path, json={"x": 1} if method != "GET" else None, headers={"User-Agent": UA})
        return r.status, await r.json(), r.headers.get("Cache-Control")
    st, j, cache = run(v, f)
    assert st == 410 and j == {"moved_to": "universe"} and cache == "no-store"   # every stray call reaches the log
    hits = [e for e in events(tmp) if e.get("ev") == "moved_route"]
    assert len(hits) == 1
    assert hits[0]["route"] == path and hits[0]["method"] == method and hits[0]["ua"] == UA and hits[0]["peer"]


def test_a_long_moved_path_is_logged_cut_to_200_chars(vz):
    """The route in the log line is bounded, as the UA is: a stray caller cannot write a long line per request."""
    v, tmp = vz
    path = "/queue/" + "x" * 5000
    async def f(c):
        return (await c.get(path)).status
    assert run(v, f) == 410
    hits = [e for e in events(tmp) if e.get("ev") == "moved_route"]
    assert len(hits) == 1 and hits[0]["route"] == path[:200]


def _calls_token():
    import auth
    token, row = auth.add_token("calls", "write")
    assert row["roles"] == ["write"]
    return token


def test_old_shared_secret_gets_403_and_the_calls_token_200(vz):
    v, tmp = vz
    (tmp / "old-secret").write_text(OLD_SECRET + "\n")   # the file is still on disk; the unit no longer names it
    token = _calls_token()
    async def f(c):
        old = await c.post("/calls/heartbeat", json={"source": "THEM:loop"}, headers={"X-Eagle-Live-Write": OLD_SECRET})
        new = await c.post("/calls/heartbeat", json={"source": "THEM:loop"}, headers={"Authorization": f"Bearer {token}"})
        return old.status, new.status, await new.json()
    old, new, j = run(v, f)
    assert old == 403
    assert new == 200 and j == {"ok": True}


def test_a_call_opens_gets_cards_and_closes_with_the_calls_token(vz):
    v, _ = vz
    H = {"X-Eagle-Live-Write": _calls_token()}
    async def f(c):
        s = await (await c.post("/calls/start", json={"title": "Acme intro"}, headers=H)).json()
        await c.post("/calls/transcript", json={"speaker": "THEM", "text": "what does it cost", "final": True}, headers=H)
        card = await c.post("/calls/card", json={"asked": "price", "say": "it depends on scope", "next": "ask budget"}, headers=H)
        mid = await (await c.get("/calls/state")).json()
        end = await (await c.post("/calls/reset", headers=H)).json()
        after = await (await c.get("/calls/state")).json()
        return s, card.status, mid, end, after
    s, card_st, mid, end, after = run(v, f)
    assert s["active"] is True and card_st == 200
    assert mid["active"] is True and [x["asked"] for x in mid["cards"]] == ["price"]
    assert [x["text"] for x in mid["transcript"]] == ["what does it cost"]
    assert end["active"] is False and after["active"] is False


def test_health_and_state_keep_their_calls_keys_and_drop_the_take(vz):
    v, _ = vz
    async def f(c):
        h = await c.get("/health"); s = await c.get("/state")
        return h.status, await h.json(), s.status, await s.json()
    hs, h, ss, s = run(v, f)
    assert hs == 200 and h["ok"] is True and "call" in h and "ui" in h and "commit" in h
    assert not {"vsl", "recording", "studio", "script"} & set(h)
    assert ss == 200 and s["ok"] is True and "front_tab" in s and "write_enabled" in s and "app_build" in s
    assert not {"clip_banner", "take", "handoff", "speaker_script"} & set(s)


def test_no_data_file_is_removed(vz):
    v, tmp = vz
    data = tmp / "data"
    kept = [data / "queue.json", data / "take_log.jsonl", data / "cursor.jsonl", data / "takes" / "t1.mp4",
            data / "script-history" / "speaker-script" / "old.md", data / "posted-script.md"]
    for p in kept:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("keep me\n")
    async def f(c):
        for method, path in MOVED:
            await c.request(method, path, json={"clear": True} if method != "GET" else None)
    run(v, f)
    assert all(p.read_text() == "keep me\n" for p in kept)
