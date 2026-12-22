"""Spec 002 T001/T008: any fleet agent makes the same writes with the same credential: load a script, edit it, move the queue past a pin,
post a Calls-tab bullet, edit the after-call, ask for a prep. Every call answers 2xx (a prep with no company answers 400, never 403/409).

  pytest server/tests/test_agent_access.py                         scratch server, agents eagle and kimi
  EAGLE_LIVE_URL=http://127.0.0.1:PORT EAGLE_LIVE_WRITE_SECRET_FILE=... AGENT=kimi python3 server/tests/test_agent_access.py
      the same steps against a running server (use a scratch one: it moves the prompter)."""
import asyncio, importlib, os, sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SRC = "agent-access-test"


def script(n, extra=""):
    return f"# Speaker script: access {n}\n## [Reader] Intro\nhello {n}\nsecond line {n}{extra}\n"


def item(n, extra=""):
    return {"id": f"access-{n}", "title": f"Access {n}", "text": script(n, extra), "meta": {"frame": "face_only"}}


async def exercise(post, get):
    """post(path, body, force_header?) -> (status, json); get(path) -> json. Returns the list of (step, status) and asserts none is a refusal."""
    out = []

    async def step(name, path, body, ok=(200,)):
        st, j = await post(path, body)
        out.append((name, st))
        assert st in ok, f"{name}: {path} answered {st} {j}"
        return j
    await step("load", "/queue", {"source": SRC, "items": [item(1), item(2), item(3)]})
    await step("edit", "/queue", {"source": SRC, "items": [item(2, "\nthird line 2")]})
    q = await get("/queue?texts=1")
    assert "third line 2" in next(i for i in q["items"] if i["id"] == "access-2")["text"]
    await step("pin", "/queue/pin", {"id": "access-2"})
    st, _ = await post("/queue", {"source": SRC, "items": [item(4)]})
    assert st == 409                                         # a pin holds against a plain write
    await step("pin override", "/queue", {"source": SRC, "items": [item(4)], "force": True})
    assert (await get("/queue"))["pin"] is None
    await step("pin again", "/queue/pin", {"id": "access-4"})
    await step("go past a pin", "/queue/go", {"id": "access-4", "force": True})
    assert (await get("/queue"))["pin"] is None
    await step("bullet", "/bullets", {"bullets": ["a bullet from an agent"], "for": "agent access test"})
    await step("after-call", "/calls/postcall", {"summary": "agent access test", "followup": "sent"})
    j = await step("prep", "/prep/generate", {}, ok=(202, 400, 409))   # the secret is accepted (not 403); with no company or profile it answers about the request
    assert out[-1][1] != 409 or "profile" in str(j)
    await step("clean up", "/queue", {"source": SRC, "replace": True, "items": [], "force": True})
    return out


@pytest.mark.parametrize("agent", ["eagle", "kimi"])
def test_any_agent_loads_edits_pins_bullets_and_after_call(tmp_path, monkeypatch, agent):
    from aiohttp.test_utils import TestClient, TestServer
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    (tmp_path / "secret").write_text("s3cret\n")
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("EAGLE_LIVE_SPEAKER_SCRIPT", str(tmp_path / "speaker-script.md"))
    monkeypatch.setenv("EAGLE_LIVE_WRITE_SECRET_FILE", str(tmp_path / "secret"))
    import eagle_live
    v = importlib.reload(eagle_live)
    v.CALLS["active"] = True
    H = {"X-Eagle-Live-Write": "s3cret", "X-Eagle-Live-Agent": agent}

    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            async def post(path, body):
                r = await c.post(path, json=body, headers=H)
                return r.status, await r.json()

            async def get(path):
                return await (await c.get(path)).json()
            return await exercise(post, get)
    assert len(asyncio.run(go())) == 10


async def live():
    import aiohttp
    url = os.environ.get("EAGLE_LIVE_URL", "http://127.0.0.1:18787").rstrip("/")
    secret = Path(os.path.expanduser(os.environ["EAGLE_LIVE_WRITE_SECRET_FILE"])).read_text().strip()
    H = {"X-Eagle-Live-Write": secret, "X-Eagle-Live-Agent": os.environ.get("AGENT") or os.environ.get("USER", "agent")}
    async with aiohttp.ClientSession() as s:
        async def post(path, body):
            async with s.post(url + path, json=body, headers=H) as r:
                return r.status, await r.json()

        async def get(path):
            async with s.get(url + path) as r:
                return await r.json()
        await post("/calls/start", {"title": "agent access test"})      # the bullet needs an open call (pytest opens one in-process)
        for name, st in await exercise(post, get):
            print(f"{name}: {st}")
    print("ok")


if __name__ == "__main__":
    asyncio.run(live())
