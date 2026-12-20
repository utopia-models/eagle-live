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


def test_the_status_is_where_the_take_is_in_the_pipeline():
    st = lambda it=IT, row=ROW, recs=(REC,), sent=False: V.status_of(it, row, list(recs), None, sent)
    assert V.status_of({"id": "n", "state": "ready"}, None, [], None) == "not_recorded"
    assert V.status_of({"id": "n", "state": "recorded"}, None, [], None) == "uploading"      # Tyler marked it recorded, no take record yet
    assert st() == "ready"
    assert st(it={**IT, "take": {"verdict": "keep"}}) == "ready"
    assert st(sent=True) == "sent"
    assert st(it={**IT, "state": "redo"}) == "redo"
    # a failed check or review is the fleet's: the chip says In Review, never a hold (Tyler 12-20)
    assert st(recs=({**REC, "qa": "held"},)) == "in_review"
    assert st(row={**ROW, "verdict": "held"}, recs=({**REC, "review": {"verdict": "held"}},)) == "in_review"
    assert st(row=None, recs=({**REC, "state": "rendered", "qa": "pass", "review": None},)) == "in_review"      # rendered, no video file registered yet
    assert st(row=None, recs=({**REC, "state": "rendering", "qa": None, "review": None},)) == "rendering"
    assert st(row=None, recs=({**REC, "state": "recorded", "stages": {"broll": {}}, "qa": None, "review": None},)) == "rendering"
    assert st(row=None, recs=({**REC, "state": "recorded", "stages": {}, "qa": None, "review": None},)) == "uploading"
    assert V.status_of({"id": "n", "state": "ready"}, None, [{"take_id": "s", "state": "short", "stages": {}}], None) == "not_recorded"      # a short take is no take
    assert set(V.STATUSES) == {"not_recorded", "stopped", "uploading", "rendering", "in_review", "ready", "sent", "redo"}


def test_an_incomplete_take_says_where_it_stopped():
    inc = {**REC, "missing_lines": [10, 11], "multitake": {"n_lines": 16}}
    assert V.status_of(IT, ROW, [inc], None) == "stopped" and V.stopped_of(inc) == {"line": 10, "of": 16}
    assert V.stopped_of({"state": "incomplete", "first_missing_line": 5, "coverage": {"n_lines": 8}}) == {"line": 5, "of": 8}
    assert V.stopped_of({**REC, "missing_lines": []}) is None
    assert V.status_of(IT, ROW, [inc], None) == "stopped" and V.status_of({**IT, "take": {"verdict": "keep"}}, ROW, [inc], None) == "ready"      # his keep wins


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
    assert rows["broll"]["state"] == "untracked"   # no registry read: never "done"
    assert rows["render"]["minutes"] == 5.0 and rows["render"]["state"] == "done"
    assert rows["qa"]["state"] == "done"
    assert "pace and stumbles not tracked yet" in rows["take"]["text"]
    slow = {r["key"]: r for r in V.stage_rows(IT, ROW, [{**REC, "t": {**REC["t"], "take_to_tab_s": 1530.0}}], None, None, {"sha": "x"})}
    assert slow["render"]["state"] == "done" and "25.5 min" in slow["render"]["text"] and "over target" in slow["render"]["text"]
    held = {r["key"]: r for r in V.stage_rows(IT, ROW, [{**REC, "qa": "held", "qa_failed": ["visual_match_4: ahead"]}], None, None, {"sha": "x"})}
    assert held["qa"]["state"] == "pending" and held["qa"]["text"].startswith("in review") and "visual_match_4" not in held["qa"]["text"]      # never a hold
    assert all(r["state"] != "held" for r in V.stage_rows(IT, ROW, [REC], None, None, {"sha": "x"}))
    none = {r["key"]: r for r in V.stage_rows({"id": "n", "state": "ready"}, None, [], None, None, {"sha": "x"})}
    assert none["take"]["state"] == "pending" and none["qa"]["state"] == "pending" and none["broll"]["state"] == "untracked"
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
        assert s["statuses"]["universe:a"] == {"status": "ready", "finished": True, "url": "https://universe.utopiamodels.ai/set/universe:a", "length_s": 75.7, "video": True, "thumb": True}
        assert s["statuses"]["b"] == {"status": "not_recorded", "finished": False, "url": None} and s["fresh"] is True
        t = await (await c.get("/queue/timeline?id=universe:a")).json()
        assert t["status"] == "ready" and t["video"]["length_s"] == 75.7 and t["findings"][0]["says"] == "Hello"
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


