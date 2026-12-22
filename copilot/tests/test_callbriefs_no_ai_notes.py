"""callbriefs hands Eagle Live the invite's own words when it arms a call, so an interview whose invite says "no AI" is armed off
(ask 9452, Tyler 12-10: "when there's like an interview that says like no AI, then like Eagle Live acts in a different way")."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import briefs as cb  # noqa: E402

NOW = dt.datetime(2026, 12, 10, 9, 0, tzinfo=dt.timezone.utc)


def brief(title, start_min, **k):
    s = NOW + dt.timedelta(minutes=start_min)
    return {"id": title, "title": title, "start": s.isoformat(), "end": (s + dt.timedelta(minutes=30)).isoformat(), **k}


def test_arm_carries_the_invite_notes():
    sent = []
    cb.arm_eagle_live([brief("Interview: Acme", 10, notes="Camera on. AI tools are not allowed.")], NOW, send=sent.append)
    assert sent[0]["notes"] == "Camera on. AI tools are not allowed." and sent[0]["title"] == "Interview: Acme"


def test_arm_without_notes_sends_no_notes_key():
    sent = []
    cb.arm_eagle_live([brief("Call with Corey", 10, notes="")], NOW, send=sent.append)
    assert "notes" not in sent[0]
