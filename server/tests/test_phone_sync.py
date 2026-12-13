"""POST /api/eagle-live/sync: the phone's offline outbox (marks and take log) arrives as one idempotent batch (UTO-10212)."""
import importlib, os, sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_queue import W, items, run, vz  # noqa: F401,E402


def seed(c, *ns):
    return c.post("/queue", json={"items": items(*ns)}, headers=W)


def test_sync_marks_and_take_log_are_idempotent(vz):
    v, tmp = vz

    async def go(c):
        await seed(c, 1, 2)
        ops = [{"cid": "a1", "kind": "mark", "id": "job-1", "state": "recorded"},
               {"cid": "a2", "kind": "take_log", "script_id": "job-1", "sha": "abc", "t_start": 1000, "t_stop": 9000},
               {"cid": "a3", "kind": "mark", "id": "gone", "state": "recorded"},
               {"cid": "a4", "kind": "bogus"}]
        r = await (await c.post("/api/eagle-live/sync", json={"device": "pixel-719", "ops": ops})).json()
        assert [x["ok"] for x in r["results"]] == [True, True, False, False]
        r2 = await (await c.post("/api/eagle-live/sync", json={"device": "pixel-719", "ops": ops[:3]})).json()
        assert [x.get("dup") for x in r2["results"]] == [True, True, True]
        q = await (await c.get("/api/eagle-live/queue")).json()
        assert {i["id"]: i["state"] for i in q["items"]}["job-1"] == "recorded"
        rows = (await (await c.get("/api/eagle-live/take-log?since=0")).json())["rows"]
        assert len(rows) == 1 and rows[0]["script_id"] == "job-1" and rows[0]["device"] == "pixel-719"
        h = await (await c.get("/health")).json()
        assert "phone-sync" in h["caps"]
    run(v, go)


def test_take_log_survives_restart_and_bad_input(vz):
    v, tmp = vz

    async def go(c):
        r = await (await c.post("/api/eagle-live/sync", json={"ops": [{"cid": "t1", "kind": "take_log", "script_id": "x", "t_start": 5, "t_stop": 2}]})).json()
        assert r["results"][0]["ok"] is False
        r = await c.post("/api/eagle-live/sync", json={"ops": "no"})
        assert r.status == 400
        await c.post("/api/eagle-live/sync", json={"ops": [{"cid": "t2", "kind": "take_log", "script_id": "x", "t_start": 2, "t_stop": 5}]})
    run(v, go)
    importlib.reload(v)

    async def again(c):
        r = await (await c.post("/api/eagle-live/sync", json={"ops": [{"cid": "t2", "kind": "take_log", "script_id": "x", "t_start": 2, "t_stop": 5}]})).json()
        assert r["results"][0]["dup"] is True
    run(v, again)