def test_a_deleted_render_leaves_no_stale_stage(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "STATE", tmp_path)
    (tmp_path / "files").mkdir()
    rec = {**REC, "stages": {"render": {"file": "gone.mp4"}}, "qa": "held", "qa_failed": ["animations_move: 0"], "t": {**REC["t"], "take_to_tab_s": 2827.6}}
    played = {"played": True, "at": "2026-12-14T17:38:00Z"}
    recs = V.live_recs([rec])
    assert recs[-1]["render_gone"] == "gone.mp4" and "qa" not in recs[-1] and "gate" not in recs[-1]
    assert V.status_of(IT, ROW, recs, has_file=False) == "rendering"      # the fleet renders it again
    assert V.status_of(IT, ROW, recs, has_file=True) == "rendering"   # another version's file never stands in for this take's render
    rows = {r["key"]: r for r in V.stage_rows(IT, ROW, recs, played, None, {"sha": "x"}, {"set": None, "clips": [], "known": True})}
    for k in ("render", "qa", "played"):
        assert rows[k]["state"] == "pending" and "no render yet" in rows[k]["text"], k
    assert "47" not in rows["render"]["text"]
    assert rows["broll"]["state"] == "pending" and rows["broll"]["text"].startswith("none:")
    (tmp_path / "files" / "gone.mp4").write_bytes(b"x")   # the file is back: the record counts again
    assert V.live_recs([rec])[-1].get("qa") == "held"


def test_broll_reads_the_registry(tmp_path):
    f = tmp_path / "b.json"
    f.write_text(json.dumps({"courses": {"course-intro": None, "setup": None}, "sets": {"eagle-course-s02": {"clips": ["a", "b", "c"]}}}))
    assert V.broll_registry("universe:eagle-course-1-v2-course-intro", f) == {"set": None, "clips": [], "known": True}
    assert V.broll_registry("universe:eagle-course-s02-run-on-your-laptop", f)["clips"] == ["a", "b", "c"]
    assert V.broll_registry("universe:x", tmp_path / "missing.json")["known"] is False
    reg = V.broll_registry("universe:eagle-course-s02-run", f)
    rec = {**REC, "t": {**REC["t"], "screen_clips": [{"id": "a"}, {"id": "b"}, {"id": "zz"}]}}
    b = {r["key"]: r for r in V.stage_rows(IT, ROW, [rec], None, None, {"sha": "x"}, reg)}["broll"]
    assert b["shots"] == [2, 3] and "shots 2 of 3" in b["text"] and b["state"] == "pending"


def test_one_id_scheme_and_variants_map_to_the_script():
    assert V.canon_id("universe:x::A") == "universe:x" and V.canon_id("x") == "universe:x" and V.canon_id("universe:x") == "universe:x"
    assert V.set_url("universe:x::B") == "https://universe.utopiamodels.ai/set/universe:x"
    rows = {"universe:x": {"id": "universe:x"}, "universe:x::A": {"id": "universe:x::A", "video_url": "/api/universe/file/a.mp4"}}
    assert V._row_of(rows, "universe:x")["id"] == "universe:x::A" and V._row_of(rows, "universe:y") is None
    assert V._row_of({"universe:x": {"video_url": "/f"}, "universe:x::A": {"video_url": "/g"}}, "x")["video_url"] == "/f"


