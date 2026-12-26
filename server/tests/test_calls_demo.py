"""scripts/calls-demo.py --port: the call window served from made-up calls only (fleet#19180)."""
import asyncio, json, os, signal, socket, subprocess, sys, time, urllib.request
from pathlib import Path

import aiohttp

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = json.loads((ROOT / "scripts" / "fixtures" / "calls.json").read_text())
PAGES = ["/", "/app/", "/ui/app.html", "/ui/app2.html", "/ui/index.html", "/ui/practice.html"]


def test_demo_server_serves_the_pages_and_only_the_fixture_calls(tmp_path):
    # a host that has real calls, real packs and a config file: none of it may show
    host = tmp_path / "host"
    (host / "data" / "calls").mkdir(parents=True)
    (host / "data" / "calls" / "20200101-000000.jsonl").write_text('{"meta": {"title": "Real call"}}\n')
    (host / "eagle-live.env").write_text(f"EAGLE_LIVE_DATA={host / 'data'}\n")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "EAGLE_LIVE_DATA": str(host / "data"), "HOME": str(host)}
    p = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "calls-demo.py"), "--port", str(port)], cwd=host, env=env)

    def get(path):
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as r:
            return r.status, r.read()

    try:
        for _ in range(100):
            assert p.poll() is None, "the demo server exited"
            try:
                get("/health")
                break
            except OSError:
                time.sleep(0.1)
        for page in PAGES:
            assert get(page)[0] == 200, page
        for pre in ("", "/api/eagle-live"):
            listed = json.loads(get(pre + "/calls/recordings")[1])["recordings"]
            assert sorted(r["id"] for r in listed) == sorted(r["id"] for r in FIXTURES["recordings"])
        state = json.loads(get("/calls/state")[1])
        assert state["active"] and state["title"] == FIXTURES["live"]["title"]
        assert [l["text"] for l in state["transcript"]] == [l["text"] for l in FIXTURES["live"]["transcript"]]
        assert state["capture"]["alive"]
        events = json.loads(get("/calendar/upcoming")[1])["events"]
        assert {e["summary"] for e in events} <= {e["summary"] for e in FIXTURES["calendar"]} and events
        async def feed():   # what "/" draws
            async with aiohttp.ClientSession() as ses, ses.ws_connect(f"http://127.0.0.1:{port}/feed") as ws:
                return [await ws.receive_json(timeout=5) for _ in range(1 + len(FIXTURES["live"]["transcript"]))]

        frames = asyncio.run(feed())
        assert frames[0]["text"] == "call sample-call live"
        assert [f["text"] for f in frames[1:]] == [l["text"] for l in FIXTURES["live"]["transcript"]]
        assert json.loads(get("/prep")[1])["packs"] == []   # the shipped packs name real companies
    finally:
        p.send_signal(signal.SIGTERM)
        p.wait(10)
