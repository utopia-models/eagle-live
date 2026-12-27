#!/usr/bin/env python3
"""Made-up calls for the Calls tab, two ways.

calls-demo.py --port 18788  a sample server: the real server and its static files (/, /app/, /ui/*), answering from
                            scripts/fixtures/calls.json only. It reads nothing from this machine (empty environment, scratch data
                            folder, no shipped prep packs), so its pictures hold no real call. Stop it with Ctrl-C or SIGTERM.
calls-demo.py               dry run against a running server: starts a fake call and posts a few made-up lines and two cards.
                            Needs EAGLE_LIVE_WRITE_SECRET (the write secret); EAGLE_LIVE_URL defaults to http://127.0.0.1:8786."""
import argparse, asyncio, json, os, sys, tempfile, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def seed(tmp: Path) -> None:
    """The fixtures, written as the files the server reads; times are set from now."""
    fx = json.loads((ROOT / "scripts" / "fixtures" / "calls.json").read_text())
    now = time.time()
    (tmp / "data" / "calls").mkdir(parents=True)
    (tmp / "empty").mkdir()
    live = fx["live"]
    lines = [{"id": i, "final": True, "t": now - 60 + i, **l} for i, l in enumerate(live["transcript"], 1)]
    cards = [{"id": len(lines) + i, "t": now - 30 + i, "partial": False, **c} for i, c in enumerate(live["cards"], 1)]
    (tmp / "data" / "calls.json").write_text(json.dumps({"title": live["title"], "active": True, "updated_at": now,
                                                        "transcript": lines, "cards": cards, "next_id": len(lines) + len(cards) + 1}))
    for r in fx["recordings"]:
        start = now - r["days_ago"] * 86400
        meta = {"title": r["title"], "started_at": start, "ended_at": start + r["minutes"] * 60, "postcall": {"summary": r["summary"]}}
        rows = [{"meta": meta}] + [{"line": {"id": i, "final": True, "t": start + 60 * i, **l}} for i, l in enumerate(r["lines"], 1)]
        (tmp / "data" / "calls" / f"{r['id']}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows))
    at = datetime.now(timezone.utc)
    events = [{**e, "start": (at + timedelta(minutes=e["in_minutes"])).isoformat(),
               "end": (at + timedelta(minutes=e["in_minutes"] + e["minutes"])).isoformat()} for e in fx["calendar"]]
    (tmp / "events.json").write_text(json.dumps(events))
    (tmp / "session.json").write_text(json.dumps(fx["session"]))


def serve(port: int) -> None:
    with tempfile.TemporaryDirectory(prefix="eagle-live-demo-") as d:
        tmp = Path(d)
        seed(tmp)
        os.environ.clear()   # nothing of this machine's Eagle Live reaches the sample server
        os.environ.update({
            "PATH": "/usr/bin:/bin", "HOME": d, "LANG": "C.UTF-8", "EAGLE_STATE": d,
            "EAGLE_LIVE_DATA": str(tmp / "data"), "EAGLE_LIVE_SHIPPED_PREP": str(tmp / "empty"),
            "EAGLE_LIVE_SESSION_PLAN": str(tmp / "session-plan.json"),
            "EAGLE_LIVE_SESSION_DATA_CMD": f"cat {tmp / 'session.json'}",
            "EAGLE_LIVE_CAL_EVENTS_FILE": str(tmp / "events.json"),
            "EAGLE_LIVE_ROOM_HEALTH": "http://127.0.0.1:9/health",   # no voice room
            "EAGLE_LIVE_LLM_CMD": "false", "EAGLE_LIVE_PRACTICE_PRELOAD": "0"})
        os.chdir(d)   # an eagle-live.env in the caller's folder is not read
        sys.path.insert(0, str(ROOT / "server"))
        import eagle_live, practice_live
        practice_live.prep_dirs = lambda: [eagle_live.PREP_DIR]   # the shipped packs name real companies

        async def heartbeat(_app):   # the window says it is listening, as during a call
            async def beat():
                while True:
                    eagle_live.CAPTURE["hb_t"] = time.time()
                    await asyncio.sleep(2)
            task = asyncio.create_task(beat())
            yield
            task.cancel()

        async def open_call(app):   # "/" draws what /feed sends: the live call's lines, to every window that opens
            live = json.loads((ROOT / "scripts" / "fixtures" / "calls.json").read_text())["live"]
            call = eagle_live.Call("sample-call", live["title"])
            for l in live["transcript"]:
                call.add(l["speaker"].lower(), l["text"], time.time())
            eagle_live.S(app).call = call

        app = eagle_live.make_app()
        app.on_startup.append(open_call)
        app.cleanup_ctx.append(heartbeat)
        eagle_live.web.run_app(app, host="127.0.0.1", port=port, print=None, shutdown_timeout=1.0)


def post_to_running_server() -> None:
    URL = os.environ.get("EAGLE_LIVE_URL", "http://127.0.0.1:8786").rstrip("/")
    SECRET = os.environ.get("EAGLE_LIVE_WRITE_SECRET", "")
    if not SECRET:
        sys.exit("set EAGLE_LIVE_WRITE_SECRET")

    def post(path, body):
        req = urllib.request.Request(URL + path, json.dumps(body).encode(), {"Content-Type": "application/json", "X-Eagle-Live-Write": SECRET})
        return json.load(urllib.request.urlopen(req, timeout=5))

    post("/calls/start", {"title": "Demo call (fake)"})
    post("/calls/transcript", {"speaker": "ME", "text": "Thanks for making the time today.", "final": True})
    a = post("/calls/transcript", {"speaker": "THEM", "text": "So how long would a rollout", "final": False})
    time.sleep(1)
    post("/calls/transcript", {"speaker": "THEM", "text": "So how long would a rollout take for a small team?", "final": True, "id": a["id"]})
    post("/calls/card", {"asked": "Rollout time for a small team", "say": "About two weeks end to end.", "next": "How many people would use it?"})
    post("/calls/transcript", {"speaker": "ME", "text": "Around two weeks. How many people would use it?", "final": True})
    post("/calls/card", {"asked": "Team size", "say": "Start with five seats, grow later.", "next": "Who signs off on the budget?"})
    print("posted")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, help="serve the sample server on 127.0.0.1:PORT")
    a = ap.parse_args()
    serve(a.port) if a.port else post_to_running_server()