def test_set_url_uses_the_sets_universe_names():
    u = {"rows": [{"id": "universe:eagle-course-s01-pick", "set": {"id": "eagle-course-s01"}}], "sets": [{"id": "eagle-course-1", "scripts": ["universe:eagle-course-1-v2-course-intro"]}]}
    m = V.set_map(u)
    assert V.set_url("universe:eagle-course-s01-pick", m) == "https://universe.utopiamodels.ai/set/eagle-course-s01"
    assert V.set_url("universe:eagle-course-1-v2-course-intro::A", m).endswith("/set/eagle-course-1")
    assert V.set_url("universe:zz", m).endswith("/set/universe:zz")


def test_set_url_prefers_meta_set():
    m = {"universe:reel-dg-a-retake": "universe:other"}
    store = {"eagle-reel-Dg_A", "universe:other"}
    assert V.set_url("universe:reel-dg-a-retake", m, {"set": "eagle-reel-Dg_A"}, store).endswith("/set/eagle-reel-Dg_A")


def test_set_url_falls_back_to_setmap_then_id():
    m = {"universe:a": "set-a"}
    assert V.set_url("universe:a", m, {}, {"set-a"}).endswith("/set/set-a")
    assert V.set_url("universe:b", m, None, {"universe:b"}).endswith("/set/universe:b")


def test_set_url_resolves_a_reel_code_to_the_store_id():
    store = {"eagle-reel-DfqiyrYupsG", "eagle-reel-Df1Q87HO4B9"}
    assert V.set_url("universe:reel-DfqiyrYupsG", {}, None, store).endswith("/set/eagle-reel-DfqiyrYupsG")
    assert V.set_url("universe:reel-Df1Q87HO4B9", {}, {"set": "universe:reel-Df1Q87HO4B9"}, store).endswith("/set/eagle-reel-Df1Q87HO4B9")
    assert V.set_url("universe:reel-nope", {}, None, store).endswith("/set/universe:reel-nope")


def test_statuses_link_uses_meta_set_without_a_row():
    snap = {"rows": {}, "recs": {}, "played": {}, "setmap": {}, "store": {"eagle-reel-Dg_A"}, "ok": True, "at": 0}
    s = V.statuses([{"id": "universe:reel-dg-a-retake", "meta": {"set": "eagle-reel-Dg_A"}}, {"id": "universe:zz"}], snap)
    assert s["statuses"]["universe:reel-dg-a-retake"]["url"].endswith("/set/eagle-reel-Dg_A")
    assert s["statuses"]["universe:zz"]["url"] is None


def test_a_set_row_serves_only_its_current_script():
    rows = {"universe:m1": {"id": "universe:m1", "video_url": "/api/universe/file/x.mp4", "set": {"id": "universe:m1", "scripts": ["universe:a", "universe:b"], "current": "universe:b"}}}
    assert V._row_of(rows, "universe:b")["id"] == "universe:m1" and V._row_of(rows, "universe:a") is None
    assert V.set_map({"rows": list(rows.values())})["universe:a"] == "universe:m1"


def test_status_entries_carry_the_stopped_line_and_the_for_page_universe_resolved(monkeypatch):
    inc = {**REC, "missing_lines": [10, 11], "multitake": {"n_lines": 16}}
    rows = {"universe:a": {**ROW, "for_page": "https://tyleryouk.com/for/a"}, "universe:b": {"id": "universe:b"}}
    monkeypatch.setattr(V, "_snap", {"at": 9e12, "rows": rows, "recs": {"universe:a": [inc]}, "played": {}, "sent": set(), "ok": True, "error": ""})
    s = V.statuses([{"id": "universe:a", "state": "recorded"}, {"id": "universe:b", "state": "ready"}])["statuses"]
    assert s["universe:a"]["status"] == "stopped" and (s["universe:a"]["line"], s["universe:a"]["of"]) == (10, 16) and s["universe:a"]["finished"] is False
    assert s["universe:a"]["for_page"] == "https://tyleryouk.com/for/a" and "for_page" not in s["universe:b"]
