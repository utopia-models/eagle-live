#!/usr/bin/env python3
"""prompter-app-e2e.py: the laptop Prompter of the one Expo app (/app/), real key presses in headless Chromium against a real server.

Checks, in order: no Arm / Start take / Stop take on the screen; real ArrowDown / ArrowUp move the line and every move reaches GET /state through
POST /prompter/position (right line, right text); the line stays inside the script; the desktop app's global-hotkey hooks (window.eagleLiveStep,
window.eagleLivePart, window.eagleLiveTab, which the Tauri shell calls because it swallows the arrows) do the same; ArrowRight / ArrowLeft POST /queue/go
with step +1 / -1; the arrow keydowns are default-prevented; nothing on the page ever POSTs /take/*.

  python3 scripts/prompter-app-e2e.py        needs: playwright (+ chromium, CHROMIUM=<path> to use a given one), aiohttp"""
import json, os, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
from playwright.sync_api import sync_playwright


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


tmp = Path(tempfile.mkdtemp(prefix="eagle-live-prompter-"))
(tmp / "speaker-script.md").write_text("# Prompter test\n\n## 1 · open\n" + "\n".join(f"Line number {i} of the script." for i in range(1, 7)) + "\n")
port = free_port()
env = {**os.environ, "EAGLE_LIVE_DATA": str(tmp / "data"), "EAGLE_LIVE_SPEAKER_SCRIPT": str(tmp / "speaker-script.md")}
srv = subprocess.Popen([sys.executable, str(ROOT / "server" / "eagle_live.py"), "--port", str(port)], env=env, cwd=ROOT / "server", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
S = f"http://127.0.0.1:{port}"
for _ in range(60):
    try: socket.create_connection(("127.0.0.1", port), 0.2).close(); break
    except OSError: time.sleep(0.2)
state = lambda: json.loads(urllib.request.urlopen(S + "/state").read())
fails = []
def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what, flush=True)
    if not ok: fails.append(what)
def line_is(n, timeout=3.0):
    t = time.time()
    while time.time() - t < timeout:
        if state()["current_line_index"] == n: return True
        time.sleep(0.02)
    return False
try:
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        pg = b.new_page(viewport={"width": 868, "height": 472})   # the laptop window: 1085 px at 125% scaling
        posts, positions = [], []
        def on_req(r):
            if r.method == "POST":
                posts.append(r.url.replace(S, ""))
                if r.url.endswith("/prompter/position"): positions.append(json.loads(r.post_data or "{}"))
        pg.on("request", on_req)
        pg.goto(S + "/app/"); pg.wait_for_selector("text=Calls", timeout=20000)
        pg.get_by_role("tab", name="Prompter").click(); pg.wait_for_selector("text=Line number 1 of the script.", timeout=15000)
        names = pg.get_by_role("button").all_inner_texts()
        check(not any(re_ in " ".join(names) for re_ in ("Arm", "Start take", "Stop take")), f"no take buttons on the Prompter (buttons: {names})")
        check(line_is(0), "the first line is reported at once (line index 0)")
        prevented = pg.evaluate("window.__dp = []; window.addEventListener('keydown', e => window.__dp.push([e.key, e.defaultPrevented]))")
        pg.keyboard.press("ArrowDown"); check(line_is(1), "real ArrowDown moves to line 2")
        pg.keyboard.press("ArrowDown"); check(line_is(2), "real ArrowDown again moves to line 3 (one step per press, no double step)")
        pg.keyboard.press("ArrowUp"); check(line_is(1), "real ArrowUp moves back to line 2")
        check(state()["current_line_text"] == "Line number 2 of the script.", "the position carries the line's text")
        for _ in range(10): pg.keyboard.press("ArrowDown")
        check(line_is(5), "ArrowDown stops on the last line"); 
        for _ in range(10): pg.keyboard.press("ArrowUp")
        check(line_is(0), "ArrowUp stops on the first line")
        pg.evaluate("window.eagleLiveStep(1)"); check(line_is(1), "the app's global-hotkey hook eagleLiveStep(1) moves down")
        pg.evaluate("window.eagleLiveStep(-1)"); check(line_is(0), "eagleLiveStep(-1) moves up")
        n0 = len([x for x in posts if x.endswith("/queue/go")])
        pg.keyboard.press("ArrowRight"); pg.keyboard.press("ArrowLeft"); time.sleep(0.5)
        pg.evaluate("window.eagleLivePart(1)"); pg.evaluate("window.eagleLivePart(-1)"); time.sleep(0.5)
        check(len([x for x in posts if x.endswith("/queue/go")]) - n0 == 4, "ArrowRight / ArrowLeft and eagleLivePart(+-1) each POST /queue/go")
        pg.evaluate("window.eagleLiveTab()"); time.sleep(0.3)
        check("Build" in pg.evaluate("document.body.innerText"), "the Tab hook (eagleLiveTab) goes to the next panel (Settings follows Prompter)")
        dp = pg.evaluate("window.__dp")
        check(all(d for k, d in dp if k.startswith("Arrow")) and len(dp) > 0, "every arrow keydown on the Prompter is default-prevented")
        check(not any(x.startswith("/take/") for x in posts), "nothing POSTs /take/*")
        check(all(0 <= x["line"] - 1 < x["lines"] for x in positions) and len(positions) >= 8, f"{len(positions)} position posts, all inside the script")
        b.close()
finally:
    srv.terminate()
print("PASS" if not fails else "FAILED: " + "; ".join(fails))
sys.exit(1 if fails else 0)
