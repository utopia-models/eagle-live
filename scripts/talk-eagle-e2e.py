#!/usr/bin/env python3
"""talk-eagle-e2e.py: the Prep tab's "Talk to Eagle" switch in headless Chromium against a real Vizier server and a fake eagle-mode-proxy.

OFF at first; pick a venue and press Talk to Eagle -> LIVE (read back from the proxy) with the YOU / EAGLE transcript; the proxy's own mode going
idle (the tray icon) shows OFF; Stop works; with a calendar "AI interview" slot on the switch REFUSES with the reason and the proxy stays idle.

  python3 scripts/talk-eagle-e2e.py        needs: playwright (CHROMIUM=<path> to use a given one), aiohttp"""
import asyncio, datetime as dt, json, os, socket, subprocess, sys, tempfile, threading, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
from aiohttp import web
from playwright.sync_api import sync_playwright


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


MODE = {"mode": "idle"}
async def g(_): return web.json_response({"ok": True, "mode": MODE["mode"]})
async def p(req): MODE["mode"] = (await req.json())["mode"]; return web.json_response({"ok": True, "mode": MODE["mode"]})
px_port = free_port()
def serve_proxy():
    app = web.Application(); app.router.add_get("/mode", g); app.router.add_post("/mode", p)
    loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop)
    runner = web.AppRunner(app); loop.run_until_complete(runner.setup())
    loop.run_until_complete(web.TCPSite(runner, "127.0.0.1", px_port).start()); loop.run_forever()
threading.Thread(target=serve_proxy, daemon=True).start()

tmp = Path(tempfile.mkdtemp(prefix="vizier-talk-")); (tmp / "secret").write_text("s3cret\n")
cal = tmp / "ev.json"


def start_server(events):
    """A fresh server per scenario: the calendar read is cached for 60 s by design, so a changed calendar needs a new one."""
    cal.write_text(json.dumps(events)); port = free_port()
    env = {**os.environ, "VIZIER_DATA": str(tmp / f"data{port}"), "VIZIER_WRITE_SECRET_FILE": str(tmp / "secret"), "VIZIER_EAGLE_MODE_URL": f"http://127.0.0.1:{px_port}/mode",
           "VIZIER_CAL_EVENTS_FILE": str(cal), "VIZIER_PRACTICE_PRELOAD": "0"}
    proc = subprocess.Popen([sys.executable, str(ROOT / "server" / "vizier.py"), "--port", str(port)], env=env, cwd=ROOT / "server", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try: socket.create_connection(("127.0.0.1", port), 0.2).close(); break
        except OSError: time.sleep(0.2)
    return proc, f"http://127.0.0.1:{port}"


srv, S = start_server([])
def post(path, body, hdr=None):
    r = urllib.request.Request(S + path, data=json.dumps(body).encode(), headers={"content-type": "application/json", **(hdr or {})})
    return json.loads(urllib.request.urlopen(r).read())
fails = []
def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what, flush=True)
    if not ok: fails.append(what)
try:
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None); pg = b.new_page(viewport={"width": 868, "height": 640})
        pg.goto(S + "/app/"); pg.wait_for_selector("text=Calls", timeout=20000)
        pg.get_by_role("tab", name="Prep").click(); pg.wait_for_selector("text=Alignerr", timeout=15000)
        check(pg.get_by_role("button", name="Mode Live").count() == 0, "no mode control until a venue is picked")
        pg.get_by_text("Alignerr").first.click()
        pg.get_by_role("button", name="Mode Live").wait_for(timeout=8000)
        check(pg.get_by_label("Voice IDLE").count() == 1, "chip reads IDLE")
        pg.get_by_role("button", name="Mode Listen only").click(); pg.get_by_label("Voice LISTEN ONLY").wait_for(timeout=8000)
        check(MODE["mode"] == "recording", "Listen only sets the room to recording and the chip says LISTEN ONLY (not Live)")
        time.sleep(1.7)
        pg.get_by_role("button", name="Mode Live").click(); pg.get_by_label("Voice LIVE").wait_for(timeout=8000)
        check(MODE["mode"] == "conversation", "Live sets conversation (the proxy read back)")
        pg.get_by_role("button", name="Mode Idle").click(force=True); time.sleep(0.6)
        check(MODE["mode"] == "conversation", "a tap right after the change (double tap) is ignored: still Live")
        time.sleep(1.5)
        W = {"X-Vizier-Write": "s3cret"}
        post("/calls/start", {"title": "Mock interview"}, W)
        post("/calls/transcript", {"speaker": "THEM", "text": "Tell me about a hard bug you fixed.", "final": True}, W)
        post("/calls/transcript", {"speaker": "ME", "text": "I fixed a dropped-marks bug in a sync queue.", "final": True}, W)
        pg.wait_for_selector("text=Tell me about a hard bug you fixed.", timeout=10000)
        check(pg.get_by_text("EAGLE").count() >= 1 and pg.get_by_text("YOU").count() >= 1, "the transcript shows both sides as YOU and EAGLE")
        MODE["mode"] = "idle"   # the tray icon switched it off
        pg.get_by_label("Voice IDLE").wait_for(timeout=8000); check(True, "the chip follows the room's real mode (IDLE after the tray switch)")
        pg.get_by_role("button", name="Mode Live").click(); pg.get_by_label("Voice LIVE").wait_for(timeout=8000); time.sleep(1.7)
        pg.get_by_role("button", name="Mode Idle").click(); pg.get_by_label("Voice IDLE").wait_for(timeout=8000)
        check(MODE["mode"] == "idle", "Idle puts the room back to idle")
        srv.terminate(); MODE["mode"] = "idle"
        now = dt.datetime.now(dt.timezone.utc)
        srv, S = start_server([{"summary": "AI interview: micro1", "start": (now - dt.timedelta(minutes=5)).isoformat(), "end": (now + dt.timedelta(minutes=30)).isoformat(), "all_day": False, "status": "confirmed"}])
        pg.goto(S + "/app/"); pg.wait_for_selector("text=Calls", timeout=20000)
        pg.get_by_role("tab", name="Prep").click(); pg.get_by_text("Alignerr").first.click()
        pg.get_by_role("button", name="Mode Listen only").click(); pg.get_by_label("Voice REFUSED").wait_for(timeout=10000)
        check(MODE["mode"] == "idle" and pg.get_by_text("AI interview: micro1").count() >= 1, "during an 'AI interview' slot the switch is REFUSED with the reason and the room stays idle")
        b.close()
finally:
    srv.terminate()
print("PASS" if not fails else "FAILED: " + "; ".join(fails))
sys.exit(1 if fails else 0)
