"""UTO-13900: the Session tab says what the session is: who it is between, what you are on (goal), when it started, and NOW."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def test_session_view_carries_who_goal_since_and_now(tmp_path):
    port = free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("EAGLE_LIVE_")}
    srv = subprocess.Popen([sys.executable, str(ROOT / "server/eagle_live.py"), "--port", str(port)],
                           env={**env, "EAGLE_LIVE_DATA": str(tmp_path), "EAGLE_LIVE_SESSION_PLAN": str(tmp_path / "session-plan.json")})
    url = f"http://127.0.0.1:{port}"

    def get():
        return json.loads(urllib.request.urlopen(url + "/api/eagle-live/session", timeout=5).read())

    def post(body):
        req = urllib.request.Request(url + "/session/plan", data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(req, timeout=5).read())
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/health", timeout=1); break
            except OSError:
                time.sleep(0.1)
        empty = get()
        assert empty["plan"] is False and empty["with"] == "You and Agent Eagle"
        post({"title": "Thursday", "goal": "Record the Eagle Live VSL and book two calls", "since": 1765450000,
              "items": [{"title": "Record take 1", "done": True}, {"title": "Send the follow-up"}, {"title": "Book calls"}]})
        v = get()
        assert v["with"] == "You and Agent Eagle" and v["goal"] == "Record the Eagle Live VSL and book two calls"
        assert v["since"] == 1765450000 and v["current"] == 1 and v["now"] == "Send the follow-up"
        post({"items": [{"title": "Only step", "done": True}]})      # a new list keeps the goal and the start
        v = get()
        assert v["goal"] == "Record the Eagle Live VSL and book two calls" and v["since"] == 1765450000 and v["now"] == ""
    finally:
        srv.kill()


def test_session_status_strip_set_then_derived(tmp_path):
    """The DOING NOW / NEXT / BLOCKED strip: POST /session/status shows for 10 min, each line's UTO/PR number is its link; then session.md decides."""
    port = free_port()
    state = tmp_path / "state"; state.mkdir()
    (state / "session.md").write_text("block: B-1\n## Tyler-present items\n- [ ] UTO-111 interview due Fri 17:30 Cairo, medium, ~45 min: Terac study <https://x>\n"
                                      "- [ ] UTO-222 vsl-take due Fri 18:30 Cairo, medium, ~10 min: Warm videos\n"
                                      "\n## Open Feature and UTO numbers\n- UTO-333 build is blocked on nova access, asked the Architect\n\n## Done\n- x\n")
    secret = tmp_path / "secret"; secret.write_text("s3cret")
    env = {k: v for k, v in os.environ.items() if not k.startswith("EAGLE_LIVE_")}
    srv = subprocess.Popen([sys.executable, str(ROOT / "server/eagle_live.py"), "--port", str(port)],
                           env={**env, "EAGLE_LIVE_DATA": str(tmp_path), "EAGLE_STATE": str(state), "EAGLE_LIVE_WRITE_SECRET_FILE": str(secret)})
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/health", timeout=1); break
            except OSError:
                time.sleep(0.1)
        sys.path.insert(0, str(ROOT / "server"))
        os.environ["EAGLE_STATE"] = str(state)
        import importlib, session_data
        importlib.reload(session_data)
        session_data.STATUS_PATH = tmp_path / "session-status.json"
        d = session_data.status_view(time.time())
        assert d["source"] == "from the session file" and d["doing"]["ref"] == "UTO-111" and d["next"][0]["ref"] == "UTO-222"
        assert d["blocked"][0]["ref"] == "UTO-333"
        req = urllib.request.Request(url + "/session/status", method="POST", headers={"Content-Type": "application/json", "X-Eagle-Live-Write": "s3cret"},
                                     data=json.dumps({"doing": "Building the strip, PR #13999", "next": ["UTO-14100 deploy"], "blocked": []}).encode())
        assert json.loads(urllib.request.urlopen(req, timeout=5).read())["ok"]
        j = json.loads((tmp_path / "session-status.json").read_text())
        assert j["doing"]["ref"] == "PR #13999" and j["doing"]["link"].endswith("/pull/13999") and j["next"][0]["ref"] == "UTO-14100"
        d = session_data.status_view(time.time())
        assert d["source"] == "set by Eagle" and d["doing"]["text"].startswith("Building")
        assert session_data.status_view(time.time() + 601)["source"] == "from the session file"   # stale after 10 min
        bad = urllib.request.Request(url + "/session/status", method="POST", data=b"{}", headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(bad, timeout=5); assert False
        except urllib.error.HTTPError as e:
            assert e.code == 400
    finally:
        srv.kill()
