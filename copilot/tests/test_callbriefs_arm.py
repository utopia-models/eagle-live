"""callbriefs arms Eagle Live for the call in progress or starting within 30 min; it never starts a call (Tyler 12-10: armed, you flip it)."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import briefs as cb  # noqa: E402

NOW = dt.datetime(2026, 12, 10, 9, 0, tzinfo=dt.timezone.utc)


def brief(title, start_min, dur=30):
    s = NOW + dt.timedelta(minutes=start_min)
    return {"id": title, "title": title, "start": s.isoformat(), "end": (s + dt.timedelta(minutes=dur)).isoformat(),
            "person": {"name": "Dana", "role": "ops"}, "company": "Acme", "goal": "close the pilot", "history": ["texted twice"],
            "questions": [{"q": "Price?", "a": "Thursday."}]}


def test_arms_the_call_starting_within_30_minutes_and_loads_the_brief():
    sent = []
    r = cb.arm_eagle_live([brief("later", 120), brief("soon", 20)], NOW, send=lambda b: sent.append(b) or {"ok": True})
    assert r == {"ok": True} and len(sent) == 1 and sent[0]["title"] == "soon"
    md = sent[0]["markdown"]
    assert md.startswith("# soon") and "## Goal" in md and "- texted twice" in md and "**Price?** Thursday." in md
    assert set(sent[0]) == {"title", "markdown"}   # no mode, no start: arming never begins listening


def test_arms_a_call_in_progress_and_nothing_when_none_is_near():
    assert cb.arm_eagle_live([brief("now", -10)], NOW, send=lambda b: b)["title"] == "now"
    assert cb.arm_eagle_live([brief("far", 90), brief("past", -90)], NOW, send=lambda b: b) is None
