"""TTS for the practice interviewer (Kokoro, Voice v3, /opt/voice-v3; run with its venv).
  python practice_tts.py OUT.wav "text"        one clip
  python practice_tts.py --batch JOBS.json     [[out.wav, "text"], ...]: the model loads once"""
import json
import sys

import soundfile as sf
from kokoro_onnx import Kokoro

k = Kokoro("/opt/voice-v3/models/kokoro-v1.0.int8.onnx", "/opt/voice-v3/models/voices-v1.0.bin")
jobs = json.load(open(sys.argv[2])) if sys.argv[1] == "--batch" else [[sys.argv[1], sys.argv[2]]]
for out, text in jobs:
    a, sr = k.create(text, voice="af_bella", speed=1.0, lang="en-us")
    sf.write(out + ".tmp.wav", a, sr)
    import os
    os.replace(out + ".tmp.wav", out)
