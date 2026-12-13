#!/usr/bin/env python3
"""shots.py: headless screenshots of the /app/ web build at the laptop window (1084x590) and phone width (390x844), one PNG per tab, against a real server.
  python3 scripts/shots.py OUTDIR [tab ...]     needs: playwright + chromium (CHROMIUM=<path>), aiohttp"""
import os, socket, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
from playwright.sync_api import sync_playwright
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
tabs = sys.argv[2:] or ["Calls", "Prep", "Prompter", "Settings"]
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
tmp = Path(tempfile.mkdtemp(prefix="eagle-live-shots-"))
(tmp / "speaker-script.md").write_text("# Demo\n\n## 1 · open\nYou asked for phone automation for your pool company.\nHere is a sample call: a leaking pump, sent to repair dispatch.\nOutside: your pool customer, who calls, and your office staff.\n")
(tmp / "secret").write_text("shots-secret\n")
env = {**os.environ, "EAGLE_LIVE_DATA": str(tmp / "data"), "EAGLE_LIVE_SPEAKER_SCRIPT": str(tmp / "speaker-script.md"), "EAGLE_LIVE_WRITE_SECRET_FILE": str(tmp / "secret")}
srv = subprocess.Popen([sys.executable, str(ROOT / "server" / "eagle_live.py"), "--port", str(port)], env=env, cwd=ROOT / "server", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(60):
    try: socket.create_connection(("127.0.0.1", port), 0.2).close(); break
    except OSError: time.sleep(0.2)
import json, urllib.request
def post(path, body):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "X-Eagle-Live-Write": "shots-secret"})
    return urllib.request.urlopen(r).read()
if os.environ.get("SHOTS_CALL", "1") == "1":   # a real open call with a transcript and suggestions, so Calls shows the live layout
    post("/calls/start", {"title": "Dana Reyes, Alignerr phone screen"})
    post("/calls/transcript", {"speaker": "THEM", "text": "Tell me about a time you had to evaluate model outputs at scale.", "final": True})
    post("/calls/card", {"asked": "Older: ask about their review queue", "say": "Ask what their review queue looks like.", "next": "", "source": ""})
    post("/calls/card", {"asked": "Mention the pilot", "say": "Mention the 200-task pilot you ran.", "next": "", "source": ""})
    post("/calls/transcript", {"speaker": "ME", "text": "I built a rubric-based grader with spot checks.", "final": True})
    post("/calls/transcript", {"speaker": "THEM", "text": "How did you measure agreement between graders?", "final": True})
    post("/calls/card", {"asked": "How did you measure agreement between graders?", "say": "Lead with the rubric: three criteria, a 5% human audit, and the 91% agreement rate.", "next": "Then offer the pilot numbers.", "source": "story s3: grader pipeline"})
try:
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
        for name, vp in (("1084x590", {"width": 1084, "height": 590}), ("phone", {"width": 390, "height": 844})):
            pg = b.new_page(viewport=vp)
            pg.goto(f"http://127.0.0.1:{port}/app/"); pg.wait_for_selector("text=Calls", timeout=20000)
            for t in tabs:
                pg.get_by_role("tab", name=t).click(); time.sleep(0.8)
                pg.screenshot(path=str(out / f"{t.lower()}-{name}.png"))
        b.close()
finally:
    srv.terminate()
print(out)
