"""UTO-14073: every venue GET /prep lists opens with GET /prep/<venue> (no "bad venue" on a listed pack)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepgen import stamp as _S  # noqa: E402  (UTO-23051: packs in the prep folder carry the generator's stamp)
from server_fixture import vz, run  # noqa: F401,E402


def test_long_listed_venue_opens(vz, monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_SHIPPED_PREP", "/nonexistent")
    v, d = vz
    pd = d / "data" / "prep"
    pd.mkdir(parents=True)
    name = "kyle-conte-innovative-solutions-2026-12-11"
    assert len(name) > 41
    (pd / f"{name}.json").write_text(json.dumps(_S.stamp({"title": "Kyle Conte, Innovative Solutions",
                                                 "questions": [{"q": "Tell me about yourself", "a": "story", "source": "bank"}]})))
    (pd / "Bad.Name.json").write_text(json.dumps({"title": "x", "questions": []}))

    async def f(c):
        lst = await (await c.get("/prep")).json()
        opened = [await c.get("/prep/" + r["venue"]) for r in lst["packs"]]
        trav = await c.get("/prep/..%2Fx")
        return lst, [(r.status, await r.json()) for r in opened], trav.status
    lst, opened, trav = run(v, f)
    assert lst["packs"] and len(opened) == len(lst["packs"])
    assert all(s == 200 and j["ok"] for s, j in opened)  # every listed pack opens, the 42-char one included
    assert "Kyle Conte, Innovative Solutions" in [j["title"] for _, j in opened]
    assert trav in (400, 404)
