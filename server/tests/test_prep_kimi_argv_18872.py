"""fleet#18872: prep research never runs Kimi through sudo, and a prep that fails exits 1."""
import asyncio
import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from prep import build, research as rs, store  # noqa: E402


def env(monkeypatch, user, cmd=None):
    monkeypatch.setenv("USER", user)
    monkeypatch.delenv("EAGLE_LIVE_PREP_KIMI_CMD", raising=False)
    if cmd:
        monkeypatch.setenv("EAGLE_LIVE_PREP_KIMI_CMD", cmd)


def test_eagle_without_override_is_off(monkeypatch):
    env(monkeypatch, "eagle")
    with pytest.raises(rs.ResearchError) as e:
        rs.kimi_argv("p")
    assert "fleet#18872" in str(e.value) and "fleet#18873" in str(e.value)


def test_kimi_user_runs_kimi_directly(monkeypatch):
    env(monkeypatch, "kimi")
    argv = rs.kimi_argv("p")
    assert argv == [rs.KIMI_BIN, "-p", "p", "--output-format", "text"]
    assert "sudo" not in argv


def test_override_command_gets_the_prompt_appended(monkeypatch):
    env(monkeypatch, "eagle", "runuser -u eagle-prep -- kimi")
    argv = rs.kimi_argv("p")
    assert argv == ["runuser", "-u", "eagle-prep", "--", "kimi", "p"]
    assert "sudo" not in argv


def test_kimi_ask_starts_no_process_when_off(monkeypatch):
    env(monkeypatch, "eagle")

    async def boom(*a, **k):
        pytest.fail("a process was started")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", boom)
    with pytest.raises(rs.ResearchError, match="fleet#18872"):
        asyncio.run(rs.kimi_ask("p"))


def test_main_exits_1_when_a_prep_fails(monkeypatch, capsys):
    ev = {"id": "abc123evt", "start": dt.datetime.now(dt.timezone.utc).isoformat(), "title": "Interview with Acmevision", "people": []}

    async def fail(*a, **k):
        raise rs.ResearchError("x")
    monkeypatch.setattr(build, "calendar_events", lambda: [ev])
    monkeypatch.setattr(build, "build_one", fail)
    monkeypatch.setattr(build, "due", lambda *a: "build")
    monkeypatch.setattr(store, "read", lambda *a: None)
    assert build.main([]) == 1
    assert "prep FAILED for 'Interview with Acmevision': x" in capsys.readouterr().err


def test_main_exits_0_with_no_events(monkeypatch):
    monkeypatch.setattr(build, "calendar_events", lambda: [])
    assert build.main([]) == 0
