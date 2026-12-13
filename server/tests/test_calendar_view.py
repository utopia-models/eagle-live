"""The Calendar tab (UTO-13896): GET /calendar shows the user's own calendar inside Eagle Live, day by day, read only."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_calls import load, run  # noqa: E402

import calendar_view  # noqa: E402

UTC = dt.timezone.utc


@pytest.fixture
def vz(tmp_path, monkeypatch):
    v = load(tmp_path, monkeypatch)
    monkeypatch.setenv("EAGLE_LIVE_NO_SYSTEMD_RUN", "1")
    return v, tmp_path, monkeypatch


def _get(v, path):
    async def f(c):
        r = await c.get(path)
        return r.status, await r.json()
    return run(v, f)


def test_no_source_says_none_and_still_lays_out_the_days(vz):
    v, *_ = vz
    st, j = _get(v, "/calendar?days=3&tz=UTC")
    assert st == 200 and j["calendar"] == "none" and j["source"] == "none" and "EAGLE_LIVE_CALENDAR" in j["error"]
    assert [d["events"] for d in j["days"]] == [[], [], []] and j["days"][0]["today"] is True


def test_json_calendar_grouped_by_day_in_the_asked_zone(vz):
    v, tmp, mp = vz
    now = dt.datetime.now(UTC).replace(microsecond=0)
    today = now.date()
    t = lambda d, h, m=0: dt.datetime.combine(today + dt.timedelta(days=d), dt.time(h, m), UTC).isoformat()   # noqa: E731
    ev = [
        {"summary": "Coffee with Sam", "start": t(1, 15), "end": t(1, 16), "location": "Cafe Riche"},
        {"summary": "Dentist", "start": t(1, 9), "end": t(1, 9, 30)},
        {"summary": "Cancelled sync", "start": t(1, 10), "end": t(1, 11), "status": "cancelled"},
        {"summary": "Trip", "start": (today + dt.timedelta(days=2)).isoformat(), "end": (today + dt.timedelta(days=4)).isoformat(), "all_day": True},
        {"summary": "Far away", "start": t(20, 9), "end": t(20, 10)},
    ]
    (tmp / "cal.json").write_text(json.dumps(ev))
    mp.setenv("EAGLE_LIVE_CALENDAR", f"json:{tmp / 'cal.json'}")
    st, j = _get(v, f"/api/eagle-live/calendar?days=5&tz=UTC&from={today.isoformat()}")
    assert st == 200 and j["calendar"] == "ok" and j["source"] == "json" and j["tz"] == "UTC" and len(j["days"]) == 5
    d1 = j["days"][1]["events"]
    assert [e["summary"] for e in d1] == ["Dentist", "Coffee with Sam"]          # sorted by time, cancelled left out
    assert d1[0]["time"] == "09:00–09:30" and d1[1]["location"] == "Cafe Riche"
    assert [e["summary"] for e in j["days"][2]["events"]] == ["Trip"] and j["days"][2]["events"][0]["time"] == "all day"
    assert [e["summary"] for e in j["days"][3]["events"]] == ["Trip"] and j["days"][4]["events"] == []   # ends exclusive
    assert all(e["summary"] != "Far away" for d in j["days"] for e in d["events"])


def test_unreadable_source_says_so_never_guesses(vz):
    v, tmp, mp = vz
    mp.setenv("EAGLE_LIVE_CALENDAR", f"json:{tmp / 'missing.json'}")
    st, j = _get(v, "/calendar?days=2")
    assert st == 200 and j["calendar"] == "unreadable" and "FileNotFoundError" in j["error"] and len(j["days"]) == 2


def test_now_flag_and_cross_midnight():
    tz = UTC
    now = dt.datetime(2026, 12, 11, 23, 30, tzinfo=tz)
    ev = [{"summary": "Late call", "start": "2026-12-11T23:00:00+00:00", "end": "2026-12-12T01:00:00+00:00"}]
    days = calendar_view.shape(ev, dt.date(2026, 12, 11), 2, tz, now)
    a, b = days[0]["events"][0], days[1]["events"][0]
    assert a["now"] is True and a["time"] == "23:00–…" and b["time"] == "…–01:00" and days[0]["today"] is True
