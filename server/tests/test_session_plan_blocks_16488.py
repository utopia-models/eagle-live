"""UTO-16488 (ask 10458, Tyler 12-11: "afternoon block 13:14 to 15:15 ... another block for the Kyle screen ... the Terac $44 study"):
Eagle's plan items carry a block's own fields, so the run-of-show shows them as timed / paid blocks, not untimed $0 tasks."""
import datetime as dt
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import session_rundown as sr  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
NOW = dt.datetime(2026, 12, 11, 9, 0, tzinfo=dt.timezone.utc)   # 11:00 Cairo


def cairo(h, m):
    return dt.datetime(2026, 12, 11, h, m, tzinfo=sr.CAIRO).timestamp()


def test_clock_at_forms():
    assert sr.clock_at("13:14", NOW) == cairo(13, 14)
    assert sr.clock_at("9.05", NOW) == cairo(9, 5)
    assert sr.clock_at(1795000000, NOW) == 1795000000.0
    assert sr.clock_at("2026-12-11T15:15:00+02:00", NOW) == cairo(15, 15)
    assert sr.clock_at("2026-12-11T15:15", NOW) == cairo(15, 15)   # no zone: Cairo
    for bad in ("", None, "25:00", "soon", 0, -5):
        assert sr.clock_at(bad, NOW) is None


def test_plan_block_fields_clean_and_minutes_from_window():
    f = sr.plan_block_fields({"title": "Afternoon block", "at": "13:14", "end": "15:15"}, NOW)
    assert f == {"at": cairo(13, 14), "end": cairo(15, 15), "minutes": 121}
    f = sr.plan_block_fields({"title": "Terac", "kind": "terac", "usd": "44", "ready": {"link": "https://terac.example/s", "junk": 1}}, NOW)
    assert f == {"kind": "terac", "usd": 44.0, "ready": {"link": "https://terac.example/s"}}
    assert sr.plan_block_fields({"title": "x", "kind": "nope", "usd": -3, "at": "13:00", "end": "12:00"}, NOW) == {"at": cairo(13, 0)}


def test_plan_items_become_real_blocks():
    plan = {"items": [
        {"id": "pm", "title": "Afternoon block", "at": cairo(13, 14), "end": cairo(15, 15), "minutes": 121},
        {"id": "kyle", "title": "Kyle screen", "kind": "call", "at": cairo(15, 30), "minutes": 30},
        {"id": "terac", "title": "Terac $44 study", "kind": "terac", "usd": 44},
        {"id": "old", "title": "plain task"},
    ]}
    r = sr.build([("plan", sr.src_plan(plan))], {}, NOW)
    b = {x["id"]: x for x in r["blocks"]}
    assert b["plan:terac"]["kind"] == "terac" and b["plan:terac"]["usd"] == 44 and b["plan:terac"]["minutes"] == sr.DEFAULT_MIN["terac"]
    assert b["plan:pm"]["at"] == cairo(13, 14) and b["plan:pm"]["end"] == cairo(15, 15) and b["plan:pm"]["minutes"] == 121
    assert b["plan:kyle"]["kind"] == "call"
    assert b["plan:old"]["kind"] == "task" and b["plan:old"]["usd"] == 0
    # 11:00 Cairo: nothing timed is due; the paid study leads the any-time blocks, the timed ones follow by the clock
    assert [x["id"] for x in r["blocks"]] == ["plan:terac", "plan:old", "plan:pm", "plan:kyle"]
    assert r["summary"]["usd_open"] == 44


def test_http_plan_with_blocks_then_block_done(tmp_path):
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = {k: v for k, v in os.environ.items() if not k.startswith("EAGLE_LIVE_")}
    srv = subprocess.Popen([sys.executable, str(ROOT / "server/eagle_live.py"), "--port", str(port)],
                           env={**env, "EAGLE_LIVE_DATA": str(tmp_path), "EAGLE_LIVE_SESSION_PLAN": str(tmp_path / "plan.json")})
    url = f"http://127.0.0.1:{port}"

    def post(path, b):
        return json.loads(urllib.request.urlopen(urllib.request.Request(url + path, data=json.dumps(b).encode(), method="POST",
                                                                         headers={"Content-Type": "application/json"}), timeout=10).read())
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/health", timeout=1); break
            except OSError:
                time.sleep(0.1)
        r = post("/session/plan", {"goal": "Prove live calls work before the next session", "items": [
            {"id": "terac", "title": "Terac $44 study", "kind": "terac", "usd": 44},
            {"id": "pm", "title": "Afternoon block", "at": "23:58", "end": "23:59"}]})
        assert r["ok"] and r["items"] == 2
        saved = json.loads((tmp_path / "plan.json").read_text())["items"]
        assert saved[0]["kind"] == "terac" and saved[0]["usd"] == 44 and isinstance(saved[1]["at"], float)
        rd = json.loads(urllib.request.urlopen(url + "/api/eagle-live/session/rundown", timeout=10).read())
        b = {x["id"]: x for x in rd["blocks"]}
        assert b["plan:terac"]["usd"] == 44 and b["plan:terac"]["kind"] == "terac" and b["plan:pm"]["at"]
        r2 = post("/session/block", {"id": "plan:terac", "state": "done", "outcome": "$44 paid"})
        assert r2["summary"]["usd_earned"] == 44.0 and r2["now"] != "plan:terac"
    finally:
        srv.terminate(); srv.wait(5)
