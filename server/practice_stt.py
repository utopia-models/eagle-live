"""The bundled local STT for practice answers (faster-whisper, int8 on CPU; VIZIER_STT=local, see providers.py).
  python practice_stt.py AUDIO            one file -> {"text", "duration"}
  python practice_stt.py --serve          a long-lived worker: one JSON line in {"path", "pcm": bool}, one JSON line out; the model stays loaded
  --model NAME (default base.en), --threads N (default 4)
A .pcm is raw s16le 16 kHz mono (what the practice page uploads in chunks while he talks); anything else (wav, webm/opus, ...) is
decoded by faster-whisper's bundled PyAV, so no system ffmpeg is needed (ffmpeg is the fallback when PyAV cannot read it).
Run with the Python that has faster-whisper (scripts/setup-stt.sh makes one)."""
import json
import subprocess
import sys

import numpy as np
from faster_whisper import WhisperModel

MODEL = None
NAME, THREADS = "base.en", 4


def load():
    global MODEL
    MODEL = MODEL or WhisperModel(NAME, device="cpu", compute_type="int8", cpu_threads=THREADS)
    return MODEL


def decode(path: str):
    """Audio file -> float32 16 kHz mono: PyAV (ships with faster-whisper), else ffmpeg on PATH."""
    try:
        from faster_whisper import decode_audio
        return decode_audio(path, sampling_rate=16000)
    except Exception:   # noqa: BLE001
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                             capture_output=True, check=True, timeout=300).stdout
        return np.frombuffer(raw, np.float32)


def run(path: str, pcm: bool = False) -> dict:
    if pcm:
        audio = np.frombuffer(open(path, "rb").read(), np.int16).astype(np.float32) / 32768.0
    else:
        audio = decode(path)
    dur = round(len(audio) / 16000, 2)
    if len(audio) < 4800:   # under 0.3 s: nothing to hear
        return {"text": "", "duration": dur}
    segs, _ = load().transcribe(audio, beam_size=1, vad_filter=True, condition_on_previous_text=False, without_timestamps=True)
    return {"text": " ".join(s.text.strip() for s in segs).strip(), "duration": dur}


def _opts(argv: list[str]) -> list[str]:
    global NAME, THREADS
    rest = []
    it = iter(argv)
    for a in it:
        if a == "--model":
            NAME = next(it)
        elif a == "--threads":
            THREADS = int(next(it))
        else:
            rest.append(a)
    return rest


if __name__ == "__main__":
    args = _opts(sys.argv[1:])
    if args[0] == "--serve":
        load()
        print(json.dumps({"ready": True}), flush=True)
        for line in sys.stdin:
            try:
                q = json.loads(line)
                out = run(q["path"], bool(q.get("pcm")))
            except Exception as e:   # noqa: BLE001
                out = {"error": f"{type(e).__name__}: {e}"[:300]}
            print(json.dumps(out), flush=True)
    else:
        print(json.dumps(run(args[0])))
