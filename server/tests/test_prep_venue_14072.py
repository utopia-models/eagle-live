"""UTO-14072 (Tyler, ask 9512: "it says bad venue on the prep sheet"): GET /prep listed a pack by its raw file name
("Innovative Solutions.json" -> venue "Innovative Solutions"), and opening it (GET /prep/<venue>) refused with 400 "bad venue".
Every listed venue is a slug that GET /prep/<venue>, /prep/next and /practice/start all open."""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepgen import stamp as _S  # noqa: E402  (UTO-23051: packs in the prep folder carry the generator's stamp)
from server_fixture import vz, run  # noqa: F401,E402

PACK = {"title": "Innovative Solutions", "questions": [{"q": "Why us?", "a": "STAR"}]}


def _packs(d):
    pd = d / "data" / "prep"
    pd.mkdir(parents=True)
    (pd / "Innovative Solutions.json").write_text(json.dumps(_S.stamp(PACK)))
    (pd / "3y-health.member-of-technical-staff-buenos-aires-remote-screen.json").write_text(json.dumps(_S.stamp({**PACK, "title": "3Y Health"})))
    (pd / "alignerr.json").write_text(json.dumps(_S.stamp({**PACK, "title": "Alignerr"})))
    return pd


def test_every_listed_venue_opens(vz, monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_SHIPPED_PREP", "/nonexistent")
    v, d = vz
    _packs(d)

    async def f(c):
        lst = await (await c.get("/prep")).json()
        opened = {}
        for row in lst["packs"]:
            for base in ("/prep/", "/api/eagle-live/prep/"):
                r = await c.get(base + row["venue"])
                opened[base + row["venue"]] = (r.status, (await r.json()).get("title"))
        raw = await c.get("/prep/Innovative%20Solutions")
        trav = await c.get("/prep/..%2F..%2Fetc%2Fpasswd")
        return lst, opened, (raw.status, (await raw.json()).get("venue")), trav.status
    lst, opened, raw, trav = run(v, f)
    venues = [r["venue"] for r in lst["packs"]]
    assert "innovative-solutions" in venues and "alignerr" in venues and len(venues) == 3, venues
    for path, (status, title) in opened.items():
        assert status == 200 and title, (path, status)
    assert raw == (200, "innovative-solutions")   # an app that cached the old raw name still opens it
    assert trav == 404


def test_next_and_practice_use_the_same_venue(vz, monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_SHIPPED_PREP", "/nonexistent")
    v, d = vz
    _packs(d)
    import practice_live as pl
    now = dt.datetime(2026, 12, 11, 15, 0, tzinfo=dt.timezone.utc)
    ev = [{"summary": "Interview: Innovative Solutions phone call", "start": "2026-12-11T18:00:00Z", "end": "2026-12-11T18:30:00Z"}]
    venues = {pl.venue_of(f.stem): "Innovative Solutions" for f in (d / "data" / "prep").glob("Innov*.json")}
    n = pl.next_interview(ev, now, venues)
    assert n["venue"] == "innovative-solutions"
    assert pl.load_pack("innovative-solutions")["title"] == "Innovative Solutions"
    assert pl.load_pack("../alignerr") is not None and pl.load_pack("") is None and pl.load_pack("nope") is None


def test_venue_of():
    import practice_live as pl
    assert pl.venue_of("Innovative Solutions") == "innovative-solutions"
    assert pl.venue_of("alignerr") == "alignerr"
    assert pl.venue_of("a.b") == "a-b"
    assert len(pl.venue_of("x" * 80)) == 41
    assert pl.venue_of("..") == "" and pl.venue_of("") == ""
