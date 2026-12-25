"""UTO-11765: GET /prep lists the interview packs, GET /prep/<venue> returns one."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepgen import stamp as _S  # noqa: E402  (UTO-23051: packs in the prep folder carry the generator's stamp)
from server_fixture import vz, run  # noqa: F401,E402


def test_prep_list_and_pack(vz, monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_SHIPPED_PREP", "/nonexistent")
    v, d = vz
    pd = d / "data" / "prep"
    pd.mkdir(parents=True)
    pack = {"title": "Alignerr", "questions": [{"q": "Tell me about a bug", "a": "STAR story", "source": "https://github.com/x/y"}]}
    (pd / "alignerr.json").write_text(json.dumps(_S.stamp(pack)))
    (pd / "broken.json").write_text("{nope")

    async def f(c):
        lst = await (await c.get("/prep")).json()
        one = await (await c.get("/prep/alignerr")).json()
        miss = await c.get("/prep/terac")
        bad = await c.get("/prep/..%2Fx")
        return lst, one, miss.status, bad.status
    lst, one, miss, bad = run(v, f)
    assert lst["packs"] == [{"venue": "alignerr", "title": "Alignerr", "questions": 1}]
    assert one["venue"] == "alignerr" and one["questions"][0]["source"].startswith("https://")
    assert miss == 404 and bad in (400, 404)


def test_prep_empty(vz, monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_SHIPPED_PREP", "/nonexistent")
    v, _ = vz
    async def f(c):
        return await (await c.get("/prep")).json()
    assert run(v, f)["packs"] == []


def test_web_app_serves_dist_and_falls_back_to_shell(vz, monkeypatch):
    v, d = vz
    dist = d / "dist"
    (dist / "_expo").mkdir(parents=True)
    (dist / "index.html").write_text("<html>shell</html>")
    (dist / "_expo" / "a.js").write_text("x=1")
    monkeypatch.setenv("EAGLE_LIVE_WEB_DIST", str(dist))
    import importlib
    v = importlib.reload(v)

    async def f(c):
        a = await c.get("/app/")
        b = await c.get("/app/_expo/a.js")
        t = await c.get("/app/prep")
        up = await c.get("/app/..%2F..%2Fetc%2Fpasswd")
        return (a.status, await a.text()), (b.status, b.content_type), await t.text(), await up.text()
    a, b, t, up = run(v, f)
    assert a == (200, "<html>shell</html>") and b[0] == 200 and "javascript" in b[1]
    assert t == "<html>shell</html>" and up == "<html>shell</html>"
