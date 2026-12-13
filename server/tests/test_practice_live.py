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
            assert q["story"] in ids and q["source"] and q["answer_points"], (f.name, q["id"])
            assert str(q.get("url", "https://")).startswith("https://"), (f.name, q["id"], "a source url is a web link or absent")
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
    mp.setenv("EAGLE_LIVE_CAL_EVENTS_FILE", str(tmp / "ev.json"))
    import practice_live as practice
    practice._CAL.update(t=0, events=None, ok_t=0.0)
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
    (tmp / "ev.json").write_text(json.dumps(ev)); practice._CAL.update(t=0, events=None, ok_t=0.0)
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
    import time
    import practice_live as pl
    calls = {"n": 0}
    async def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            return []
        raise TimeoutError("busy box")
    mp.setattr(pl, "_read_events", flaky)
    mp.setenv("EAGLE_LIVE_CAL_CMD", "x")
    pl._CAL.update(t=0, events=None, ok_t=0.0, busy=False)
    async def go():
        assert await pl.capture_block() is None            # first read is awaited
        pl._CAL["t"] = 0                                   # stale: answered from the last read, refreshed in the background
        assert await pl.capture_block() is None
        await asyncio.sleep(0.1)                           # the refresh timed out: the last good read stands
        assert await pl.capture_block() is None
        pl._CAL.update(t=0, ok_t=time.time() - 1000)       # no good read in 15 min
        await pl.capture_block(); await asyncio.sleep(0.1)
        assert "calendar unreadable" in await pl.capture_block()
    asyncio.run(go())


def test_every_pack_has_story_cards_for_its_stories_and_no_local_sources():
    for f in (Path(__file__).resolve().parents[1] / "prep").glob("*.json"):
        d = json.loads(f.read_text())
        assert {c["id"] for c in d["cards"]} == {s["id"] for s in d["stories"]}, f.name
        for c in d["cards"]:
            assert c["hook"] and c["number"] and c["outcome"] and len(c["hook"].split()) <= 4, (f.name, c["id"])
            assert "placeholder" not in json.dumps(c).lower()
        assert all(u.startswith("https://") for u in d["sources"]), f.name
        assert all(q["story"] in {c["id"] for c in d["cards"]} for q in d["questions"])
    assert "the moment the database is actually down" in json.loads((Path(__file__).resolve().parents[1] / "prep" / "mercor.json").read_text())["cards"][1]["outcome"]


def test_every_pack_has_process_themes_covering_questions_and_sourced_claims():
    for f in (Path(__file__).resolve().parents[1] / "prep").glob("*.json"):
        d = json.loads(f.read_text())
        pr = d["process"]
        ids = {q["id"] for q in d["questions"]}
        assert {i for t in pr["themes"] for i in t["questions"]} == ids, f.name
        assert all(q.get("theme") in {t["name"] for t in pr["themes"]} for q in d["questions"]), f.name
        for row in pr["tests"]:
            assert row["text"] and row["source"].startswith("https://"), (f.name, row)
        assert pr["tests"] and "dont_say" not in pr, f.name


def test_prep_next_reads_the_calendar_honestly(vz):
    v, tmp, mp = vz
    import practice_live as pl
    pl._CAL.update(t=0, events=None, ok_t=0.0)
    now = dt.datetime.now(dt.timezone.utc)
    ev = [{"summary": "Lunch", "start": (now + dt.timedelta(hours=1)).isoformat(), "end": (now + dt.timedelta(hours=2)).isoformat()},
          {"summary": "AI interview: Terac", "start": (now + dt.timedelta(hours=5)).isoformat(), "end": (now + dt.timedelta(hours=6)).isoformat()},
          {"summary": "AI interview: Mercor", "start": (now + dt.timedelta(hours=3)).isoformat(), "end": (now + dt.timedelta(hours=4)).isoformat()},
          {"summary": "AI interview: old", "start": (now - dt.timedelta(hours=3)).isoformat(), "end": (now - dt.timedelta(hours=2)).isoformat()}]
    (tmp / "ev.json").write_text(json.dumps(ev))
    mp.setenv("EAGLE_LIVE_CAL_EVENTS_FILE", str(tmp / "ev.json"))
    async def f(c):
        return await (await c.get("/prep/next")).json()
    j = run(v, f)
    assert j["calendar"] == "ok" and j["next"]["venue"] == "mercor" and 170 <= j["next"]["minutes_until"] <= 180 and not j["next"]["live"]
    (tmp / "ev.json").write_text("[]")
    assert run(v, f)["next"] is None
    mp.delenv("EAGLE_LIVE_CAL_EVENTS_FILE")
    mp.setenv("EAGLE_LIVE_CAL_CMD", "off"); pl._CAL.update(t=0, events=None, ok_t=0.0)
    j = run(v, f)
    assert j["next"] is None and j["calendar"] == "unreadable"


