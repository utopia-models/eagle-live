"""The hand-off (the user 2026-11-22): Down into [AI voice] -> POST /handoff runs EAGLE_LIVE_HANDOFF_CMD once per take;
POST /handoff {"done": true} (the voice agent's last line) stops the take through the /vsl switch."""
import asyncio, importlib, os, sys, time
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def vz(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    (tmp_path / "speaker-script.md").write_text("# T\n\n## [Host] Intro\nHi.\n\n## [AI voice] Architecture diagram\nHere it is.\n")
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("EAGLE_LIVE_SPEAKER_SCRIPT", str(tmp_path / "speaker-script.md"))
    monkeypatch.setenv("EAGLE_LIVE_HANDOFF_CMD", f"echo {{section}} {{line}} >> {tmp_path / 'ran.txt'}")
    state = tmp_path / "rec.on"
    monkeypatch.setenv("EAGLE_LIVE_VSL_STATE", str(state))
    monkeypatch.setenv("EAGLE_LIVE_VSL_START_CMD", f"touch {state}")
    monkeypatch.setenv("EAGLE_LIVE_VSL_STOP_CMD", f"rm -f {state}")
    import eagle_live
    return importlib.reload(eagle_live), tmp_path


def run(v, fn):
    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            return await fn(c)
    return asyncio.run(go())


async def settle(cond, s=3.0):
    t = time.time()
    while time.time() - t < s and not cond():
        await asyncio.sleep(0.05)


def test_state_reports_the_app_build(vz):
    """The app posts its build (build.rs: git sha) with the front tab; GET /state shows it, so a detector can compare the
    exe on the laptop with main without touching the laptop."""
    v, d = vz
    async def f(c):
        s0 = await (await c.get("/state")).json()
        await c.post("/state/front", json={"tab": "tscript", "build": {"sha": "ea3cb5239bfd", "version": "0.3.0", "built_at": 1795340000}})
        return s0, await (await c.get("/state")).json()
    s0, s1 = run(v, f)
    assert s0["app_build"] is None
    assert s1["app_build"]["sha"] == "ea3cb5239bfd" and s1["app_build"]["version"] == "0.3.0" and s1["front_tab"] == "tscript"
