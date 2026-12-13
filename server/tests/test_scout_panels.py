"""the deployment's issue 13798 ("Scout == Eagle Live"): a desk opens from Eagle Live, and
the team's status shows in Eagle Live. The server side: /desks lists
and opens desks through two commands, /agents summarizes a directory of liveness files. Nothing configured = the panel
says so (never a made-up value)."""
import asyncio
import importlib
import json
import os
import sys
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
PY = sys.executable


def load(tmp_path, monkeypatch, **env):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path))
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import eagle_live
    return importlib.reload(eagle_live)


def test_settings_is_read_only_and_has_no_voice_agent(tmp_path, monkeypatch):
    vz = load(tmp_path, monkeypatch)

    async def go():
        async with TestClient(TestServer(vz.make_app())) as c:
            return await (await c.get("/settings")).json(), (await c.post("/settings", json={"voice": "next"})).status
    s, post = asyncio.run(go())
    assert s == {"call_live": False} and post == 405


def test_nothing_configured_says_so(tmp_path, monkeypatch):
    vz = load(tmp_path, monkeypatch)

    async def go():
        async with TestClient(TestServer(vz.make_app())) as c:
            return [await (await c.get(p)).json() for p in ("/desks", "/agents")]
    d, a = asyncio.run(go())
    assert d["configured"] is False and a["configured"] is False


def test_desks_list_and_open_only_a_listed_desk(tmp_path, monkeypatch):
    listing = tmp_path / "desks.json"
    listing.write_text(json.dumps([{"id": "upwork", "name": "Upwork", "agent": "upwork"},
                                   {"id": "cold-apps", "name": "Cold applications", "agent": "jobs"}]))
    opened = tmp_path / "opened.txt"
    vz = load(tmp_path, monkeypatch, EAGLE_LIVE_DESKS_CMD=f"cat {listing}",
              EAGLE_LIVE_DESK_OPEN_CMD=f"{PY} -c \"import sys; open('{opened}', 'a').write(sys.argv[1])\" {{id}}")

    async def go():
        async with TestClient(TestServer(vz.make_app())) as c:
            lst = await (await c.get("/desks")).json()
            ok = await c.post("/desks/open", json={"id": "upwork"})
            bad = await c.post("/desks/open", json={"id": "upwork; rm -rf /"})
            return lst, ok.status, bad.status
    lst, ok, bad = asyncio.run(go())
    assert [d["id"] for d in lst["desks"]] == ["upwork", "cold-apps"]
    assert ok == 200 and opened.read_text() == "upwork"
    assert bad == 404, "an id not in the list never reaches the command"


def test_agents_summarize_each_liveness_file(tmp_path, monkeypatch):
    d = tmp_path / "usage"
    d.mkdir()
    (d / "upwork.json").write_text(json.dumps({"agent": "upwork", "liveness": {
        "health": "green", "healthAt": "2026-11-15T20:03:28Z", "healthReasons": [],
        "externalEvent": "Upwork: a client reply"}}))
    (d / "jobs.json").write_text(json.dumps({"agent": "jobs", "fetchedAt": "2026-11-15T20:00:00Z"}))
    (d / "broken.json").write_text("{not json")
    vz = load(tmp_path, monkeypatch, EAGLE_LIVE_AGENTS_DIR=str(d))

    async def go():
        async with TestClient(TestServer(vz.make_app())) as c:
            return await (await c.get("/agents")).json()
    a = asyncio.run(go())
    rows = {r["agent"]: r for r in a["agents"]}
    assert set(rows) == {"upwork", "jobs"}
    assert rows["upwork"]["health"] == "green" and rows["upwork"]["doing"] == "Upwork: a client reply"
    assert rows["jobs"]["health"] == "unknown", "no liveness block: unknown, never green"


def test_speaker_script_spoken_lines_and_no_changed_marks(tmp_path, monkeypatch):
    f = tmp_path / "ts.md"
    f.write_text("# v9\n\nShape: x\n\n## Do not say\n- no\n\n## 1 · Roadmap\n[horus] cue\nI am going.\nSecond line.\n")
    vz = load(tmp_path, monkeypatch, EAGLE_LIVE_SPEAKER_SCRIPT=str(f))

    async def go():
        async with TestClient(TestServer(vz.make_app())) as c:
            a = await (await c.get("/speaker-script")).json()
            f.write_text(f.read_text().replace("Second line.", "Second line, edited."))
            return a, await (await c.get("/speaker-script")).json()
    a, b = asyncio.run(go())
    assert [l["text"] for l in a["sections"][0]["lines"]] == ["I am going.", "Second line."]
    assert all(l["changed"] is None for l in a["sections"][0]["lines"])
    ls = b["sections"][0]["lines"]
    assert ls[0]["changed"] is None and ls[1]["changed"] is None and ls[1]["text"] == "Second line, edited."
