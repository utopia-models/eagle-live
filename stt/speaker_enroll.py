#!/usr/bin/env python3
"""speaker_enroll.py: build the ME voiceprint (WeSpeaker CAM++ centroid) call_stt.py scores the `me` track against.

  speaker_enroll.py enroll --out tyler.json DUMP/a.npy DUMP/b.npy ...   (npy: 16 kHz float32, as call_stt's VIZIER_STT_DUMP_DIR keeps them)
  speaker_enroll.py enroll --out tyler.json clip.wav ...                (any file ffmpeg reads)
  speaker_enroll.py score --profile tyler.json FILE ...                 (cosine of each file to the centroid)

Enrolling from the call's own microphone (the same Osmo mic + room) is what makes the score separate the voices live.
Prior art: sherpa-onnx speaker embedding extractor | https://k2-fsa.github.io/sherpa/onnx/speaker-identification/index.html | copy
"""
import argparse, datetime, json, subprocess, sys
import numpy as np
import sherpa_onnx

MODEL = "/opt/voice-v3/models/speaker/wespeaker_en_voxceleb_CAM++.onnx"


def load(p):
    if p.endswith(".npy"):
        return np.load(p).astype(np.float32)
    raw = subprocess.run(["ffmpeg", "-v", "quiet", "-i", p, "-f", "f32le", "-ac", "1", "-ar", "16000", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def emb(ex, x):
    s = ex.create_stream()
    s.accept_waveform(16000, np.ascontiguousarray(x, dtype=np.float32))
    s.input_finished()
    e = np.array(ex.compute(s), dtype=np.float32)
    return e / np.linalg.norm(e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["enroll", "score"])
    ap.add_argument("--out"); ap.add_argument("--profile"); ap.add_argument("--who", default="tyler"); ap.add_argument("--model", default=MODEL)
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()
    ex = sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=a.model, num_threads=2, provider="cpu"))
    es = [emb(ex, load(f)[-12 * 16000:]) for f in a.files]
    if a.cmd == "enroll":
        c = np.mean(es, axis=0); c /= np.linalg.norm(c)
        sc = sorted(float(e @ c) for e in es)
        json.dump({"who": a.who, "model": a.model.rsplit("/", 1)[-1], "n": len(es), "spread": {"min": sc[0], "max": sc[-1]},
                   "created": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "centroid": [float(v) for v in c]}, open(a.out, "w"))
        print(f"enrolled {len(es)} clips -> {a.out}; own scores {sc[0]:.2f}..{sc[-1]:.2f}")
    else:
        c = np.array(json.load(open(a.profile))["centroid"], dtype=np.float32); c /= np.linalg.norm(c)
        for f, e in zip(a.files, es):
            print(f"{float(e @ c):.2f} {f}")


if __name__ == "__main__":
    sys.exit(main())