def test_next_interview_counts_any_interview_or_phone_screen_and_maps_pack_by_company():
    import practice_live as pl
    now = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.timezone.utc)
    h = lambda a, b=None: ((now + dt.timedelta(hours=a)).isoformat(), (now + dt.timedelta(hours=b or a + 1)).isoformat())
    venues = {"mercor": "Mercor", "innovative-solutions": "Innovative Solutions phone screen", "patronus": "Patronus AI"}
    ev = [{"summary": "AI interview: Patronus", "start": h(48)[0], "end": h(48)[1]},
          {"summary": "Interview: Innovative Solutions phone call (Kyle Conte)", "start": h(6)[0], "end": h(7)[1]},
          {"summary": "Innovative Solutions - Phone Screen", "start": h(6)[0], "end": h(7)[1]},
          {"summary": "Lunch", "start": h(1)[0], "end": h(2)[1]}]
    n = pl.next_interview(ev, now, venues)
    assert n["venue"] == "innovative-solutions" and n["minutes_until"] == 360 and not n["live"]
    assert pl.next_interview(ev[2:3], now, venues)["venue"] == "innovative-solutions"
    assert pl.next_interview(ev[:1], now, venues)["venue"] == "patronus"
    assert pl.next_interview(ev[3:], now, venues) is None
    # an interview in progress counts and is live; the capture policy stays AI-only
    live = [{"summary": "Interview: Mercor", "start": h(-1)[0], "end": h(1)[1]}]
    assert pl.next_interview(live, now, venues)["live"] and pl.match_interview(live, now) is None


def test_packless_next_interview_is_requested_once_and_reported(vz):
    v, tmp, mp = vz
    import practice_live as pl
    pl._CAL.update(t=0, events=None, ok_t=0.0)
    now = dt.datetime.now(dt.timezone.utc)
    st, en = (now + dt.timedelta(hours=2)).isoformat(), (now + dt.timedelta(hours=3)).isoformat()
    (tmp / "ev.json").write_text(json.dumps([{"summary": "Interview: Zorblax Corp", "start": st, "end": en}]))
    mp.setenv("EAGLE_LIVE_CAL_EVENTS_FILE", str(tmp / "ev.json"))
    async def f(c):
        a = await (await c.get("/prep/next")).json()
        r1 = await (await c.post("/api/eagle-live/prep/request", json={"summary": "Interview: Zorblax Corp", "start": st, "end": en})).json()
        r2 = await (await c.post("/prep/request", json={"summary": "Interview: Zorblax Corp", "start": st})).json()
        bad = await c.post("/prep/request", json={})
        b = await (await c.get("/prep/next")).json()
        return a, r1, r2, bad.status, b
    a, r1, r2, bad, b = run(v, f)
    assert a["next"]["venue"] is None and a["next"]["requested"] is False
    assert r1["filed"] is True and r2["filed"] is False and r2["requested"] is True and bad == 400
    assert b["next"]["requested"] is True
    rows = [json.loads(l) for l in (pl.DATA / "prep-requests.jsonl").read_text().splitlines()]
    assert len(rows) == 1 and rows[0]["summary"] == "Interview: Zorblax Corp" and rows[0]["for"] == "eagle"


RUN = run


def _mock_start(c, **kw):
    return c.post("/practice/start", json={"venue": "alignerr", "mock": True, **kw})


