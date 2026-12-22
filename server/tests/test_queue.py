"""The script queue: scripts are loaded ahead of time, "next" shows the next one at once, and the item on screen is what a
recorder reads when a recording starts."""
import asyncio, importlib, os, sys, time
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

W = {"X-Eagle-Live-Write": "s3cret"}


@pytest.fixture
def vz(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    (tmp_path / "secret").write_text("s3cret\n")
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("EAGLE_LIVE_SPEAKER_SCRIPT", str(tmp_path / "speaker-script.md"))
    monkeypatch.setenv("EAGLE_LIVE_WRITE_SECRET_FILE", str(tmp_path / "secret"))
    import eagle_live
    return importlib.reload(eagle_live), tmp_path


def script(n, extra=""):
    return f"# Speaker script: job {n}\n## [Reader] Intro\nhello {n}\nsecond line {n}{extra}\n"


def items(*ns):
    return [{"id": f"job-{n}", "title": f"Job {n}", "text": script(n), "meta": {"frame": "face_only"}} for n in ns]


def run(v, fn):
    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            return await fn(c)
    return asyncio.run(go())


async def put(c, its, **kw):
    r = await c.post("/queue", json={"items": its, "source": "t", **kw}, headers=W)
    assert r.status == 200, await r.text()
    return await r.json()


async def go(c, **b):
    r = await c.post("/queue/go", json=b or {"step": 1})
    return r.status, await r.json()


def test_loading_needs_the_write_secret_and_a_spoken_script(vz):
    v, _ = vz
    async def f(c):
        assert (await c.post("/queue", json={"items": items(1)})).status == 403
        assert (await c.post("/queue", json={"items": [{"id": "x", "text": "no sections"}]}, headers=W)).status == 400
        assert (await c.post("/queue", json={"items": [{"id": "bad id", "text": script(1)}]}, headers=W)).status == 400
        assert (await c.post("/queue", json={"items": items(1, 1)}, headers=W)).status == 400
        assert (await (await c.get("/queue")).json())["count"] == 0
    run(v, f)


def test_loading_never_changes_the_screen_and_next_shows_each_in_order(vz):
    v, tmp = vz
    (tmp / "speaker-script.md").write_text(script("posted"))
    async def f(c):
        head = await put(c, items(1, 2, 3))
        assert head["count"] == 3 and head["showing"] is None and "posted" in (tmp / "speaker-script.md").read_text()
        for n in (1, 2, 3):
            t0 = time.perf_counter()
            status, j = await go(c)
            assert status == 200 and time.perf_counter() - t0 < 1.0
            assert j["showing"]["id"] == f"job-{n}" and j["pos"] == n - 1 and j["showing"]["meta"] == {"frame": "face_only"}
            assert j["speaker"]["sections"][0]["lines"][0]["text"] == f"hello {n}" and j["speaker"]["job"] == f"Job {n}"
            sp = await (await c.get("/speaker-script")).json()
            assert sp["queue"] == {"id": f"job-{n}", "pos": n - 1, "count": 3}
            st = await (await c.get("/state")).json()
            assert st["current_line_index"] == 0 and st["current_line_text"] == f"hello {n}"
        assert (await go(c, step=-1))[1]["showing"]["id"] == "job-2"
        assert (await go(c, id="job-1"))[1]["showing"]["id"] == "job-1"
        j = await go(c, step=-1)
        assert j[0] == 404      # R5: no wrap; Left from the first has nothing before it
        assert (await go(c, id="nope"))[0] == 404
    run(v, f)


def test_a_script_posted_over_the_queue_is_not_attributed_to_the_item(vz):
    v, _ = vz
    async def f(c):
        await put(c, items(1))
        await go(c)
        assert (await c.post("/speaker-script", data=script("other"), headers=W)).status == 200
        head = await (await c.get("/queue")).json()
        assert head["current"] == "job-1" and head["showing"] is None
        assert (await (await c.get("/speaker-script")).json())["queue"] is None
        await put(c, items(1, 2))
        assert (await c.post("/speaker-script", data=script(2), headers=W)).status == 200   # a queued text posted directly
        head = await (await c.get("/queue")).json()
        assert head["showing"]["id"] == "job-2" and head["pos"] == 1 and head["current"] == "job-1"
    run(v, f)


def test_recorded_keeps_its_place_next_skips_nothing_and_survives_restart(vz):
    """Tyler 12-07 "keep numbers": a recorded or redo script keeps its place; Next/Previous step through every script in entry order."""
    v, _ = vz
    async def f(c):
        await put(c, items(1, 2, 3, 4))
        await go(c)
        await c.post("/queue/mark", json={"id": "job-1", "state": "recorded"})
        await c.post("/queue/mark", json={"id": "job-2", "state": "recorded"})
        assert (await go(c))[1]["showing"]["id"] == "job-2"          # Next skips nothing: a recorded script is still in the list
        r = await (await c.post("/queue/mark", json={"id": "job-1", "state": "redo"})).json()
        assert [i["id"] for i in r["items"]] == ["job-1", "job-2", "job-3", "job-4"]   # recording and redo never re-sort
        assert (await go(c))[1]["showing"]["id"] == "job-3"
        assert (await go(c))[1]["showing"]["id"] == "job-4"
        assert (await go(c))[0] == 404                                    # past the end: nothing left, no wrap
        assert (await c.post("/queue/mark", json={"id": "job-1", "state": "gone"})).status == 400
    run(v, f)
    async def again(c):
        head = await (await c.get("/queue")).json()
        assert head["count"] == 4 and head["current"] == "job-4" and head["showing"]["id"] == "job-4"   # the last step is kept across a restart
    run(importlib.reload(v), again)


def test_replace_syncs_one_source_and_keeps_the_screen(vz):
    v, tmp = vz
    async def f(c):
        await put(c, items(1, 2))
        await c.post("/queue", json={"items": [{"id": "other", "text": script("o")}], "source": "o"}, headers=W)
        await go(c)
        await c.post("/queue/mark", json={"id": "job-1", "state": "recorded"})
        head = await put(c, items(3), replace=True)   # job-1 is on screen: kept; job-2 expired: dropped
        assert [i["id"] for i in head["items"]] == ["job-1", "other", "job-3"] and head["showing"]["id"] == "job-1"
        seq = head["seq"]
        assert (await put(c, items(3), replace=True))["seq"] == seq          # nothing changed: no new seq
        changed = [{**items(1)[0], "text": script(1, " rewritten")}]
        head = await put(c, changed)
        assert head["showing"] is None and next(i for i in head["items"] if i["id"] == "job-1")["state"] == "ready"   # new text: unread, the screen keeps the old
        assert "rewritten" not in (tmp / "speaker-script.md").read_text()
        assert (await go(c, id="job-1"))[1]["showing"]["id"] == "job-1"
    run(v, f)


def test_a_script_with_no_spoken_line_is_refused_and_never_counts_ready(vz):
    v, _ = vz

    async def f(c):
        await put(c, items(1, 2))
        r = await c.post("/queue", json={"items": [{"id": "empty", "text": "# t\n## [Reader] Intro\n\n## [Reader] Next\n"}], "source": "t"}, headers=W)
        assert r.status == 400
        q = await (await c.get("/queue")).json()
        assert q["ready"] == 2 and q["count"] == 2
        # a legacy empty item already stored is not counted ready and Next skips it
        d = v.queue_load()
        d["items"].insert(1, {"id": "legacy", "title": "x", "text": "## [Reader] Intro\n", "meta": {}, "source": "t", "state": "ready"})
        v.queue_save(d)
        q = await (await c.get("/queue")).json()
        assert q["count"] == 3 and q["ready"] == 2
        st, a = await go(c, id="job-1")
        st, b = await go(c, step=1)
        assert b["showing"]["id"] == "job-2"
    run(v, f)


def test_a_redo_keeps_one_line_on_the_script_until_it_is_recorded(vz):
    v, _ = vz
    async def f(c):
        await put(c, items(1, 2, 3))
        await go(c)
        await c.post("/queue/mark", json={"id": "job-3", "state": "recorded"})
        r = await (await c.post("/queue/mark", json={"id": "job-3", "state": "redo", "reason": "Redo: line 2\n wasn't heard."})).json()
        assert [i["id"] for i in r["items"]] == ["job-1", "job-2", "job-3"]          # a fail goes to the tail
        assert r["items"][2]["redo"] == "Redo: line 2 wasn't heard." and r["items"][2]["state"] == "redo"
        again = await put(c, items(1, 2, 3), replace=True)                           # the 30 s feed reload keeps the line
        assert next(i for i in again["items"] if i["id"] == "job-3")["redo"] == "Redo: line 2 wasn't heard."
        await go(c, id="job-3")
        assert (await (await c.get("/speaker-script")).json())["redo"] == "Redo: line 2 wasn't heard."
        r = await (await c.post("/queue/mark", json={"id": "job-3", "state": "recorded"})).json()
        assert "redo" not in next(i for i in r["items"] if i["id"] == "job-3")
        assert (await (await c.get("/speaker-script")).json())["redo"] == ""


def test_a_held_script_is_not_ready_even_while_on_screen_and_comes_back_when_complete(vz):
    v, _ = vz
    async def f(c):
        await put(c, items(1, 2), replace=True)
        await go(c, id="job-1")
        q = await put(c, items(2), replace=True, held={"job-1": "table not ok"})
        row = next(r for r in q["items"] if r["id"] == "job-1")          # on screen, so never yanked, but not counted
        assert row["state"] == "held" and row["meta"]["held"] == "table not ok" and q["ready"] == 1
        assert (await go(c))[1]["showing"]["id"] == "job-2" and (await go(c, id="job-1"))[1]["showing"]["id"] == "job-1"    # an id reaches a held script too (it shows HELD in the label)
        q = await put(c, items(1, 2), replace=True, held={})
        assert next(r for r in q["items"] if r["id"] == "job-1")["state"] == "ready" and q["ready"] == 2
    run(v, f)


def test_the_take_record_is_shown_as_sent_and_stays_with_its_script(vz):
    v, _ = vz
    shown = {"take_id": "take-20261127T095216-abc", "job": "1452", "state": "ready", "verdict": "matched", "why": ""}
    async def f(c):
        await put(c, items(1, 2))
        await go(c, id="job-1")
        r = await (await c.post("/queue/mark", json={"id": "job-1", "state": "recorded", "take": {**shown, "extra": "x"}})).json()
        j1 = lambda r: next(i for i in r["items"] if i["id"] == "job-1")
        assert j1(r)["take"] == shown and j1(r)["state"] == "recorded"
        assert (await (await c.get("/speaker-script")).json())["take"] == shown
        # the same state with a newer record still lands, a reload keeps it, and a mark that says nothing about takes leaves it
        later = {**shown, "state": "building"}
        await c.post("/queue/mark", json={"id": "job-1", "state": "recorded", "take": later})
        await put(c, items(1, 2))
        r = await (await c.post("/queue/mark", json={"id": "job-1", "state": "recorded"})).json()
        assert next(i for i in r["items"] if i["id"] == "job-1")["take"] == later
        r = await (await c.post("/queue/mark", json={"id": "job-1", "state": "ready", "take": None})).json()
        assert "take" not in next(i for i in r["items"] if i["id"] == "job-1") and (await (await c.get("/speaker-script")).json())["take"] is None
        texts = {i["id"]: i for i in (await (await c.get("/queue?texts=1")).json())["items"]}
        assert texts["job-2"]["text"] == script(2) and "text" not in {i["id"]: i for i in (await (await c.get("/queue")).json())["items"]}["job-2"]
    run(v, f)


# Tyler 12-04 cards: queue item schema v1, single-script (pin) mode, and /queue/clear.
def vsl(n, **meta):
    return {"id": f"upwork:j{n}", "title": "(Senior) AI Engineer | Full-Time | Claude Code", "text": script(n),
            "meta": {"type": "Upwork Full VSL", "label": "Upwork one-shot", **meta}}


def test_schema_rejects_a_label_that_repeats_the_title(vz):
    v, _ = vz
    async def f(c):
        dup = vsl(1, schema=1, label="Upwork one-shot · (Senior) AI Engineer | Full-Time | Claude Code")
        r = await c.post("/queue", json={"items": [dup], "source": "t"}, headers=W)
        assert r.status == 400 and "repeats the job title" in (await r.json())["error"]
        ok = vsl(2, schema=1, bar="#3226 · (Senior) AI Engineer | Full-Time | Claude Code")
        assert (await c.post("/queue", json={"items": [ok], "source": "t"}, headers=W)).status == 200
        same = vsl(3, schema=1, label="#3226 · x", bar="#3226 · x")
        assert (await c.post("/queue", json={"items": [same], "source": "t"}, headers=W)).status == 400
    run(v, f)


def test_schema_only_warns_for_a_producer_that_has_not_opted_in(vz):
    v, _ = vz
    async def f(c):
        dup = vsl(1, label="Upwork one-shot · (Senior) AI Engineer | Full-Time | Claude Code")
        assert (await c.post("/queue", json={"items": [dup], "source": "t"}, headers=W)).status == 200
    run(v, f)


def test_pin_is_single_script_mode_and_clear_keeps_the_one_on_screen(vz):
    v, _ = vz
    async def f(c):
        await put(c, items(1, 2, 3))
        r = await c.post("/queue/pin", json={"id": "job-2"}, headers=W)
        assert r.status == 200
        q = await (await c.get("/queue")).json()
        assert q["pin"] == "job-2" and q["current"] == "job-2" and [i["id"] for i in q["items"]] == ["job-2"]
        r = await c.post("/queue", json={"items": items(4), "source": "t"}, headers=W)   # a feed adds another script: refused
        assert r.status == 409 and "pinned" in (await r.json())["error"]
        assert (await go(c, id="job-9"))[0] == 409
        assert (await c.post("/queue", json={"items": items(2), "source": "t"}, headers=W)).status == 200   # the pinned id itself may update
        assert (await c.post("/queue/pin", json={"id": None}, headers=W)).status == 200
        await put(c, items(5))
        r = await c.post("/queue/clear", headers=W)
        assert [i["id"] for i in (await r.json())["items"]] == ["job-2"]
        assert (await c.post("/queue/pin", json={"id": "job-2"})).status == 403
    run(v, f)


def test_lite_queue_drops_rows_gzips_and_health_advertises_it(vz):
    """Lossy-link fix: ?lite=1 and {"lite": true} drop `items`; gzip when accepted; /health caps lists queue-lite (the app asks for lite only then)."""
    v, _ = vz

    async def go(c):
        await c.post("/queue", json={"items": items(1, 2, 3)}, headers=W)
        full = await (await c.get("/queue")).json()
        lite = await c.get("/queue?lite=1", headers={"Accept-Encoding": "gzip"})
        gj = await (await c.post("/queue/go", json={"step": 1, "lite": True}, headers=W)).json()
        hj = await (await c.get("/health")).json()
        return full, lite.headers.get("Content-Encoding"), await lite.json(), gj, hj

    full, enc, lj, gj, hj = run(v, go)
    assert len(full["items"]) == 3 and "items" not in lj and enc == "gzip"
    assert "items" not in gj and gj["speaker"] and gj["count"] == 3 and "queue-lite" in hj["caps"]


def test_any_agent_moves_past_a_pin_with_force_and_pins_expire(vz):
    """Spec 002 (Tyler 12-22: Eagle and Thoth have full access): a write with force:true replaces a pin, a pin expires after
    PIN_TTL_S, a force without the write secret changes nothing, and every queue write logs its agent (X-Eagle-Live-Agent)."""
    import json as _j
    v, _ = vz
    A = {**W, "X-Eagle-Live-Agent": "kimi"}

    async def f(c):
        await put(c, items(1, 2, 3))
        assert (await c.post("/queue/pin", json={"id": "job-2"}, headers=W)).status == 200
        assert (await c.post("/queue", json={"items": items(4), "source": "t"}, headers=A)).status == 409
        assert (await c.post("/queue/go", json={"id": "job-2", "force": True})).status in (200, 409)   # no secret: force ignored
        assert (await c.post("/queue", json={"items": items(4), "source": "t", "force": True}, headers=A)).status == 200
        q = await (await c.get("/queue")).json()
        assert q["pin"] is None and "job-4" in [i["id"] for i in q["items"]]
        assert (await c.post("/queue/pin", json={"id": "job-4"}, headers=W)).status == 200
        r = await c.post("/queue/go", json={"step": 1, "force": True}, headers=A)                        # go with force too
        assert r.status != 409 and (await (await c.get("/queue")).json())["pin"] is None
        assert (await c.post("/queue/pin", json={"id": "job-4"}, headers=W)).status == 200
        qq = v.queue_load()
        qq["pin_at"] = time.time() - v.PIN_TTL_S - 1                                                     # an old pin expires
        v.queue_save(qq)
        assert (await c.post("/queue", json={"items": items(5), "source": "t"}, headers=A)).status == 200
    run(v, f)
    ev = [_j.loads(l) for l in v.LOG.read_text().splitlines() if l.strip()]
    assert any(e.get("ev") == "queue_write" and e.get("agent") == "kimi" for e in ev)
