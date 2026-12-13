"""Providers (UTO-12570): practice runs on a standalone machine, with no fleet calendar script and no outside STT venv.
The calendar is whatever EAGLE_LIVE_CALENDAR names (ICS, JSON, command, connector pack; none by default) and the STT is the bundled
faster-whisper worker found in $EAGLE_LIVE_DATA/stt-venv, or a BYOK OpenAI-compatible endpoint."""
import asyncio, datetime as dt, json, os, stat, sys, wave, io
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_calls import load, run  # noqa: E402

import providers  # noqa: E402

SERVER = Path(__file__).resolve().parents[1]


@pytest.fixture
def vz(tmp_path, monkeypatch):
    v = load(tmp_path, monkeypatch)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))           # no ~/.cache venv of any kind
    monkeypatch.setenv("EAGLE_LIVE_NO_SYSTEMD_RUN", "1")
    for k in ("OPENAI_API_KEY",):
        monkeypatch.delenv(k, raising=False)
    import practice_live as pl
    pl._STT.clear(); pl._CAL.update(t=0, events=None, ok_t=0.0, err="", busy=False)
    yield v, tmp_path, monkeypatch, pl
    pl._STT.clear(); pl._CAL.update(t=0, events=None, ok_t=0.0, err="", busy=False)


def _ics(events: list[tuple[str, str, str]], extra: str = "") -> str:
    body = "".join(f"BEGIN:VEVENT\r\nUID:{i}@x\r\nSUMMARY:{s}\r\nDTSTART:{a}\r\nDTEND:{b}\r\nEND:VEVENT\r\n" for i, (s, a, b) in enumerate(events))
    return f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{body}{extra}END:VCALENDAR\r\n"