def test_mock_loop_max_two_followups_then_next_question_then_done(vz):
    v, tmp, mp = vz
    import practice_live as pl, mock_llm
    calls = []
    async def fake(q, story, thread):
        calls.append((q["id"], story and story["id"], [t["role"] for t in thread]))
        return {"action": "CHALLENGE", "text": "Your record says 55 seconds, not 5. Which is it?"}
    mp.setattr(mock_llm, "decide_followup", fake)
    async def f(c):
        s = await (await _mock_start(c, n=2)).json()
        rid, q1 = s["id"], s["asked"]["qid"]
        ans = lambda t, q: c.post(f"/practice/{rid}/answer?q={q}", json={"text": t, "duration_s": 40})
        a1 = await (await ans("It took 5 seconds", q1)).json()
        a2 = await (await ans("we fixed it", q1)).json()
        a3 = await (await ans("we did a thing", q1)).json()   # third answer: the follow-up limit is reached, no model call
        bad = await ans("late", q1)                            # q1 is no longer the one being asked
        q2 = a3["question"]["id"]
        sk = await (await c.post(f"/practice/{rid}/skip")).json()
        run = await (await c.get(f"/calls/practice/{rid}")).json()
        return s, a1, a2, a3, bad.status, sk, run
    s, a1, a2, a3, bad, sk, run = RUN(v, f)
    assert s["mock"] and len(s["questions"]) == 2 and "score" not in json.dumps(a1)
    assert a1["next"] == "followup" and a1["followup_text"].startswith("Your record says") and a2["next"] == "followup"
    assert a3["next"] == "question" and bad == 409 and sk["next"] == "done"
    assert len(calls) == 2 and calls[0][1] == "s1" and calls[1][2] == ["interviewer", "candidate", "interviewer", "candidate"]
    assert run["status"] == "done" and [t["kind"] for t in run["turns"]] == ["question", "followup", "followup"] and run["skipped"]


def test_mock_without_model_falls_back_to_rules_and_says_so(vz):
    v, tmp, mp = vz
    mp.setenv("EAGLE_LIVE_LLM_CMD", "off")
    async def f(c):
        s = await (await _mock_start(c, n=1)).json()
        r1 = await (await c.post(f"/practice/{s['id']}/answer?q={s['asked']['qid']}", json={"text": "I fixed the exporter and it was good", "duration_s": 30})).json()
        run = await (await c.get(f"/calls/practice/{s['id']}")).json()
        return r1, run
    r1, run = RUN(v, f)
    assert r1["via"] == "rules" and r1["next"] == "followup" and "measurable result" in r1["followup_text"]
    assert "EAGLE_LIVE_LLM_CMD" in run["llm_error"]


def test_mock_themes_pick_drill_questions_and_end_closes(vz):
    v, tmp, mp = vz
    async def f(c):
        s = await (await _mock_start(c, themes=["Judging AI output"])).json()
        e = await (await c.post(f"/practice/{s['id']}/end")).json()
        run = await (await c.get(f"/calls/practice/{s['id']}")).json()
        return s, e, run
    s, e, run = RUN(v, f)
    assert 1 <= len(s["questions"]) <= 3 and all(q["theme"] == "Judging AI output" for q in s["questions"])
    assert e["next"] == "done" and run["status"] == "done" and run["ended_early"]


def test_ai_interview_slot_blocks_the_prep_read_routes_too(vz):
    v, tmp, mp = vz
    import practice_live as pl
    now = dt.datetime.now(dt.timezone.utc)
    ev = [{"summary": "AI interview: Mercor", "start": (now - dt.timedelta(minutes=5)).isoformat(), "end": (now + dt.timedelta(minutes=30)).isoformat(), "all_day": False, "status": "confirmed"}]
    (tmp / "ev.json").write_text(json.dumps(ev))
    mp.setenv("EAGLE_LIVE_CAL_EVENTS_FILE", str(tmp / "ev.json"))
    pl._CAL.update(t=0, events=None, ok_t=0.0)
    async def f(c):
        out = []
        for u in ("/prep", "/prep/mercor", "/prep/next", "/api/eagle-live/prep"):
            r = await c.get(u); out.append((r.status, (await r.json()).get("refused")))
        return out
    assert RUN(v, f) == [(409, True)] * 4
    (tmp / "ev.json").write_text("[]")
    pl._CAL.update(t=0, events=None, ok_t=0.0)
    async def g(c):
        return (await c.get("/prep")).status, (await c.get("/prep/mercor")).status
    assert RUN(v, g) == (200, 200)


