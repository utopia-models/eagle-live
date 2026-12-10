"""STT for practice answers (faster-whisper base.en int8, CPU: the fleet's existing STT, eagle/recorder/worker.py).
  python practice_stt.py AUDIO            one file -> {"text", "duration"}
  python practice_stt.py --serve          a long-lived worker: one JSON line in {"path", "pcm": bool}, one JSON line out; the model stays loaded
A .pcm is raw s16le 16 kHz mono (what the practice page uploads in chunks while he talks); anything else goes through ffmpeg.
Run with the venv that has faster-whisper."""
import json
import subprocess
import sys

import numpy as np
from faster_whisper import WhisperModel

MODEL = None


def load():
    global MODEL
    MODEL = MODEL or WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=4)
    return MODEL


def run(path: str, pcm: bool = False) -> dict:
    if pcm:
        audio = np.frombuffer(open(path, "rb").read(), np.int16).astype(np.float32) / 32768.0
    else:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                             capture_output=True, check=True, timeout=300).stdout
        audio = np.frombuffer(raw, np.float32)
    dur = round(len(audio) / 16000, 2)
    if len(audio) < 4800:   # under 0.3 s: nothing to hear
        return {"text": "", "duration": dur}
    segs, _ = load().transcribe(audio, beam_size=1, vad_filter=True, condition_on_previous_text=False, without_timestamps=True)
    return {"text": " ".join(s.text.strip() for s in segs).strip(), "duration": dur}


if __name__ == "__main__":
    if sys.argv[1] == "--serve":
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
        print(json.dumps(run(sys.argv[1])))
