import datetime as dt, sys, types
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import briefs as cb

NOW = dt.datetime(2026, 12, 19, 15, 0, tzinfo=dt.timezone.utc)

def brief(start_min, notes=""):
    s = NOW + dt.timedelta(minutes=start_min)
    return {"id": "evt1", "start": s.isoformat(), "end": (s + dt.timedelta(hours=1)).isoformat(), "notes": notes}

def test_arms_once_at_start(tmp_path, monkeypatch):
    monkeypatch.setenv("EAGLE_LISTEN_STATE", str(tmp_path))
    calls = []
    run = lambda a: calls.append(a) or types.SimpleNamespace(returncode=0, stdout="listening")
    assert cb.listen_when_call_starts([brief(2)], NOW, run)["listening"] == "evt1"
    assert calls == [["eagle-listen", "on", "evt1"]]
    assert cb.listen_when_call_starts([brief(2)], NOW, run)["already"] == "evt1"
    assert len(calls) == 1

def test_not_yet_and_no_ai(tmp_path, monkeypatch):
    monkeypatch.setenv("EAGLE_LISTEN_STATE", str(tmp_path))
    run = lambda a: (_ for _ in ()).throw(AssertionError("must not run"))
    assert cb.listen_when_call_starts([brief(20)], NOW, run) is None
    assert "skipped" in cb.listen_when_call_starts([brief(0, "Please: no AI notetakers")], NOW, run)
