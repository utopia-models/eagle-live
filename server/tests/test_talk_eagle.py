"""TALK TO EAGLE: /voice/talk is only the mode switch of room eagle (eagle-mode-proxy), with the read-back, the AI-interview policy and the enforcement tick."""
import asyncio, datetime as dt, json, sys
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_calls import load, run  # noqa: E402


@pytest.fixture
def vz(tmp_path, monkeypatch):
    v = load(tmp_path, monkeypatch)
    import talk_eagle
    talk_eagle.STATE.update(venue="", since=None, forced="", refused="", prev_mode=None)   # module state: every test starts clean
    return v, tmp_path, monkeypatch


def proxy_app(state):
    async def get(_):
        return web.json_response({"ok": True, "mode": state["mode"], "label": state["mode"].title()})

    async def post(req):
        m = (await req.json()).get("mode")
        if m not in ("idle", "conversation", "recording"):
            return web.json_response({"ok": False, "error": "bad mode"}, status=400)
        if not state.get("stuck"):
            state["mode"] = m
        return web.json_response({"ok": state["mode"] == m, "mode": state["mode"]})
    a = web.Application(); a.router.add_get("/mode", get); a.router.add_post("/mode", post)
    return a


def with_proxy(v, mp, fn, state=None):
    state = state if state is not None else {"mode": "idle"}

    async def go():
        px = TestServer(proxy_app(state)); await px.start_server()
        mp.setenv("VIZIER_EAGLE_MODE_URL", f"http://127.0.0.1:{px.port}/mode")
        try:
            async with TestClient(TestServer(v.make_app())) as c:
                return await fn(c, state)
        finally:
            await px.close()
    return asyncio.run(go())


def interview_now(tmp, mp, on=True):
    import practice_live
    now = dt.datetime.now(dt.timezone.utc)
    s, e = (-5, 30) if on else (-120, -60)
    (tmp / "ev.json").write_text(json.dumps([{"summary": "AI interview: micro1", "start": (now + dt.timedelta(minutes=s)).isoformat(),
                                              "end": (now + dt.timedelta(minutes=e)).isoformat(), "all_day": False, "status": "confirmed"}]))
    mp.setenv("VIZIER_CAL_EVENTS_FILE", str(tmp / "ev.json"))
    practice_live._CAL.update(t=0, events=None, ok_t=0.0)


def test_on_off_reads_back_and_sets_the_brief(vz):
    v, tmp, mp = vz

    async def f(c, st):
        a = await c.post("/voice/talk", json={"on": True, "venue": "alignerr"}); ja = await a.json()
        g = await (await c.get("/voice/talk")).json()
        cs = await (await c.get("/calls/state")).json()
        b = await c.post("/voice/talk", json={"on": False}); jb = await b.json()
        cs2 = await (await c.get("/calls/state")).json()
        return a.status, ja, g, cs, b.status, jb, cs2, st["mode"]
    sa, ja, g, cs, sb, jb, cs2, final = with_proxy(v, mp, f)
    assert sa == 200 and ja["state"] == "live" and ja["venue"] == "alignerr" and g["state"] == "live" and g["mode"] == "conversation"
    assert cs["mode"] == "practice" and "Mock interview" in cs["brief"] and "Model answer" in cs["brief"]
    assert sb == 200 and jb["state"] == "off" and final == "idle" and cs2["mode"] == "copilot"


def test_state_is_the_proxys_read_back_not_a_local_flag(vz):
    v, tmp, mp = vz

    async def f(c, st):
        await c.post("/voice/talk", json={"on": True, "venue": "alignerr"})
        st["mode"] = "idle"   # the tray icon switched it off
        return await (await c.get("/voice/talk")).json()
    assert with_proxy(v, mp, f)["state"] == "off"


def test_refused_during_an_ai_interview_and_nothing_switches(vz):
    v, tmp, mp = vz
    interview_now(tmp, mp)

    async def f(c, st):
        import talk_eagle
        a = await c.post("/voice/talk", json={"on": True, "venue": "alignerr"})
        ja = await a.json()
        shown = await (await c.get("/voice/talk")).json()      # the refusal stays visible to the app
        interview_now(tmp, mp, on=False)
        await talk_eagle.tick_once()                           # the slot is over: available again
        after = await (await c.get("/voice/talk")).json()
        return a.status, ja, st["mode"], (await (await c.get("/calls/state")).json())["mode"], shown, after
    s, j, mode, cm, shown, after = with_proxy(v, mp, f)
    assert s == 409 and j["state"] == "refused" and "AI interview: micro1" in j["refused"] and "AI interview: micro1" in j["error"] and mode == "idle" and cm == "copilot"
    assert shown["state"] == "refused" and after["state"] == "off"


