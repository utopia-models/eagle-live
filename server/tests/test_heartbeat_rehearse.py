"""Capture heartbeat (NOT LISTENING) and the rehearsal replay tool."""
import json, subprocess, sys, threading, time, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_calls import H, run, vz  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]


def test_capture_is_dead_until_a_heartbeat_or_a_recent_line(vz):
    v, *_ = vz
    v.CAPTURE.update(hb_t=0.0, line_t=0.0, lag=None, sources={})
    assert v.capture_view()["alive"] is False
    now = time.time()
    v.CAPTURE["line_t"] = now - 5
    assert v.capture_view(now)["alive"] is True            # an agent posting lines by hand
    v.CAPTURE["line_t"] = now - 90
    assert v.capture_view(now)["alive"] is False
    v.CAPTURE["hb_t"] = now - 3
    assert v.capture_view(now)["alive"] is True            # the producer's heartbeat
    v.CAPTURE["hb_t"] = now - 9
    v.CAPTURE["line_t"] = now - 1                          # lines do not hide a dead heartbeat once one has been seen
    assert v.capture_view(now)["alive"] is False


def test_heartbeat_endpoint_needs_the_secret_and_shows_in_state(vz):
    v, *_ = vz
    v.CAPTURE.update(hb_t=0.0, line_t=0.0, lag=None, sources={})
    async def f(c):
        no = await c.post("/calls/heartbeat", json={})
        ok = await c.post("/calls/heartbeat", json={"source": "THEM:loop", "stt_lag": 0.8}, headers=H)
        return no.status, ok.status, (await (await c.get("/calls/state")).json())["capture"]
    no, ok, cap = run(v, f)
    assert (no, ok) == (403, 200) and cap["alive"] is True and cap["stt_lag"] == 0.8 and "THEM:loop" in cap["sources"]


def test_rehearsal_replays_a_call_and_reports(tmp_path):
    import socket
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    (tmp_path / "sec").write_text("sek\n")
    import os
    env = {k: v for k, v in os.environ.items() if not k.startswith("EAGLE_LIVE_")}
    env.update(EAGLE_LIVE_DATA=str(tmp_path / "d"), EAGLE_LIVE_WRITE_SECRET_FILE=str(tmp_path / "sec"))
    srv = subprocess.Popen([sys.executable, str(ROOT / "server/eagle_live.py"), "--port", str(port)], env=env)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/health", timeout=1); break
            except OSError:
                time.sleep(0.1)
        rows = [{"ev": "line", "speaker": "THEM", "text": "What is your rate?", "ts": 0}, {"ev": "card", "say": "x"},
                {"ev": "line", "speaker": "ME", "text": "Ninety an hour.", "ts": 1},
                {"ev": "line", "speaker": "THEM", "text": "Can you start Monday?", "ts": 2}]
        (tmp_path / "c.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
        stop = threading.Event()

        def copilot():   # a stand-in for calls_producer.py copilot: a card for every new THEM question
            seen = set()
            while not stop.is_set():
                st = json.loads(urllib.request.urlopen(url + "/calls/state").read())
                for l in st["transcript"]:
                    if l["speaker"] == "THEM" and l["text"].endswith("?") and l["id"] not in seen:
                        seen.add(l["id"])
                        req = urllib.request.Request(url + "/calls/card", data=json.dumps({"asked": l["text"], "say": "an answer", "next": ""}).encode(),
                                                     headers={"Content-Type": "application/json", "X-Eagle-Live-Write": "sek"})
                        urllib.request.urlopen(req).read()
                time.sleep(0.1)
        threading.Thread(target=copilot, daemon=True).start()
        out = tmp_path / "r.json"
        r = subprocess.run([sys.executable, str(ROOT / "tools/rehearse/rehearse.py"), "--jsonl", str(tmp_path / "c.jsonl"), "--server", url,
                            "--phone", url, "--secret-file", str(tmp_path / "sec"), "--speed", "100", "--settle", "1", "--out", str(out)],
                           capture_output=True, text=True, timeout=60)
        rep = json.loads(out.read_text())
        stop.set()
        assert r.returncode == 0, r.stdout + r.stderr
        assert rep["lines"] == 3 and rep["questions"] == 2 and rep["cards"] == 2 and rep["unanswered"] == 0
        assert rep["checks"]["phone_parity"] is True and rep["checks"]["postcall_row"] is True and rep["p50_lag_s"] <= 2
    finally:
        srv.terminate()


def test_arming_loads_the_brief_but_never_starts_listening(vz):
    v, *_ = vz
    async def f(c):
        r = await (await c.post("/calls/arm", json={"title": "Acme call", "markdown": "# Acme", "mode": "practice"})).json()
        a = await (await c.get("/calls/state")).json()
        await c.post("/calls/start", json={"title": "Acme call"}, headers=H)
        b = await (await c.get("/calls/state")).json()
        return r, a, b
    r, a, b = run(v, f)
    assert r["active"] is False and a["active"] is False and a["armed"]["title"] == "Acme call"
    assert a["brief"] == "# Acme" and a["mode"] == "practice" and a["transcript"] == [] and a["cards"] == []
    assert b["active"] is True and b["armed"] is None and b["brief"] == "# Acme"   # the flip starts it; the brief stays


def test_ended_call_is_not_active(vz):
    v, *_ = vz
    async def f(c):
        await c.post("/calls/start", json={"title": "x"}, headers=H)
        await c.post("/call/end", json={"summary": "s"})
        return (await (await c.get("/calls/state")).json())
    st = run(v, f)
    assert st["active"] is False and st["postcall"]["summary"] == "s"


def test_wait_returns_at_once_on_a_change_and_times_out_otherwise(vz):
    import asyncio as aio, time as t
    v, *_ = vz
    async def f(c):
        await c.post("/calls/start", json={"title": "t"}, headers=H)   # a call must be open: Calls shows real call lines only
        st = await (await c.get("/calls/state")).json()
        since = st["updated_at"]
        t0 = t.time(); r = await (await c.get(f"/calls/wait?since={since}&timeout=0.3")).json(); idle = t.time() - t0
        async def late():
            await aio.sleep(0.2)
            await c.post("/calls/transcript", json={"speaker": "THEM", "text": "hello there?", "final": True}, headers=H)
        task = aio.ensure_future(late())
        t0 = t.time(); r2 = await (await c.get(f"/calls/wait?since={since}&timeout=10")).json(); pushed = t.time() - t0
        await task
        return idle, r, pushed, r2, (await c.get("/calls/wait?since=abc")).status
    idle, r, pushed, r2, bad = run(v, f)
    assert 0.25 < idle < 1.0 and r["transcript"] == []
    assert pushed < 1.0 and r2["transcript"][-1]["text"] == "hello there?" and bad == 400


def test_a_card_carries_its_source(vz):
    v, *_ = vz
    async def f(c):
        await c.post("/calls/start", json={"title": "t"}, headers=H)   # a call must be open: Calls shows real call lines only
        await c.post("/calls/card", json={"asked": "q", "say": "a", "next": "n", "source": "brief: History, texted twice"}, headers=H)
        return (await (await c.get("/calls/state")).json())["cards"][0]
    assert run(v, f)["source"] == "brief: History, texted twice"
