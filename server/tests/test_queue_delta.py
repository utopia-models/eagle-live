"""R1/R5 server side: the cursor never invalidates the laptop's copy (ETag = content rev), ?since sends only changed scripts, a fail goes to the tail
and a pass leaves the walk, a quiet /queue/go is a small answer, and POST /prompter/goto is pushed on /feed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_queue import vz, run, put, go, items, script, W  # noqa: F401,E402


def test_a_press_does_not_change_the_etag_and_since_sends_only_what_changed(vz):
    v, _ = vz
    async def f(c):
        await put(c, items(1, 2, 3))
        r = await c.get("/queue?views=1")
        tag, full = r.headers["ETag"], await r.json()
        assert full["full"] and [i["id"] for i in full["items"]] == ["job-1", "job-2", "job-3"] and full["items"][0]["view"]["sections"]
        await go(c, id="job-2")                                    # the cursor moves: same content rev
        assert (await c.get("/queue?views=1", headers={"If-None-Match": tag})).status == 304
        rev = full["rev"]
        await put(c, [{**items(2)[0], "text": script(2, " changed")}])
        d = await (await c.get(f"/queue?views=1&since={rev}")).json()
        assert not d["full"] and [i["id"] for i in d["items"]] == ["job-2"] and d["order"] == ["job-1", "job-2", "job-3"]
        same = await c.get(f"/queue?views=1&since={d['rev']}")
        assert (await c.get(f"/queue?views=1&since={d['rev']}", headers={"If-None-Match": same.headers["ETag"]})).status == 304
        assert (await (await c.get(f"/queue?views=1&since={d['rev'] + 50}")).json())["full"]   # a client ahead of this server starts over
    run(v, f)


def test_posted_order_fail_to_tail_pass_leaves(vz):
    v, _ = vz
    async def f(c):
        its = [{**items(n)[0], "meta": {"posted": f"2026-12-06T0{n}:00:00Z"}} for n in (1, 2, 3)]
        head = await put(c, its)
        assert [i["id"] for i in head["items"]] == ["job-3", "job-2", "job-1"]       # newest posted first
        await c.post("/queue/mark", json={"id": "job-3", "state": "redo", "reason": "x"})
        await c.post("/queue/mark", json={"id": "job-2", "state": "recorded"})
        q = await (await c.get("/queue")).json()
        assert [i["id"] for i in q["items"]] == ["job-1", "job-3", "job-2"]           # active, redo at the tail, passed last
        late = [{**items(4)[0], "meta": {"posted": "2026-12-06T09:00:00Z"}}]
        q = await put(c, late)
        assert [i["id"] for i in q["items"]][:2] == ["job-4", "job-1"]                # a new hunt is the head, ahead of everything
    run(v, f)


def test_quiet_go_is_small_and_goto_is_pushed(vz):
    v, _ = vz
    async def f(c):
        await put(c, items(1, 2))
        r = await c.post("/queue/go", json={"id": "job-2", "cid": "c1", "quiet": True})
        j = await r.json()
        assert j["current"] == "job-2" and "items" not in j and "speaker" not in j
        assert "goto-ws" in (await (await c.get("/health")).json())["caps"]
        ws = await c.ws_connect("/feed")
        await c.post("/prompter/goto", json={"part": 1, "line": 3})
        got = None
        for _ in range(5):
            m = await ws.receive_json(timeout=2)
            if m.get("type") == "goto":
                got = m; break
        assert got and got["line"] == 3
    run(v, f)
