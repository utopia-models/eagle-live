"""PRACTICE: /prep packs, a mock run end to end (score card, written to DATA/practice), and the AI-interview capture policy."""
import asyncio, datetime as dt, json, os, sys
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_calls import load, run, H  # noqa: E402


@pytest.fixture
def vz(tmp_path, monkeypatch):
    v = load(tmp_path, monkeypatch)
    return v, tmp_path, monkeypatch


def test_every_pack_has_ten_questions_with_story_source_and_url():
    for f in (Path(__file__).resolve().parents[1] / "prep").glob("*.json"):
        d = json.loads(f.read_text())
        assert len(d["questions"]) >= 10, f
        ids = {s["id"] for s in d["stories"]}
        for q in d["questions"]:
            assert q["story"] in ids and q["source"] and q["url"] and q["answer_points"], (f.name, q["id"])
    assert {p.stem for p in (Path(__file__).resolve().parents[1] / "prep").glob("*.json")} >= {"alignerr", "terac", "micro1", "mercor", "braintrust"}


def test_prep_routes(vz):
    v, *_ = vz
    async def f(c):
        a = await c.get("/prep/alignerr"); b = await c.get("/prep/nope"); l = await (await c.get("/prep")).json()
        return a.status, await a.json(), b.status, l
    st, j, st2, l = run(v, f)
    assert st == 200 and len(j["questions"]) >= 10 and st2 == 404 and len(l["packs"]) >= 5


def test_mock_run_end_to_end_writes_score_card(vz):
    v, tmp, mp = vz
    from importlib import import_module
    pr = import_module("practice_live")
    async def fake_stt(f):
        return {"text": "At Kratos the scrape was taking 55 seconds. I needed to fix it. I rebuilt the exporter to poll in the background "
                        "and serve a cache, um, so now a scrape takes 40 milliseconds, down from 55 seconds, uh.", "duration": 42.0}
    mp.setattr(pr, "stt", fake_stt)
    async def f(c):
        s = await (await c.post("/practice/start", json={"venue": "alignerr", "n": 3})).json()
        cards = []
        for q in s["questions"]:
            r = await c.post(f"/practice/{s['id']}/answer?q={q['id']}&wait=1", data=b"RIFFxx", headers={"Content-Type": "audio/wav"})
            cards.append(await r.json())
        got = await (await c.get(f"/calls/practice/{s['id']}")).json()
        st = await (await c.get("/calls/state")).json()
        return s, cards, got, st
    s, cards, got, st = run(v, f)
    assert len(s["questions"]) == 3 and all(c["ok"] for c in cards)
    c0 = cards[0]["card"]
    assert c0["length_s"] == 42.0 and c0["fillers"]["count"] == 2 and "result" in c0["star"]["present"] and "action" in c0["star"]["present"]
    assert {"story", "star", "fillers", "length_verdict"} <= set(c0)
    assert got["status"] == "done" and len(got["answers"]) == 3 and (tmp / "data" / "practice" / f"{s['id']}.json").exists()
    assert st["mode"] == "practice"


def test_ai_interview_event_refuses_capture(vz, capsys):
    v, tmp, mp = vz
    now = dt.datetime.now(dt.timezone.utc)
    ev = [{"summary": "AI interview: test", "start": (now - dt.timedelta(minutes=5)).isoformat(), "end": (now + dt.timedelta(minutes=30)).isoformat(),
           "all_day": False, "status": "confirmed"}]
    (tmp / "ev.json").write_text(json.dumps(ev))
    mp.setenv("VIZIER_CAL_EVENTS_FILE", str(tmp / "ev.json"))
    import practice_live as practice
    practice._CAL.update(t=0, events=None)
    async def f(c):
        a = await c.post("/practice/start", json={"venue": "alignerr"})
        b = await c.post("/calls/start", json={"title": "x"}, headers=H)
        d = await c.post("/calls/transcript", json={"text": "hi"}, headers=H)
        return a.status, await a.json(), b.status, d.status
    sa, ja, sb, sd = run(v, f)
    assert sa == 409 and ja["refused"] and "AI interview: test" in ja["error"] and sb == 409 and sd == 409
    assert "refused" in capsys.readouterr().err
    # outside its slot (event over) it is allowed again
    ev[0]["start"], ev[0]["end"] = (now - dt.timedelta(hours=2)).isoformat(), (now - dt.timedelta(hours=1)).isoformat()
    (tmp / "ev.json").write_text(json.dumps(ev)); practice._CAL.update(t=0, events=None)
    async def g(c):
        return (await c.post("/calls/start", json={"title": "x"}, headers=H)).status
    assert run(v, g) == 200


