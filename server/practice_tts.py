"""TTS for the practice interviewer: python practice_tts.py OUT.wav "text". Kokoro (Voice v3, /opt/voice-v3), run with its venv."""
import sys

import soundfile as sf
from kokoro_onnx import Kokoro

k = Kokoro("/opt/voice-v3/models/kokoro-v1.0.int8.onnx", "/opt/voice-v3/models/voices-v1.0.bin")
a, sr = k.create(sys.argv[2], voice="af_bella", speed=1.0, lang="en-us")
sf.write(sys.argv[1], a, sr)
