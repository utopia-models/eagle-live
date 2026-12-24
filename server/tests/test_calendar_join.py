"""UTO-13840: the Calendar tab's "Coming up" (GET /calendar/upcoming) and one-click Join (POST /calendar/join)."""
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


def _events():
    now = dt.datetime.now(UTC).replace(microsecond=0)
    at = lambda **kw: (now + dt.timedelta(**kw)).isoformat()   # noqa: E731
    return [
        {"id": "a1", "summary": "Client call", "start": at(minutes=30), "end": at(minutes=60),
         "conferenceData": {"entryPoints": [{"entryPointType": "phone", "uri": "tel:+1"}, {"entryPointType": "video", "uri": "https://meet.google.com/abc-defg-hij"}]},
         "attendees": [{"email": "me@x.io", "self": True, "responseStatus": "accepted"}, {"displayName": "Sam Lee", "email": "sam@c.io"}]},
        {"id": "a2", "summary": "Declined sync", "start": at(hours=2), "end": at(hours=3), "response": "declined"},
        {"id": "a3", "summary": "Focus time", "start": at(hours=4), "end": at(hours=5), "eventType": "focusTime"},
        {"id": "a4", "summary": "Out of office", "start": at(days=1), "end": at(days=2), "eventType": "outOfOffice"},
        {"id": "a5", "summary": "Zoom intro", "start": at(days=2), "end": at(days=2, hours=1), "location": "Join: https://acme.zoom.us/j/12345?pwd=x."},
        {"id": "a6", "summary": "Coffee", "start": at(days=3), "end": at(days=3, hours=1), "url": "https://calendar.google.com/event?eid=1"},
        {"id": "a7", "summary": "Past call", "start": at(hours=-3), "end": at(hours=-2)},
        {"id": "a8", "summary": "AI interview: Acme", "start": at(days=1, hours=1), "end": at(days=1, hours=2), "hangoutLink": "https://meet.google.com/zzz-zzzz-zzz"},
        {"id": "a9", "summary": "Too far", "start": at(days=12), "end": at(days=12, hours=1)},
    ]


def _src(vz):
    v, tmp, mp = vz
    (tmp / "cal.json").write_text(json.dumps(_events()))
    mp.setenv("EAGLE_LIVE_CALENDAR", f"json:{tmp / 'cal.json'}")
    return v


def _call(v, method, path, **kw):
    async def f(c):
        r = await getattr(c, method)(path, **kw)
        return r.status, await r.json()
    return run(v, f)


def test_upcoming_hides_declined_focus_ooo_past_and_far(vz):
    v = _src(vz)
    st, j = _call(v, "get", "/calendar/upcoming?tz=UTC")
    assert st == 200 and j["calendar"] == "ok"
    names = [e["summary"] for e in j["events"]]
    assert set(names) == {"Client call", "AI interview: Acme", "Zoom intro", "Coffee"}
    assert not {"Declined sync", "Focus time", "Out of office", "Past call", "Too far"} & set(names)
    assert [g["name"] for g in j["groups"]][0] in ("Today", "Tomorrow", "This week")


def test_join_url_resolution():
    f = calendar_view.join_url
    assert f({"conferenceData": {"entryPoints": [{"entryPointType": "video", "uri": "https://meet.google.com/a-b-c"}]}}) == "https://meet.google.com/a-b-c"
    assert f({"hangoutLink": "https://meet.google.com/q"}) == "https://meet.google.com/q"
    assert f({"location": "Join: https://acme.zoom.us/j/1?pwd=x."}) == "https://acme.zoom.us/j/1?pwd=x"
    assert f({"description": "link https://teams.microsoft.com/l/meetup-join/abc here"}).startswith("https://teams.microsoft.com/l/")
    assert f({"url": "https://calendar.google.com/event?eid=1"}) == ""      # the calendar's own page is not a meeting
    assert f({"summary": "Lunch"}) == ""


def test_join_arms_prep_and_starts_capture(vz):
    v = _src(vz)
    st, j = _call(v, "post", "/calendar/join", json={"id": "a1"})
    assert st == 200 and j["started"] is True and j["join_url"] == "https://meet.google.com/abc-defg-hij" and j["title"] == "Client call"
    st, s = _call(v, "get", "/calls/state")
    assert s["active"] is True and s["title"] == "Client call"
    assert "Sam Lee" in v.CALLS["briefs"]["a1"] and "Client call" in v.CALLS["briefs"]["a1"]


def test_join_keeps_a_hand_made_brief(vz):
    v = _src(vz)
    v.CALLS.setdefault("briefs", {})["a1"] = "MY PREP"
    _call(v, "post", "/calendar/join", json={"id": "a1"})
    assert v.CALLS["briefs"]["a1"] == "MY PREP"


def test_join_ai_interview_listens_like_any_call(vz):
    """#208 (Tyler 12-19): an 'AI interview' event opens its link and starts capture like every other call."""
    v = _src(vz)
    st, j = _call(v, "post", "/calendar/join", json={"id": "a8"})
    assert st == 200 and j["started"] is True and j["join_url"] == "https://meet.google.com/zzz-zzzz-zzz"
    assert v.CALLS["active"] is True


def test_join_unknown_event_is_404_and_another_open_call_is_not_clobbered(vz):
    v = _src(vz)
    assert _call(v, "post", "/calendar/join", json={"id": "nope"})[0] == 404
    _call(v, "post", "/calendar/join", json={"id": "a1"})
    st, j = _call(v, "post", "/calendar/join", json={"id": "a5"})
    assert j["started"] is False and "already open" in j["reason"] and v.CALLS["title"] == "Client call"