def test_mock_answer_takes_raw_pcm_and_the_recorders_duration(vz):
    v, tmp, mp = vz
    import practice_live as pl, mock_llm
    seen = {}
    async def fake_stt(f):
        seen["name"] = f.name; return {"text": "I cut the scrape from 55 seconds to 40 ms", "duration": 1.0}
    async def fake(q, story, thread):
        return {"action": "MOVE_ON", "text": ""}
    mp.setattr(pl, "stt", fake_stt); mp.setattr(mock_llm, "decide_followup", fake)
    async def f(c):
        s = await (await _mock_start(c, n=2)).json()
        r = await c.post(f"/practice/{s['id']}/answer?q={s['asked']['qid']}", data=b"\x00\x01" * 16000, headers={"Content-Type": "audio/pcm", "X-Duration": "41.5"})
        return await r.json(), await (await c.get(f"/calls/practice/{s['id']}")).json()
    j, run = RUN(v, f)
    assert j["next"] == "question" and seen["name"].endswith(".pcm") and run["turns"][0]["seconds"] == 41.5


async def _poll_report(c, rid, tries=100):
    for _ in range(tries):
        r = await c.get(f"/practice/{rid}/report")
        j = await r.json()
        if j.get("ready"):
            return j
        await asyncio.sleep(0.05)
    raise AssertionError("report never became ready")


def test_report_scored_once_with_quotes_checked_against_what_he_said(vz):
    v, tmp, mp = vz
    import mock_llm
    prompts = []
    async def fake_ask(prompt, timeout=90):
        prompts.append(prompt)
        crit = {k: {"score": 3, "quote": "I moved it to background polling", "note": "clear"} for k in ("structure", "specificity", "ownership", "relevance", "story_fit")}
        crit["ownership"]["quote"] = "a line he never said"
        return "```json\n" + json.dumps({"verdict": "lean hire", "why": "Concrete.", "criteria": crit, "gaps": [{"theme": "Your role and background", "note": "no number"}, {"theme": "Invented theme", "note": "x"}],
                                          "moments": [{"qid": "q1", "quote": "I moved it to background polling", "fix": "Headline first."}]}) + "\n```"
    async def no_followup(q, story, thread):
        return {"action": "MOVE_ON", "text": ""}
    mp.setattr(mock_llm, "ask", fake_ask); mp.setattr(mock_llm, "decide_followup", no_followup)
    async def f(c):
        s = await (await _mock_start(c, n=1)).json()
        mid = await (await c.get(f"/practice/{s['id']}/report")).json()
        await c.post(f"/practice/{s['id']}/answer?q={s['asked']['qid']}", json={"text": "At Kratos the scrape took 55 seconds. I moved it to background polling and now it takes 40 ms.", "duration_s": 45})
        rep = await _poll_report(c, s["id"])
        lst = await (await c.get("/calls/practice")).json()
        return mid, rep, lst
    mid, rep, lst = RUN(v, f)
    assert mid["ready"] is False and mid["running"]
    r = rep["report"]
    assert r["scored"] and r["verdict"] == "Lean Hire" and len(prompts) == 1   # one scoring call for the whole run
    assert r["criteria"]["structure"]["quote"] == "I moved it to background polling" and r["criteria"]["ownership"]["quote"] == ""   # invented quote dropped
    assert [g["theme"] for g in r["gaps"]] == ["Your role and background"] and r["moments"][0]["fix"]
    assert r["delivery"]["answers"] == 1 and r["delivery"]["in_band"] == 1
    assert lst["runs"][0]["verdict"] == "Lean Hire" and lst["runs"][0]["mock"]


def test_report_without_a_model_says_so_and_keeps_delivery(vz):
    v, tmp, mp = vz
    mp.setenv("EAGLE_LIVE_LLM_CMD", "off")
    async def f(c):
        s = await (await _mock_start(c, n=1)).json()
        await c.post(f"/practice/{s['id']}/answer?q={s['asked']['qid']}", json={"text": "um I fixed it, uh, it was fine", "duration_s": 12})
        await c.post(f"/practice/{s['id']}/end")
        return await _poll_report(c, s["id"])
    rep = RUN(v, f)["report"]
    assert rep["scored"] is False and "not scored" in rep["error"] and "verdict" not in rep and "criteria" not in rep
    assert rep["delivery"]["fillers"]["count"] >= 2 and rep["delivery"]["too_short"] == 1