def _z(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def test_no_fleet_paths_in_practice():
    src = (SERVER / "practice_live.py").read_text() + (SERVER / "providers.py").read_text() + (SERVER / "practice_stt.py").read_text()
    for marker in ("utopia-fleet", "fleet_calendar", "eagle-ears", "FLEET_CAL"):
        assert marker not in src, marker


def test_default_is_no_calendar_and_local_stt(monkeypatch):
    for k in ("EAGLE_LIVE_CALENDAR", "EAGLE_LIVE_CAL_CMD", "EAGLE_LIVE_CAL_EVENTS_FILE", "EAGLE_LIVE_STT"):
        monkeypatch.delenv(k, raising=False)
    assert providers.calendar_spec() is None and providers.calendar_kind() == "none" and providers.stt_kind() == "local"


@pytest.mark.parametrize("val,want", [
    ("ics:/x/cal.ics", ("ics", "/x/cal.ics")), ("https://c.example/basic.ics", ("ics", "https://c.example/basic.ics")),
    ("webcal://c.example/feed", ("ics", "webcal://c.example/feed")), ("/x/ev.json", ("json", "/x/ev.json")),
    ("cmd:tool events {start} {end}", ("cmd", "tool events {start} {end}")), ("/x/pack.py", ("module", "/x/pack.py")),
    ("none", None), ("off", None), ("", None)])
def test_calendar_spec_forms(monkeypatch, val, want):
    for k in ("EAGLE_LIVE_CAL_CMD", "EAGLE_LIVE_CAL_EVENTS_FILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("EAGLE_LIVE_CALENDAR", val)
    assert providers.calendar_spec() == want


def test_legacy_vars_still_win(monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_CALENDAR", "ics:/x.ics")
    monkeypatch.setenv("EAGLE_LIVE_CAL_CMD", "off")
    assert providers.calendar_spec() is None
    monkeypatch.setenv("EAGLE_LIVE_CAL_EVENTS_FILE", "/e.json")
    assert providers.calendar_spec() == ("json", "/e.json")


def test_invalid_calendar_refuses_capture_never_guesses(vz):
    v, tmp, mp, pl = vz
    mp.setenv("EAGLE_LIVE_CALENDAR", "carrier-pigeon")
    async def f(c):
        r = await c.post("/practice/start", json={"venue": "alignerr", "n": 1})
        p = await (await c.get("/practice/providers")).json()
        return r.status, await r.json(), p
    st, j, p = run(v, f)
    assert st == 409 and "calendar unreadable" in j["error"] and p["calendar"] == "invalid"


def test_parse_ics_tz_allday_cancelled_folded_duration():
    text = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:AI interview\\, round 1 with \r\n Acme\r\nDTSTART;TZID=Africa/Cairo:20261210T150000\r\n"
            "DURATION:PT45M\r\nBEGIN:VALARM\r\nSUMMARY:not me\r\nEND:VALARM\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nSUMMARY:Holiday\r\nDTSTART;VALUE=DATE:20261211\r\nDTEND;VALUE=DATE:20261212\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nSUMMARY:Gone\r\nSTATUS:CANCELLED\r\nDTSTART:20261210T100000Z\r\nDTEND:20261210T110000Z\r\nEND:VEVENT\r\n"
            "END:VCALENDAR\r\n")
    a, b, c = providers.parse_ics(text)
    assert a["summary"] == "AI interview, round 1 with Acme" and not a["all_day"]
    s, e = dt.datetime.fromisoformat(a["start"]), dt.datetime.fromisoformat(a["end"])
    assert s.astimezone(dt.timezone.utc).hour == 13 and (e - s) == dt.timedelta(minutes=45)
    assert b["all_day"] and c["status"] == "cancelled"


def test_ics_calendar_drives_policy_and_next(vz):
    """The Check: practice runs against an ICS calendar the user configured (no fleet script): an 'AI interview' on now refuses,
    and /prep/next reads the same feed."""
    v, tmp, mp, pl = vz
    now = dt.datetime.now(dt.timezone.utc)
    cal = tmp / "cal.ics"
    mp.setenv("EAGLE_LIVE_CALENDAR", f"ics:{cal}")
    cal.write_text(_ics([("AI interview: Acme", _z(now - dt.timedelta(minutes=5)), _z(now + dt.timedelta(minutes=25)))]))
    async def f(c):
        return (await c.post("/practice/start", json={"venue": "alignerr", "n": 1})).status
    assert run(v, f) == 409
    cal.write_text(_ics([("Interview: Alignerr", _z(now + dt.timedelta(hours=3)), _z(now + dt.timedelta(hours=4))),
                         ("Old one", _z(now - dt.timedelta(days=30)), _z(now - dt.timedelta(days=30, hours=-1)))]))
    pl._CAL.update(t=0, events=None, ok_t=0.0)
    async def g(c):
        s = await c.post("/practice/start", json={"venue": "alignerr", "n": 1})
        n = await (await c.get("/prep/next")).json()
        return s.status, n
    st, n = run(v, g)
    assert st == 200 and n["calendar"] == "ok" and n["next"]["venue"] == "alignerr"


def test_no_calendar_means_practice_allowed_and_honest_next(vz):
    v, *_ = vz
    async def f(c):
        s = await c.post("/practice/start", json={"venue": "alignerr", "n": 1})
        return s.status, await (await c.get("/prep/next")).json()
    st, n = run(v, f)
    assert st == 200 and n["next"] is None and n["calendar"] == "unreadable" and "no calendar source" in n["error"]


def test_connector_pack_module(vz):
    v, tmp, mp, pl = vz
    now = dt.datetime.now(dt.timezone.utc)
    pack = tmp / "tenant_pack.py"
    pack.write_text("import datetime as dt\nasync def events(start, end):\n"
                    "    n = dt.datetime.now(dt.timezone.utc)\n"
                    "    return [{'summary': 'AI interview: pack', 'start': (n - dt.timedelta(minutes=1)).isoformat(),"
                    " 'end': (n + dt.timedelta(minutes=30)).isoformat()}]\n")
    mp.setenv("EAGLE_LIVE_CALENDAR", f"module:{pack}")
    async def f(c):
        r = await c.post("/practice/start", json={"venue": "alignerr", "n": 1})
        return r.status, await r.json()
    st, j = run(v, f)
    assert st == 409 and "AI interview: pack" in j["error"]


def _fake_bundled_venv(data: Path) -> None:
    """A stand-in for $EAGLE_LIVE_DATA/stt-venv/bin/python: speaks the practice_stt.py --serve protocol without the model."""
    b = data / "stt-venv" / "bin"
    b.mkdir(parents=True)
    worker = data / "fake_worker.py"
    worker.write_text("import json, sys, os\nargs = sys.argv[1:]\nassert args[0].endswith('practice_stt.py') and '--serve' in args\n"
                      "model = args[args.index('--model') + 1]\nprint(json.dumps({'ready': True}), flush=True)\n"
                      "for line in sys.stdin:\n    q = json.loads(line)\n    n = os.path.getsize(q['path'])\n"
                      "    print(json.dumps({'text': f'heard {n} bytes with {model}', 'duration': n / 32000}), flush=True)\n")
    py = b / "python"
    py.write_text(f"#!/bin/sh\nexec {sys.executable} {worker} \"$@\"\n")
    py.chmod(py.stat().st_mode | stat.S_IEXEC)


def test_bundled_local_stt_end_to_end(vz):
    """The Check: an audio answer is transcribed by the bundled STT ($EAGLE_LIVE_DATA/stt-venv), with no ~/.cache venv anywhere."""
    v, tmp, mp, pl = vz
    mp.setattr(providers, "_has_faster_whisper", lambda: False)
    mp.setenv("EAGLE_LIVE_STT_MODEL", "tiny.en")
    _fake_bundled_venv(pl.DATA)
    assert not (tmp / "home" / ".cache").exists()
    async def f(c):
        p = await (await c.get("/practice/providers")).json()
        s = await (await c.post("/practice/start", json={"venue": "alignerr", "n": 1})).json()
        q = s["questions"][0]["id"]
        r = await c.post(f"/practice/{s['id']}/answer?q={q}&wait=1", data=b"\0" * 64000, headers={"Content-Type": "audio/wav"})
        out = p, r.status, await r.json()
        w = pl.stt_provider()   # stop the worker inside the loop that started it
        w.p.stdin.close(); await w.p.wait()
        return out
    p, st, j = run(v, f)
    assert p == {"ok": True, "calendar": "none", "stt": "local", "stt_ready": True}
    assert st == 200 and j["ok"] and j["card"]["length_s"] == 2.0


def test_no_stt_installed_says_how_to_fix(vz):
    v, tmp, mp, pl = vz
    mp.setattr(providers, "_has_faster_whisper", lambda: False)
    async def f(c):
        p = await (await c.get("/practice/providers")).json()
        s = await (await c.post("/practice/start", json={"venue": "alignerr", "n": 1})).json()
        q = s["questions"][0]["id"]
        r = await c.post(f"/practice/{s['id']}/answer?q={q}&wait=1", data=b"RIFFxx", headers={"Content-Type": "audio/wav"})
        return p, r.status, await r.json()
    p, st, j = run(v, f)
    assert p["stt_ready"] is False and st == 502 and "setup-stt.sh" in j["error"]


def test_stt_off_keeps_typed_answers(vz):
    v, tmp, mp, pl = vz
    mp.setenv("EAGLE_LIVE_STT", "off")
    async def f(c):
        s = await (await c.post("/practice/start", json={"venue": "alignerr", "n": 1})).json()
        q = s["questions"][0]["id"]
        t = await c.post(f"/practice/{s['id']}/answer?q={q}", json={"text": "I built it and cut it to 40 ms.", "duration_s": 30})
        return t.status
    assert run(v, f) == 200


def test_openai_compatible_byok(tmp_path, monkeypatch):
    got = {}
    async def handler(req):
        got["auth"] = req.headers.get("Authorization")
        form = await req.post()
        f = form["file"]
        got.update(model=form["model"], name=f.filename, head=f.file.read(4))
        return web.json_response({"text": " hello there ", "duration": 9.9})
    app = web.Application(); app.router.add_post("/v1/audio/transcriptions", handler)
    pcm = tmp_path / "a.0.pcm"; pcm.write_bytes(b"\1\0" * 32000)   # 2 s
    monkeypatch.setenv("EAGLE_LIVE_STT", "openai"); monkeypatch.setenv("EAGLE_LIVE_STT_API_KEY", "k-test")
    monkeypatch.delenv("EAGLE_LIVE_STT_MODEL", raising=False)
    async def go():
        async with TestServer(app) as srv:
            monkeypatch.setenv("EAGLE_LIVE_STT_URL", str(srv.make_url("/v1/audio/transcriptions")))
            p = providers.make_stt(lambda: tmp_path, lambda *c: list(c))
            return p.ready(), await p.run(pcm, True)
    ready, out = asyncio.run(go())
    assert ready and out == {"text": "hello there", "duration": 2.0}
    assert got["auth"] == "Bearer k-test" and got["model"] == "whisper-1" and got["name"] == "a.0.wav" and got["head"] == b"RIFF"


def test_pcm_to_wav_roundtrip():
    w = wave.open(io.BytesIO(providers.pcm_to_wav(b"\0\0" * 160)))
    assert (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (1, 2, 16000, 160)
