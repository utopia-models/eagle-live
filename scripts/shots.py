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
tmp = Path(tempfile.mkdtemp(prefix="vizier-shots-"))
(tmp / "speaker-script.md").write_text("# Demo\n\n## 1 · open\nYou asked for phone automation for your pool company.\nHere is a sample call: a leaking pump, sent to repair dispatch.\nOutside: your pool customer, who calls, and your office staff.\n")
env = {**os.environ, "VIZIER_DATA": str(tmp / "data"), "VIZIER_SPEAKER_SCRIPT": str(tmp / "speaker-script.md")}
srv = subprocess.Popen([sys.executable, str(ROOT / "server" / "vizier.py"), "--port", str(port)], env=env, cwd=ROOT / "server", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(60):
    try: socket.create_connection(("127.0.0.1", port), 0.2).close(); break
    except OSError: time.sleep(0.2)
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
