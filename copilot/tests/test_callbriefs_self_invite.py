"""Spec 004 (eagle-live specs/004-one-prep-file, FR-004): on 12-22 "Interview with Roboflow" sat on Tyler's calendar with no
other attendee on the invite (he added it himself), so calendar_calls dropped it and no brief or pack was built. A call the
scorer keeps by keyword (interview, call, screen) is a call even when Tyler is its only attendee."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import briefs as cb  # noqa: E402

NOW = dt.datetime(2026, 12, 22, 12, 0, tzinfo=dt.timezone.utc)


def ev(summary, attendees=()):
    s = (NOW + dt.timedelta(hours=2)).isoformat()
    e = (NOW + dt.timedelta(hours=2, minutes=30)).isoformat()
    return {"id": summary[:8], "iCalUID": summary, "summary": summary, "start": {"dateTime": s}, "end": {"dateTime": e},
            "attendees": list(attendees)}


def fake(items):
    return lambda *a, **k: (200, {"items": items})


def test_self_only_interview_is_a_call(monkeypatch):
    monkeypatch.setattr(cb.cd, "CALENDARS", ["dev@example.com"])
    got, errors = cb.calendar_calls(NOW, call=fake([ev("Interview with Roboflow")]))
    assert errors == [] and [g["summary"] for g in got] == ["Interview with Roboflow"]


def test_self_only_errand_is_still_not_a_call(monkeypatch):
    monkeypatch.setattr(cb.cd, "CALENDARS", ["dev@example.com"])
    got, _ = cb.calendar_calls(NOW, call=fake([ev("Gym"), ev("Pick up groceries")]))
    assert got == []
