"""Echo removal before STT (fleet-rlp75u.1.12): Them played on speakers and caught by the mic is cut from Me; Me alone passes."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
np = pytest.importorskip("numpy")
pytest.importorskip("livekit.rtc")
import echo_cancel  # noqa: E402

SR = 16000


def speechlike(seconds, seed):
    """Voiced speech stand-in: a wandering pitch (100-180 Hz) with 12 harmonics, loudness at syllable rate (noise suppression keeps it)."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    f0 = np.repeat(rng.uniform(100, 180, n // 3200 + 1), 3200)[:n]
    phase = 2 * np.pi * np.cumsum(f0) / SR
    x = sum(np.sin(k * phase) / k for k in range(1, 13))
    env = np.repeat(rng.uniform(0.2, 1.0, n // 1600 + 1), 1600)[:n]
    x = x * env
    return (x / np.abs(x).max() * 9000).astype(np.float32)


def power_db(x):
    return 10 * np.log10(np.mean(np.asarray(x, np.float64) ** 2) + 1e-9)


def run(far, mic, chunk=640):
    ec = echo_cancel.EchoCanceller()
    out = b""
    for i in range(0, len(far), chunk):   # the laptop's chunks are not 10 ms: the canceller re-frames them
        ec.feed_them(far[i:i + chunk].astype(np.int16).tobytes())
        out += ec.clean_me(mic[i:i + chunk].astype(np.int16).tobytes())
    return np.frombuffer(out, np.int16).astype(np.float32)


def test_echo_is_removed():
    far = speechlike(8, 1)
    rir = np.exp(-np.arange(1200) / 400.0) * np.random.default_rng(2).standard_normal(1200)
    rir /= np.abs(rir).sum() / 1.2
    echo = np.concatenate([np.zeros(800), np.convolve(far, rir)[: len(far) - 800]]) * 0.6   # 50 ms speaker-to-mic delay
    out = run(far, echo)
    s = 3 * SR   # after convergence
    assert power_db(echo[s:len(out)]) - power_db(out[s:]) >= 15


def test_me_alone_passes():
    me = speechlike(4, 3)
    out = run(np.zeros_like(me), me)
    assert len(out) == len(me) // 160 * 160
    # never silenced: a steady synthetic tone loses ~9 dB to noise suppression; real recorded speech alone measured 71.4 -> 71.1 dB
    assert power_db(out[SR:]) > power_db(me[SR:len(out)]) - 12


def test_off_passes_through(monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_AEC", "0")
    ec = echo_cancel.EchoCanceller()
    assert ec.clean_me(b"\x01\x02" * 100) == b"\x01\x02" * 100