def test_the_tick_forces_idle_when_an_interview_slot_starts_while_live(vz):
    v, tmp, mp = vz
    interview_now(tmp, mp, on=False)

    async def f(c, st):
        await c.post("/voice/talk", json={"on": True, "venue": "alignerr"})
        import talk_eagle
        quiet = await talk_eagle.tick_once()        # no interview yet: stays live
        live = st["mode"]
        interview_now(tmp, mp, on=True)
        why = await talk_eagle.tick_once()
        g = await (await c.get("/voice/talk")).json()
        return quiet, live, why, st["mode"], g, (await (await c.get("/calls/state")).json())["mode"]
    quiet, live, why, after, g, cm = with_proxy(v, mp, f)
    assert quiet is None and live == "conversation" and "AI interview: micro1" in why and after == "idle" and g["state"] == "off" and "AI interview" in g["forced"] and cm == "copilot"


def test_unknown_venue_and_unreachable_or_stuck_switch(vz):
    v, tmp, mp = vz

    async def f(c, st):
        a = await c.post("/voice/talk", json={"on": True, "venue": "nope"})
        st["stuck"] = True
        b = await c.post("/voice/talk", json={"on": True, "venue": "alignerr"})
        return a.status, b.status, (await b.json())["ok"]
    assert with_proxy(v, mp, f) == (404, 502, False)

    async def g(c):
        mp.setenv("VIZIER_EAGLE_MODE_URL", "http://127.0.0.1:9/mode")
        r = await c.get("/voice/talk")
        return (await r.json())["state"]
    assert run(v, g) == "unknown"


def test_listen_only_is_a_mode_with_tylers_names(vz):
    """Idle / Listen only / Live are the three names; Listen only (recording) captures the mic too, so the policy and the tick cover it."""
    v, tmp, mp = vz
    import talk_eagle
    assert talk_eagle.NAMES == {"idle": "Idle", "recording": "Listen only", "conversation": "Live"}

    async def f(c, st):
        a = await (await c.post("/voice/talk", json={"mode": "recording", "venue": "alignerr"})).json()
        g = await (await c.get("/voice/talk")).json()
        bad = await c.post("/voice/talk", json={"mode": "karaoke"})
        live = await (await c.post("/voice/talk", json={"mode": "conversation", "venue": "alignerr"})).json()
        cs = (await (await c.get("/calls/state")).json())["mode"]
        off = await (await c.post("/voice/talk", json={"mode": "idle"})).json()
        cs2 = (await (await c.get("/calls/state")).json())["mode"]
        return a, g, bad.status, live, cs, off, cs2, st["mode"]
    a, g, bad, live, cs, off, cs2, final = with_proxy(v, mp, f)
    assert a["state"] == "listen" and a["name"] == "Listen only" and g["state"] == "listen" and g["mode"] == "recording"
    assert bad == 400 and live["state"] == "live" and live["name"] == "Live" and cs == "practice"
    assert off["state"] == "off" and off["name"] == "Idle" and final == "idle" and cs2 == "copilot"


def test_listen_only_is_refused_and_forced_idle_during_an_interview(vz):
    v, tmp, mp = vz
    interview_now(tmp, mp, on=True)

    async def f(c, st):
        a = await c.post("/voice/talk", json={"mode": "recording"})
        st["mode"] = "recording"       # the tray put it there anyway
        import talk_eagle
        why = await talk_eagle.tick_once()
        return a.status, why, st["mode"]
    s, why, mode = with_proxy(v, mp, f)
    assert s == 409 and "AI interview: micro1" in why and mode == "idle"


def test_every_switch_is_logged_with_its_caller_and_the_slot_math_has_no_lead(vz):
    """A flip must be traceable (who asked), and an event at 14:00-14:40 does not block at 13:13 (no lead margin, UTC-safe)."""
    v, tmp, mp = vz
    import practice_live
    now = dt.datetime(2026, 12, 10, 11, 13, tzinfo=dt.timezone.utc)   # 13:13 Cairo
    ev = [{"summary": "AI interview: micro1", "start": "2026-12-10T14:00:00+02:00", "end": "2026-12-10T14:40:00+02:00", "all_day": False, "status": "confirmed"}]
    assert practice_live.match_interview(ev, now) is None
    assert practice_live.match_interview(ev, dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.timezone.utc)) is not None   # 14:00 Cairo = 12:00Z

    async def f(c, st):
        await c.post("/voice/talk", json={"mode": "conversation"}, headers={"User-Agent": "prep-test"})
        await c.post("/voice/talk", json={"mode": "idle"})
    with_proxy(v, mp, f)
    lines = [json.loads(x) for x in (v.LOG).read_text().splitlines() if '"voice_talk"' in x]
    assert [x["want"] for x in lines] == ["conversation", "idle"] and lines[0]["ua"] == "prep-test" and lines[0]["ip"]
