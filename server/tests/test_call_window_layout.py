"""fleet#19180: on a phone the suggestion card is shown whole, above the transcript, and covers no line of it.

Renders the sample server (scripts/calls-demo.py, made-up calls) in WebKit. CI has no Playwright, so the test skips there;
run it where it is:  PLAYWRIGHT_NODE_MODULES=<node_modules with playwright> PLAYWRIGHT_BROWSERS_PATH=<browsers> pytest <this file>
"""
import json, os, shutil, signal, socket, subprocess, sys, time, urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_the_card_stays_above_the_transcript_on_a_phone(tmp_path):
    if not shutil.which("node"):
        pytest.skip("no node")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "calls-demo.py"), "--port", str(port)], cwd=tmp_path)
    try:
        for _ in range(100):
            assert server.poll() is None, "the sample server exited"
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5)
                break
            except OSError:
                time.sleep(0.1)
        run = subprocess.run(["node", str(Path(__file__).with_name("call_window_layout.mjs")), f"http://127.0.0.1:{port}",
                              *filter(None, [os.environ.get("CALL_WINDOW_SHOTS")])], capture_output=True, text=True, timeout=120)
    finally:
        server.send_signal(signal.SIGTERM)
        server.wait(10)
    if run.returncode == 77:
        pytest.skip(run.stdout.strip())
    assert run.returncode == 0, run.stderr
    wrong = []
    for r in json.loads(run.stdout):
        at = f"{r['page']} {r['width']}x{r['height']}"
        if r["covered"]:
            wrong.append(f"{at}: covered lines {r['covered']}")
        if not r["lines"] or not r["lastWhole"]:
            wrong.append(f"{at}: the newest line is not fully shown")
        if r["cardBottom"] > r["cardsBottom"] + 1:
            wrong.append(f"{at}: the card is cut, bottom {r['cardBottom']:.0f} > its pane {r['cardsBottom']:.0f}")
        if not r["sideBySide"] and r["cardBottom"] > r["lineTop"] + 1:
            wrong.append(f"{at}: card bottom {r['cardBottom']:.0f} > first transcript line top {r['lineTop']:.0f}")
    assert not wrong, "\n".join(wrong)