def test_match_interview_ignores_other_titles_and_all_day():
    import practice_live as practice
    now = dt.datetime.now(dt.timezone.utc)
    t = lambda **k: {"start": (now - dt.timedelta(minutes=1)).isoformat(), "end": (now + dt.timedelta(minutes=1)).isoformat(), **k}
    assert practice.match_interview([t(summary="Lunch"), t(summary="AI interview x", all_day=True)], now) is None
    assert practice.match_interview([t(summary="AI interview: Alignerr Zara (camera+mic)")], now)


def test_shipped_packs_listed_by_prep(vz):
    v, *_ = vz
    async def f(c):
        l = await (await c.get("/prep")).json(); a = await (await c.get("/prep/alignerr")).json()
        return l, a
    l, a = run(v, f)
    assert {"alignerr", "terac", "micro1", "mercor", "braintrust"} <= {p["venue"] for p in l["packs"]}
    assert len(a["questions"]) >= 10 and all(q["a"] and q["source"] for q in a["questions"])


def test_audio_answer_is_async_202_then_card_lands_in_the_run(vz):
    v, tmp, mp = vz
    import practice_live as pr
    async def slow_stt(f):
        await asyncio.sleep(0.2)
        return {"text": "I rebuilt it. The result is 40 milliseconds.", "duration": 20.0}
    mp.setattr(pr, "stt", slow_stt)
    async def f(c):
        s = await (await c.post("/practice/start", json={"venue": "alignerr", "n": 1})).json()
        r = await c.post(f"/practice/{s['id']}/answer?q=q1", data=b"x", headers={"Content-Type": "audio/webm"})
        first = (r.status, await r.json())
        for _ in range(50):
            got = await (await c.get(f"/calls/practice/{s['id']}")).json()
            if got["answers"]:
                break
            await asyncio.sleep(0.1)
        return first, got
    (st, j), got = run(v, f)
    assert st == 202 and j["pending"] and got["answers"][0]["length_s"] == 20.0 and got["status"] == "done"


def test_calendar_hiccup_reuses_a_recent_read_but_never_guesses_blind(vz):
    v, tmp, mp = vz
    import practice_live as pl
    calls = {"n": 0}
    async def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            return []
        raise TimeoutError("busy box")
    mp.setattr(pl, "_read_events", flaky)
    mp.setenv("VIZIER_CAL_CMD", "x")
    pl._CAL.update(t=0, events=None, ok_t=0.0)
    assert asyncio.run(pl.capture_block()) is None            # good read
    pl._CAL["t"] = 0                                          # cache expired, the refresh times out: the last good read stands
    assert asyncio.run(pl.capture_block()) is None
    pl._CAL.update(t=0, ok_t=0.0)                             # no good read in 15 min: refuse
    assert "calendar unreadable" in asyncio.run(pl.capture_block())


def test_chunks_are_transcribed_as_they_land_and_the_card_follows_the_last_one(vz):
    v, tmp, mp = vz
    import practice_live as pr
    seen = []
    async def fake_stt(f):
        seen.append(f.name)
        n = int(f.name.split(".")[1])
        return {"text": ["I rebuilt the exporter,", "so now a scrape takes 40 milliseconds."][n], "duration": 5.0 + n}
    mp.setattr(pr, "stt", fake_stt)
    async def f(c):
        s = await (await c.post("/practice/start", json={"venue": "alignerr", "n": 1})).json()
        a = await c.post(f"/practice/{s['id']}/chunk?q=q1&n=1&last=1", data=b"\0\0" * 100)   # the last one may land first
        b = await c.post(f"/practice/{s['id']}/chunk?q=q1&n=0&last=0", data=b"\0\0" * 100)
        for _ in range(50):
            got = await (await c.get(f"/calls/practice/{s['id']}")).json()
            if got["answers"]:
                break
            await asyncio.sleep(0.1)
        return a.status, b.status, got
    sa, sb, got = run(v, f)
    assert sa == sb == 202 and got["answers"][0]["length_s"] == 11.0
    assert got["answers"][0]["transcript"].startswith("I rebuilt the exporter, so now") and got["status"] == "done"


def test_tts_serves_only_pregenerated_audio(vz):
    v, tmp, mp = vz
    async def f(c):
        return (await c.get("/practice/tts?text=never+generated")).status
    assert run(v, f) == 404
