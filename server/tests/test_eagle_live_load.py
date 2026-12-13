"""Ask 8504 (the reader 2026-12-09): "I don't want read-only drafts in Eagle Live. I want to see the actual script so that like I can read it
and then just start ripping videos whenever." scripts/eagle-live-load puts script files (a copy-draft v1 with `copied_from:` front matter, plain
prose) into the record queue as ordinary items: ready, counted, reached by Next, shown with every spoken line, recordable. End to end: the
real server in a subprocess and the real CLI."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EAGLE_LIVE = ROOT / "server" / "eagle_live.py"
LOAD = ROOT / "scripts" / "eagle-live-load"

UPWORK = """---
title: Hunt VSL · Upwork v1
type: Hunt VSL · Upwork
copied_from: kit/engineer-presentation-spec-1209.md#upwork
reviewer: copy-reviewer PASS
---
# Hunt VSL · Upwork v1
## [Tyler] Hook
Hi, I'm Tyler. I already built a working version of what you posted.
> Coach: smile, slow down
## [Tyler] Demo
Here it is running. You can click through every screen.
[show] demo url
"""

PROSE = """# Roost Teardown v1
I took your live site apart this morning.
Here are three things I would change first.
"""


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture
def server(tmp_path):
    port = free_port()
    (tmp_path / "secret").write_text("s3cret\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("EAGLE_LIVE_")}
    env.update(EAGLE_LIVE_DATA=str(tmp_path / "data"), EAGLE_LIVE_SPEAKER_SCRIPT=str(tmp_path / "speaker-script.md"),
               EAGLE_LIVE_WRITE_SECRET_FILE=str(tmp_path / "secret"))
    p = subprocess.Popen([sys.executable, str(EAGLE_LIVE), "--host", "127.0.0.1", "--port", str(port)], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(url + "/health", timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    yield url, tmp_path
    p.kill()
    p.wait()


def run_load(url, tmp_path, *args):
    env = {**os.environ, "EAGLE_LIVE_URL": url, "EAGLE_LIVE_WRITE_SECRET_FILE": str(tmp_path / "secret")}
    return subprocess.run([sys.executable, str(LOAD), *args], env=env, capture_output=True, text=True, timeout=60)


def get(url, path):
    with urllib.request.urlopen(url + path, timeout=5) as r:
        return json.loads(r.read())


def test_scripts_load_as_real_recordable_scripts_not_drafts(server):
    url, tmp = server
    (tmp / "hunt-vsl-upwork-v1.md").write_text(UPWORK)
    (tmp / "roost-teardown-v1.md").write_text(PROSE)
    r = run_load(url, tmp, str(tmp / "hunt-vsl-upwork-v1.md"), str(tmp / "roost-teardown-v1.md"), "--source", "stacks", "--go")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    by = {x["id"]: x for x in out["loaded"]}
    assert set(by) == {"hunt-vsl-upwork-v1", "roost-teardown-v1"}
    assert all(x["state"] == "ready" for x in out["loaded"])                  # ready to record, never a held or draft row
    assert out["ready"] == 2 and out["showing"] == "hunt-vsl-upwork-v1"
    assert by["hunt-vsl-upwork-v1"]["spoken_lines"] == 2 and by["roost-teardown-v1"]["spoken_lines"] == 2
    assert by["hunt-vsl-upwork-v1"]["copied_from"] == "kit/engineer-presentation-spec-1209.md#upwork"

    # the VSLs tab reads the actual script: every spoken line, and none of the metadata or coaching
    sp = get(url, "/speaker-script")
    shown = [l["text"] for s in sp["sections"] for l in s["lines"]]
    assert shown == ["Hi, I'm Tyler. I already built a working version of what you posted.",
                     "Here it is running. You can click through every screen."]
    q = get(url, "/queue")
    meta = next(i for i in q["items"] if i["id"] == "hunt-vsl-upwork-v1")["meta"]
    assert meta["copied_from"].startswith("kit/") and meta["reviewer"] == "copy-reviewer PASS" and meta["type"] == "Hunt VSL · Upwork"

    # Next reaches the prose script and shows it in full; R-to-record marks it like any other take
    req = urllib.request.Request(url + "/queue/go", data=json.dumps({"step": 1}).encode(), headers={"Content-Type": "application/json"})
    assert json.loads(urllib.request.urlopen(req, timeout=5).read())["current"] == "roost-teardown-v1"
    sp = get(url, "/speaker-script")
    assert [l["text"] for s in sp["sections"] for l in s["lines"]] == ["I took your live site apart this morning.",
                                                                       "Here are three things I would change first."]
    req = urllib.request.Request(url + "/queue/mark", data=json.dumps({"id": "roost-teardown-v1", "state": "recorded"}).encode(),
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=5)
    assert get(url, "/queue")["ready"] == 1


def test_a_load_never_drops_another_sources_scripts(server):
    url, tmp = server
    (tmp / "a.md").write_text(PROSE)
    other = {"source": "oneshot", "items": [{"id": "upwork:x", "title": "X", "text": "## [Tyler] Intro\nhello there\n"}]}
    urllib.request.urlopen(urllib.request.Request(url + "/queue", data=json.dumps(other).encode(),
                                                  headers={"Content-Type": "application/json", "X-Eagle-Live-Write": "s3cret"}), timeout=5)
    assert run_load(url, tmp, str(tmp / "a.md")).returncode == 0
    assert {i["id"] for i in get(url, "/queue")["items"]} == {"upwork:x", "a"}


def test_refusals_are_reported_not_swallowed(server):
    url, tmp = server
    (tmp / "empty.md").write_text("---\ntitle: nothing to say\n---\n# Only a heading\n> a note\n")
    r = run_load(url, tmp, str(tmp / "empty.md"))
    assert r.returncode == 1 and "refused" in r.stderr and "spoken line" in r.stderr
    (tmp / "ok.md").write_text(PROSE)
    r = subprocess.run([sys.executable, str(LOAD), str(tmp / "ok.md")], capture_output=True, text=True, timeout=60,
                       env={**os.environ, "EAGLE_LIVE_URL": url, "EAGLE_LIVE_WRITE_SECRET_FILE": str(tmp / "no-such-secret")})
    assert r.returncode == 1 and "write secret" in r.stderr
    assert get(url, "/queue")["count"] == 0
    assert run_load(url, tmp).returncode == 2
