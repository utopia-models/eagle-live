"""Per-script video status and the production timeline: read from the Universe pipeline, never mocked; a stage with no data says "not tracked yet"."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import video_status as V  # noqa: E402
from test_queue import put, run, script, vz  # noqa: F401,E402

ROW = {"id": "universe:a", "video_url": "/api/universe/file/a.mp4", "thumb_url": "/api/universe/thumb/a.jpg", "length_s": 75.7, "verdict": "pass", "score": 9.0, "review_notes": []}
REC = {"take_id": "t1", "item_id": "universe:a", "state": "reviewed", "ended_at": "2026-12-14T15:24:33Z", "stages": {"render": {}}, "qa": "pass", "qa_failed": [],
       "t": {"take_to_tab_s": 300.0, "remote_s": 120.0, "look": "corner-card@1", "engine_diagram": "arch-c4@5", "screen_clips": [{"ref": "x"}]},
       "review": {"verdict": "pass", "score": 9.0, "reasons": []},
       "gate": {"checks": [{"name": "broll_matches_video_type", "ok": True, "detail": "course intro: 4/5 beats with a [show] shot, 1 screen clips rendered"}],
                "findings": [{"n": 1, "t": 2.0, "says": "Hello", "picture": "the app", "matches": True, "why": "same"}]}}
IT = {"id": "universe:a", "state": "recorded", "text": "x"}


def test_the_status_is_the_most_advanced_stage():
    st = lambda it=IT, row=ROW, recs=(REC,), played=None: V.status_of(it, row, list(recs), played)
    assert V.status_of({"id": "n", "state": "ready"}, None, [], None) == "not_recorded"
    assert V.status_of({"id": "n", "state": "recorded"}, None, [], None) == "recorded"
    assert st() == "final"
    assert st(played={"played": True, "at": "z"}) == "shown"
    assert st(it={**IT, "take": {"verdict": "keep"}}) == "kept"
    assert st(it={**IT, "state": "redo"}) == "redo"
    assert st(recs=({**REC, "qa": "held"},)) == "qa_held"
    assert st(row={**ROW, "verdict": "held"}, recs=({**REC, "review": {"verdict": "held"}},)) == "qa_held"   # the AI review holds it even when the render checks pass
    assert st(row=None, recs=({**REC, "state": "rendering", "qa": None, "review": None},)) == "render"
    assert st(row=None, recs=({**REC, "state": "recorded", "stages": {"broll": {}}, "qa": None, "review": None},)) == "broll"
    assert st(row=None, recs=({**REC, "state": "recorded", "stages": {"cut": {}}, "qa": None, "review": None},)) == "cut"
    assert st(row=None, recs=({**REC, "state": "rendered", "qa": "pass", "review": None},)) == "qa_pass"
    assert set(V.STATUSES) >= {"final", "shown", "kept", "redo", "qa_held", "qa_pass"}


def test_stumbles_counts_repeats_and_fillers_and_pace():
    w = [{"w": x, "s": i * 0.5, "e": i * 0.5 + 0.4} for i, x in enumerate(["so", "so", "um", "this", "works."])]
    r = V.stumbles(w)
    assert r["repeats"] == 1 and r["fillers"] == 1 and r["stumbles"] == 2 and r["wpm"] == round(5 / 2.4 * 60)
    assert V.stumbles([])["wpm"] is None


def test_the_timeline_states_only_what_was_recorded():
    rows = {r["key"]: r for r in V.stage_rows(IT, ROW, [REC], None, None, {"sha": "abcdef012", "words": 100, "seconds": 40})}
    assert list(rows) == ["script", "take", "cut", "broll", "render", "qa", "played", "verdict"]
    assert rows["cut"]["state"] == "untracked" and rows["cut"]["text"] == "not tracked yet"
    assert "version number not tracked yet" in rows["script"]["text"]
    assert rows["broll"]["shots"] == [4, 5] and "shots 4 of 5" in rows["broll"]["text"]
    assert rows["render"]["minutes"] == 5.0 and rows["render"]["state"] == "done"
    assert rows["qa"]["state"] == "done"
    assert "pace and stumbles not tracked yet" in rows["take"]["text"]
    slow = {r["key"]: r for r in V.stage_rows(IT, ROW, [{**REC, "t": {**REC["t"], "take_to_tab_s": 1530.0}}], None, None, {"sha": "x"})}
    assert slow["render"]["state"] == "held" and "25.5 min" in slow["render"]["text"] and "over target" in slow["render"]["text"]
    held = {r["key"]: r for r in V.stage_rows(IT, ROW, [{**REC, "qa": "held", "qa_failed": ["visual_match_4: ahead"]}], None, None, {"sha": "x"})}
    assert held["qa"]["state"] == "held" and "visual_match_4: ahead" in held["qa"]["text"]
    none = {r["key"]: r for r in V.stage_rows({"id": "n", "state": "ready"}, None, [], None, None, {"sha": "x"})}
    assert none["take"]["state"] == "pending" and none["qa"]["state"] == "pending" and none["broll"]["text"] == "not tracked yet"
    assert V.findings_of([REC])[0]["picture"] == "the app" and V.findings_of([{**REC, "gate": {}}]) == []


def test_endpoints_read_the_pipeline_and_serve_the_final_cut(vz, monkeypatch):
    v, tmp = vz
    files = tmp / "files"; files.mkdir()
    (files / "a.mp4").write_bytes(b"0123456789")
    (tmp / "thumbs").mkdir(); (tmp / "thumbs" / "a.jpg").write_bytes(b"jpg")
    monkeypatch.setattr(V, "STATE", tmp)
    monkeypatch.setattr(V, "_snap", {"at": 9e12, "rows": {"universe:a": ROW}, "recs": {"universe:a": [REC]}, "played": {}, "ok": True, "error": ""})

    async def f(c):
        await put(c, [{"id": "universe:a", "title": "A", "text": script(1), "meta": {"touch": "universe"}}, {"id": "b", "title": "B", "text": script(2), "meta": {}}])
        s = await (await c.get("/queue/status")).json()
        assert s["statuses"]["universe:a"] == {"status": "final", "length_s": 75.7, "video": True, "thumb": True}
        assert s["statuses"]["b"] == {"status": "not_recorded"} and s["fresh"] is True
        t = await (await c.get("/queue/timeline?id=universe:a")).json()
        assert t["status"] == "final" and t["video"]["length_s"] == 75.7 and t["findings"][0]["says"] == "Hello"
        r = await c.get("/queue/video?id=universe:a", headers={"Range": "bytes=2-4"})
        assert r.status == 206 and await r.read() == b"234"
        assert (await c.get("/queue/thumb?id=universe:a")).status == 200
        assert (await c.get("/queue/video?id=b")).status == 404
        assert (await c.get("/queue/timeline?id=zzz")).status == 404
        tb = await (await c.get("/api/eagle-live/queue/timeline?id=b")).json()
        assert tb["video"] is None and {x["key"]: x["state"] for x in tb["stages"]}["take"] == "pending"
    run(v, f)


def test_an_unreachable_pipeline_is_said_and_never_blocks(monkeypatch):
    monkeypatch.setattr(V, "API", "http://127.0.0.1:1")
    monkeypatch.setattr(V, "STATE", Path("/nonexistent-eagle"))
    monkeypatch.setattr(V, "_snap", {"at": 0.0, "rows": {}, "recs": {}, "played": {}, "ok": False, "error": ""})
    s = V.statuses([{"id": "x", "state": "ready"}])
    assert s["fresh"] is False and "did not answer" in s["error"] and s["statuses"]["x"]["status"] == "not_recorded"
