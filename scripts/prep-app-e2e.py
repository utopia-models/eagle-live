#!/usr/bin/env python3
"""prep-app-e2e.py: the Prep tab of the one Expo app (/app/) in headless Chromium against a real server and the shipped packs.
Home: the next interview from a fixed calendar file, venue cards, no chip row / "Pick a venue." / external practice link. Company card: format,
rules, sourced tests, theme x story grid, sources; model answers hidden until "Read answers". Screenshots at 1084x590 and 390x844 go to SHOTS.

  SHOTS=/dir python3 scripts/prep-app-e2e.py    needs: playwright (+ chromium, CHROMIUM=<path>), aiohttp"""
import datetime as dt, json, os, socket, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
from playwright.sync_api import sync_playwright

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

tmp = Path(tempfile.mkdtemp(prefix="vizier-prep-"))
now = dt.datetime.now(dt.timezone.utc)
ev = tmp / "ev.json"
ev.write_text(json.dumps([{"summary": "AI interview: Mercor", "start": (now + dt.timedelta(hours=3)).isoformat(), "end": (now + dt.timedelta(hours=4)).isoformat()}]))
shots = Path(os.environ.get("SHOTS") or tmp); shots.mkdir(parents=True, exist_ok=True)
port = free_port()
env = {**os.environ, "VIZIER_DATA": str(tmp / "data"), "VIZIER_CAL_EVENTS_FILE": str(ev), "VIZIER_PRACTICE_PRELOAD": "0"}
srv = subprocess.Popen([sys.executable, str(ROOT / "server" / "vizier.py"), "--port", str(port)], env=env, cwd=ROOT / "server", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
S = f"http://127.0.0.1:{port}"
for _ in range(60):
    try: socket.create_connection(("127.0.0.1", port), 0.2).close(); break
    except OSError: time.sleep(0.2)
fails = []
def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what, flush=True)
    if not ok: fails.append(what)
try:
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        for name, (w, h) in {"1084x590": (1084, 590), "390x844": (390, 844)}.items():
            pg = b.new_page(viewport={"width": w, "height": h})
            posts = []
            pg.on("request", lambda r: posts.append(r.url) if r.method == "POST" and "/api/vizier/voice" in r.url else None)
            pg.goto(S + "/app/"); pg.wait_for_selector("text=Calls", timeout=30000)
            pg.get_by_role("tab", name="Prep").click(); pg.wait_for_selector("text=Next interview", timeout=15000)
            pg.wait_for_selector("text=AI interview: Mercor", timeout=15000)
            body = pg.inner_text("body")
            check("in 2 h" in body or "in 3 h" in body, f"{name}: countdown to the calendar event shown")
            check("Pick a venue" not in body and "Practice this interview" not in body, f"{name}: no chip-row empty state or external practice link")
            check("Talk to Eagle" not in body and "Eagle voice" not in body, f"{name}: no voice switch or chip in Prep")
            pg.screenshot(path=str(shots / f"prep-home-{name}.png"))
            pg.get_by_role("button", name="Open prep").click(); pg.wait_for_selector("text=Question themes and your stories", timeout=15000)
            body = pg.inner_text("body")
            low = body.lower()
            check("what they test" in low and "don't say or do" in low and "sources" in low, f"{name}: company card sections")
            check("I'm a software engineer" not in body and "Read answers" in body, f"{name}: model answers hidden behind Read answers")
            pg.screenshot(path=str(shots / f"prep-card-{name}.png"))
            pg.get_by_role("button", name="Read answers").click(); pg.wait_for_selector("text=1. Walk me through", timeout=5000)
            check(True, f"{name}: Read answers lists the questions")
            check("Minute to instant" in pg.inner_text("body"), f"{name}: a story card shows its hook")
            pg.get_by_role("button", name="exact").first.click()
            check("55 s to 40 ms" in pg.inner_text("body"), f"{name}: exact figures sit behind the exact toggle")
            pg.screenshot(path=str(shots / f"prep-card-answers-{name}.png"))
            pg.get_by_role("button", name="Drill").click(); pg.wait_for_selector("text=Say it out loud", timeout=5000)
            pg.get_by_role("button", name="Reveal card").click(); pg.wait_for_selector("text=HIT", timeout=5000)
            pg.screenshot(path=str(shots / f"prep-drill-{name}.png"))
            pg.get_by_role("button", name="MISS").click()
            pg.get_by_role("button", name="Back").click(); pg.get_by_role("button", name="Drill").click(); pg.wait_for_selector("text=Say it out loud", timeout=5000)
            check("Walk me through your background" in pg.inner_text("body"), f"{name}: the missed question comes back first")
            pg.get_by_role("button", name="Back").click(); pg.get_by_role("button", name="Back").click(); pg.wait_for_selector("text=Next interview", timeout=5000)
            check(not posts, f"{name}: nothing POSTs a voice switch from Prep")
            pg.close()
        b.close()
finally:
    srv.terminate()
print("FAILED" if fails else "PASS")
sys.exit(1 if fails else 0)
