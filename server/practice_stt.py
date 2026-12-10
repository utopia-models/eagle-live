"""STT for practice answers: python practice_stt.py AUDIO -> {"text", "duration"} on stdout. faster-whisper base.en on CPU (the fleet's
existing STT, eagle/recorder/worker.py); ffmpeg decodes (the browser records webm/opus). Run with the venv that has faster-whisper."""
import json
import subprocess
import sys

import numpy as np
from faster_whisper import WhisperModel

pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", sys.argv[1], "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                     capture_output=True, check=True, timeout=300).stdout
audio = np.frombuffer(pcm, np.float32)
m = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=4)
segs, _ = m.transcribe(audio, beam_size=1, vad_filter=True)
print(json.dumps({"text": " ".join(s.text.strip() for s in segs).strip(), "duration": round(len(audio) / 16000, 2)}))
