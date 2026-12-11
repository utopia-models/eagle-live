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
    env = {k: v for k, v in os.environ.items() if not k.startswith("VIZIER_")}
    srv = subprocess.Popen([sys.executable, str(ROOT / "server/vizier.py"), "--port", str(port)],
                           env={**env, "VIZIER_DATA": str(tmp_path), "VIZIER_SESSION_PLAN": str(tmp_path / "session-plan.json")})
    url = f"http://127.0.0.1:{port}"

    def get():
        return json.loads(urllib.request.urlopen(url + "/api/vizier/session", timeout=5).read())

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
