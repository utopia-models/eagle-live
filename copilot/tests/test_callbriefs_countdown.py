"""UTO-22318 replay: Patronus 12-17 10:15 Cairo fires T-60 at 09:15, T-10 at 10:05 and the evening card 12-16 20:00, each once."""
import datetime as dt
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import briefs as cb  # noqa: E402

CAIRO = ZoneInfo("Africa/Cairo")
START = dt.datetime(2026, 12, 17, 10, 15, tzinfo=CAIRO)
CALL = {"id": "patronus1", "title": "Patronus AI interview", "start": START, "end": START + dt.timedelta(minutes=45),
        "where": "https://meet.google.com/abc-defg-hij", "people": [{"name": "Dana", "email": "d@patronus.ai"}], "notes": "Technical interview"}
PLAIN = {**CALL, "id": "chat", "title": "Catch up", "notes": ""}


def replay(tmp_path, monkeypatch, times):
    monkeypatch.setattr(cb, "ALERT_STATE", tmp_path / "sent.json")
    pushes, cards = [], []
    for t in times:
        cb.alert_countdown([CALL, PLAIN], t, push=lambda *a: pushes.append((t, a)), card=lambda *a: cards.append((t, a)))
    return pushes, cards


def test_each_stage_fires_once_at_its_time(tmp_path, monkeypatch):
    c = lambda d, h, m: dt.datetime(2026, 12, d, h, m, tzinfo=CAIRO)
    times = [c(16, 19, 50), c(16, 20, 0), c(16, 20, 10), c(17, 9, 5), c(17, 9, 15), c(17, 9, 25), c(17, 10, 0), c(17, 10, 5), c(17, 10, 10), c(17, 10, 20)]
    pushes, cards = replay(tmp_path, monkeypatch, times)
    assert [t for t, _ in cards] == [c(16, 20, 0)] and "Recommendation" in cards[0][1][1]
    pushes = [(t, a) for t, a in pushes if "Patronus" in a[0]]   # the plain call gets phone alerts too, never the evening card
    assert [(t, a[0].split(":")[0]) for t, a in pushes] == [(c(17, 9, 15), "T-60"), (c(17, 10, 5), "T-10")]
    assert "meet.google.com" in pushes[0][1][1] and "Dana" in pushes[0][1][1]
    # a second process reading the same state file sends nothing more
    cb.alert_countdown([CALL], c(17, 10, 6), push=lambda *a: 1 / 0, card=lambda *a: 1 / 0)


def test_late_pass_sends_only_t10_and_failures_retry(tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "ALERT_STATE", tmp_path / "sent.json")
    t = dt.datetime(2026, 12, 17, 10, 8, tzinfo=CAIRO)
    sent = []
    def boom(*a): raise RuntimeError("down")
    cb.alert_countdown([CALL], t, push=boom, card=boom)
    assert cb._alert_state() == {}
    cb.alert_countdown([CALL], t, push=lambda *a: sent.append(a[0]), card=boom)
    assert [s.split(":")[0] for s in sent] == ["T-10"]
