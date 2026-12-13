"""Phone on speaker into the laptop mic (the 12-11 Kyle call): the `me` track carries both voices. call_stt.Phone tells the far end
(band-limited by the phone network and the phone's speaker) from Tyler (full band at the laptop mic). Synthetic audio, no model."""
import asyncio, importlib.util, os, sys
from pathlib import Path

import numpy as np

os.environ.setdefault("EAGLE_LIVE_WRITE", "x")
spec = importlib.util.spec_from_file_location("call_stt", Path(__file__).with_name("call_stt.py"))
C = importlib.util.module_from_spec(spec); sys.modules["call_stt"] = C; spec.loader.exec_module(C)

SR = 16000
CFG = {"speakerphone": "auto", "them_quiet_s": 60.0, "phone_db": -20.0, "phone_gap_db": 6.0, "echo_s": 12.0, "echo_overlap": 0.7}


def voice(seconds: float, f0: float, seed: int) -> np.ndarray:
    """A voiced sound: harmonics of a wobbling f0 with a speech-like spectral tilt, syllable envelope, plus fricative noise bursts."""
    r = np.random.default_rng(seed)
    t = np.arange(int(seconds * SR)) / SR
    f = f0 * (1 + 0.08 * np.sin(2 * np.pi * 3 * t))
    ph = 2 * np.pi * np.cumsum(f) / SR
    def amp(hz):   # a vowel's envelope: formants near 500 / 1500 / 2500 Hz over a -12 dB/octave glottal tilt
        tilt = (hz / 100.0) ** -1.0
        return tilt * (1 + 4 * np.exp(-((hz - 500) / 150) ** 2) + 2.5 * np.exp(-((hz - 1500) / 200) ** 2) + 1.5 * np.exp(-((hz - 2500) / 250) ** 2))
    x = sum(amp(k * f0) * np.sin(k * ph + r.uniform(0, 6)) for k in range(1, 60) if k * f0 < 7800)
    env = 0.55 + 0.45 * np.sin(2 * np.pi * 4 * t + r.uniform(0, 6)) ** 2
    noise = r.normal(0, 1, len(t))
    fric = np.real(np.fft.irfft(np.fft.rfft(noise) * (np.fft.rfftfreq(len(t), 1 / SR) > 4000), len(t)))
    gate = (np.sin(2 * np.pi * 1.3 * t + r.uniform(0, 6)) > 0.7)
    return (x * env + 0.6 * fric * gate).astype(np.float32)


def band(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    F = np.fft.rfft(x); fr = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(F * ((fr >= lo) & (fr <= hi)), len(x)).astype(np.float32)


def room(x: np.ndarray, gain: float, seed: int) -> np.ndarray:
    """Into the laptop mic: scaled, with the room's broadband noise and a 60 Hz hum, and 0.3 s of quiet either side."""
    r = np.random.default_rng(seed)
    pad = np.zeros(int(0.3 * SR), np.float32)
    y = np.concatenate([pad, x / np.abs(x).max() * gain, pad])
    t = np.arange(len(y)) / SR
    return (y + r.normal(0, gain * 0.01, len(y)) + gain * 0.01 * np.sin(2 * np.pi * 60 * t)).astype(np.float32)


def tyler(seed): return room(voice(3.0, 115, seed), 0.3, seed)
def kyle_narrow(seed): return room(band(voice(3.0, 130, seed + 50), 300, 3400), 0.15, seed)       # a GSM / landline call
def kyle_wide(seed): return room(band(voice(3.0, 125, seed + 90), 300, 7000), 0.15, seed)         # HD voice, still no lows from a phone speaker


def test_tyler_is_me_the_phone_is_them_from_the_first_segment():
    ph = C.Phone(CFG)
    assert ph.judge(kyle_narrow(1))[0] == "them"
    assert ph.judge(tyler(2))[0] == "me"
    assert ph.judge(kyle_wide(3))[0] == "them"


def test_a_whole_call_alternating_is_split_right_and_learns_a_cut():
    ph = C.Phone(CFG)
    got, want = [], []
    for i in range(30):
        who = ["tyler", "kyle_narrow", "kyle_wide"][i % 3]
        x = {"tyler": tyler, "kyle_narrow": kyle_narrow, "kyle_wide": kyle_wide}[who](100 + i)
        got.append(ph.judge(x)[0]); want.append("me" if who == "tyler" else "them")
    assert got == want
    assert ph.cut() != CFG["phone_db"]       # two groups heard: the cut is learned from the call


def test_a_band_limited_mic_alone_is_never_relabelled():
    """Tyler on a Bluetooth headset (narrowband mic): a dozen phone-like segments and no full-band one means the mic, not the far end."""
    ph = C.Phone(CFG)
    for i in range(14):
        ph.judge(band(room(voice(3.0, 115, 300 + i), 0.3, i), 300, 3400))
    assert ph.cut() == float("-inf")
    assert ph.judge(band(room(voice(3.0, 115, 999), 0.3, 9), 300, 3400))[0] == "me"


def test_channel_labels_rule_when_them_has_speech():
    ph = C.Phone(CFG)
    assert ph.active(10.0)                    # no `them` speech yet in this call: speakerphone judging is on
    ph.them_t = 5.0
    assert not ph.active(10.0)                # the call is on its own track: the track name is the label
    assert ph.active(70.0)                    # a minute without it: back to judging the mic
    assert not C.Phone({**CFG, "speakerphone": "off"}).active(0.0)


def test_too_short_is_me():
    assert C.Phone(CFG).judge(np.zeros(1000, np.float32)) == ("me", None)


class Rec:
    def create_stream(self): return type("S", (), {"text": "", "input_finished": lambda s: None, "accept_waveform": lambda s, r, f: None})()
    def is_ready(self, s): return False
    def decode_stream(self, s): pass
    def get_result_all(self, s): return type("R", (), {"text": "so what does your team look like"})()
    def get_result(self, s): return ""


def test_ears_posts_the_phone_voice_on_the_mic_as_them_and_tyler_as_me():
    """End to end through Ears.feed (100 ms PCM16 frames on the `me` track, the way LiveKit delivers them) to the emitted line."""
    async def go():
        out = []
        loop = asyncio.get_running_loop()
        ears = C.Ears({**CFG, "rms": 450.0, "quiet": 0.5, "max_s": 8.0, "lag_light_s": 5.0}, loop, lambda *a: out.append(a), rec=Rec())
        s = {"u": None, "pre": [], "pre_s": 0.0}
        clock = 1000.0
        for x in (kyle_narrow(7), tyler(8)):
            pcm = np.concatenate([x, np.zeros(SR, np.float32)]) * 32768 * 0.5
            for k in range(0, len(pcm), 1600):
                clock += 0.1   # the frames' own time: 100 ms each
                ears.feed("me", s, pcm[k:k + 1600].astype(np.float32), now=clock)
                await asyncio.sleep(0)
            await ears.drain(10)
        await asyncio.sleep(0.05)
        return [(side, final) for side, key, text, final in out if final]
    assert asyncio.run(go()) == [("them", True), ("me", True)]


def test_a_laptop_mic_that_cuts_its_lows_still_hears_tyler_as_me():
    """Laptop mics often roll off under ~150 Hz; Tyler's 115 Hz fundamental is gone but his first harmonic is not. A woman's voice too."""
    ph = C.Phone(CFG)
    assert ph.judge(band(tyler(11), 150, 8000))[0] == "me"
    assert ph.judge(room(voice(3.0, 200, 12), 0.3, 12))[0] == "me"
    assert ph.judge(kyle_narrow(13))[0] == "them"
