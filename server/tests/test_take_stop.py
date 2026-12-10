"""Take start/stop bugs: Arm + hand Start must still stop OBS on Stop; a Stop OBS refuses because it already stopped closes the take."""
import asyncio
import sys
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).parent))
import fake_obs  # noqa: E402
from test_loop import vz, run  # noqa: E402,F401


def test_arm_then_start_then_stop_stops_obs(vz):
    v, _ = vz
    async def go():
        obs = TestServer(fake_obs.make_app()); await obs.start_server()
        v.OBS_URL = f"ws://127.0.0.1:{obs.port}/"
        try:
            async with TestClient(TestServer(v.make_app())) as c:
                assert (await c.post("/take/arm", json={})).status == 200
                assert (await c.post("/take/start", json={})).status == 200
                r = await c.post("/take/stop", json={})
                assert r.status == 200
                assert "StopRecord" in obs.app["calls"] and obs.app["rec"] is False
                assert v.TAKE["active"] is False
        finally:
            await obs.close()
    run(go())
