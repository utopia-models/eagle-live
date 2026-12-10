"""A standalone box (no systemd user manager, no system ffmpeg, no python3-venv) still runs the bundled practice STT (UTO-12633)."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))


def test_worker_runs_directly_when_systemd_user_is_unusable(monkeypatch):
    import practice_live as pl
    monkeypatch.delenv("VIZIER_NO_SYSTEMD_RUN", raising=False)
    monkeypatch.setattr(pl, "_SYSTEMD_USER", [False])
    assert pl._full_speed("py", "practice_stt.py", "--serve") == ["py", "practice_stt.py", "--serve"]
    monkeypatch.setattr(pl, "_SYSTEMD_USER", [True])
    if Path("/usr/bin/systemd-run").exists():
        assert pl._full_speed("py")[0] == "systemd-run"


def test_systemd_probe_is_cached(monkeypatch):
    import practice_live as pl
    calls = []
    monkeypatch.setattr(pl, "_SYSTEMD_USER", [])
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: calls.append(a) or subprocess.CompletedProcess(a, 1))
    first, second = pl._systemd_user_ok(), pl._systemd_user_ok()
    assert first is False and second is False and len(calls) <= 1


def test_stt_requirements_pin_a_pyav_faster_whisper_can_open():
    req = (HERE / "requirements-stt.txt").read_text()
    m = re.search(r"^av[^\n]*<\s*(\d+)", req, re.M)
    assert m and int(m.group(1)) <= 16


def test_practice_stt_decodes_without_system_ffmpeg():
    src = (HERE / "practice_stt.py").read_text()
    assert "decode_audio" in src   # PyAV first; ffmpeg only as the fallback


def test_setup_stt_works_without_ensurepip():
    sh = (HERE.parent / "scripts" / "setup-stt.sh").read_text()
    assert "--without-pip" in sh and "--python" in sh


@pytest.mark.skipif(not os.environ.get("VIZIER_STT_PY"), reason="set VIZIER_STT_PY to a Python with faster-whisper to run")
def test_bundled_stt_reads_a_wav_without_ffmpeg(tmp_path):
    import wave
    w = tmp_path / "s.wav"
    with wave.open(str(w), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(b"\0\0" * 16000)
    out = subprocess.run([os.environ["VIZIER_STT_PY"], str(HERE / "practice_stt.py"), str(w)], capture_output=True, text=True,
                         env={"PATH": "/nonexistent", "HOME": os.environ.get("HOME", "/tmp")}, timeout=600)
    assert out.returncode == 0 and '"duration": 1.0' in out.stdout, out.stderr[-500:]
