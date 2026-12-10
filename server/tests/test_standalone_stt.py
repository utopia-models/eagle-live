"""A standalone box (no systemd user manager, no system ffmpeg, no python3-venv) still runs the bundled practice STT (UTO-12633)."""
import os
import re
import subprocess
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))


def test_worker_runs_directly_when_systemd_user_is_unusable(monkeypatch):
    import practice_live as pl
    monkeypatch.delenv("VIZIER_NO_SYSTEMD_RUN", raising=False)
    monkeypatch.setattr(pl, "_SYSTEMD_USER", [False])
    assert pl._full_speed("py", "practice_stt.py", "--serve") == ["py", "practice_stt.py", "--serve"]
    monkeypatch.setattr(pl, "_SYSTEMD_USER", [True])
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


STUB_FW = """
import wave
def decode_audio(path, sampling_rate=16000):
    with wave.open(path, "rb") as f:
        return [0.0] * f.getnframes()
class _Seg:
    text = " stub words "
class WhisperModel:
    def __init__(self, *a, **k): pass
    def transcribe(self, audio, **k): return [_Seg()], None
"""
STUB_NP = "float32 = int16 = 'x'\ndef frombuffer(*a, **k): raise AssertionError('ffmpeg/pcm path used')\n"


def test_bundled_stt_reads_a_wav_without_ffmpeg(tmp_path):
    """practice_stt.py decodes a wav through faster-whisper's decode_audio with no ffmpeg on PATH (stub model, no venv needed)."""
    import wave
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    (stubs / "faster_whisper.py").write_text(STUB_FW)
    (stubs / "numpy.py").write_text(STUB_NP)
    w = tmp_path / "s.wav"
    with wave.open(str(w), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(b"\0\0" * 16000)
    out = subprocess.run([sys.executable, str(HERE / "practice_stt.py"), str(w)], capture_output=True, text=True,
                         env={"PATH": "/nonexistent", "HOME": os.environ.get("HOME", "/tmp"), "PYTHONPATH": str(stubs)},
                         timeout=120)
    assert out.returncode == 0, out.stderr[-500:]
    assert '"duration": 1.0' in out.stdout and "stub words" in out.stdout
