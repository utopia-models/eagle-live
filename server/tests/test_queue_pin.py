"""The app's Pin button (fleet#11013, UTO-8279): POST /queue/pin (single-script mode) takes the display token as well as the write
secret, since the app holds only the token; while pinned the app's Next / arrows step the script's lines, never another script."""
from pathlib import Path

from test_queue import W, go, items, put, run, vz  # noqa: F401  (vz is the fixture)


def test_pin_takes_the_display_token_but_never_no_credential(vz):
    v, tmp = vz
    async def f(c):
        await put(c, items(1, 2))
        assert (await c.post("/queue/pin", json={"id": "job-2"})).status in (401, 403)
        r = await c.post("/queue/pin", json={"id": "job-2"}, headers=W)
        assert r.status == 200 and (await r.json())["pin"] == "job-2"
        assert (await go(c, id="job-1"))[0] == 409
        j = await (await c.post("/queue/pin", json={"id": None}, headers=W)).json()
        assert j["pin"] is None
    run(v, f)


def test_the_app_steps_lines_when_pinned():
    src = (Path(__file__).resolve().parents[2] / "app" / "ui" / "app.html").read_text()
    assert 'id="qpin"' in src and 'api("queue/pin"' in src
    body = src[src.index("function queueGo(step)"):]
    assert body.index("if (queuePinned) { if (mode === \"tscript\") panelStep(") < body.index("performance.mark")
