#!/usr/bin/env python3
"""replay_dump.py: play call-mic dumps (*.npy, 16 kHz float32) through call_stt's Ears at real-time pace and print per-segment lag
and the decode real-time factor. Offline proof for the segmenter / decode path; no LiveKit, no server.

  replay_dump.py [--stt PATH/call_stt.py] [--dump DIR] [--seconds 120] [--skip N]

Lag = when the final was emitted minus when its segment closed (the same number the worker logs per line).
"""
import argparse, asyncio, glob, importlib.util, os, statistics, sys, time
import numpy as np


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stt", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "call_stt.py"))
    ap.add_argument("--dump", default=os.path.expanduser("~/.local/state/vizier-call-stt/dump"))
    ap.add_argument("--seconds", type=float, default=120)
    ap.add_argument("--skip", type=int, default=0)
    a = ap.parse_args()
    os.environ.setdefault("VIZIER_WRITE", "x")
    spec = importlib.util.spec_from_file_location("stt_under_test", a.stt)
    C = importlib.util.module_from_spec(spec); spec.loader.exec_module(C)
    c = C.cfg()
    loop = asyncio.get_running_loop()
    closes, emits, tm = {}, {}, {"dec": 0.0, "score": 0.0}
    base = lambda k: k.split(".")[0]

    def emit(side, key, text, final):
        if final and base(key) not in emits:
            emits[base(key)] = (time.monotonic(), side, text, 1)
        elif final:
            emits[base(key)] = emits[base(key)][:3] + (emits[base(key)][3] + 1,)
    ears = C.Ears(c, loop, emit)
    class Rec:
        def __init__(s, r): s.r = r
        def __getattr__(s, n): return getattr(s.r, n)
        def decode_stream(s, st):
            t = time.monotonic(); s.r.decode_stream(st); tm["dec"] += time.monotonic() - t
    ears.rec = Rec(ears.rec)
    if ears.voice:
        sc = ears.voice.score
        def timed(x):
            t = time.monotonic(); r = sc(x); tm["score"] += time.monotonic() - t; return r
        ears.voice.score = timed
    qput = ears.q.put
    def put(item, *r, **k):
        if item[0] == "close":
            closes[item[1]["key"]] = (time.monotonic(), sum(len(b) for b in item[1]["buf"]) / 16000)
        return qput(item, *r, **k)
    ears.q.put = put
    files = sorted(glob.glob(a.dump.rstrip("/") + "/*.npy"))[a.skip:]
    rng = np.random.default_rng(1)
    s = {"u": None, "pre": [], "pre_s": 0.0}
    fed = 0.0
    t0 = time.monotonic()
    nxt = t0
    def frames(x):
        x = (x * 32768.0).astype(np.float32)
        for i in range(0, len(x) - 159, 160):
            yield x[i:i + 160]
    for f in files:
        if fed >= a.seconds:
            break
        x = np.load(f).astype(np.float32)
        gap = (rng.standard_normal(16000) * 0.0008).astype(np.float32)   # 1 s of room noise (RMS ~26) between dumps
        for fr in list(frames(gap)) + list(frames(x)):
            nxt += 0.01
            d = nxt - time.monotonic()
            if d > 0:
                await asyncio.sleep(d)
            ears.feed("me", s, fr)
        fed += len(x) / 16000 + 1
    for fr in frames(np.zeros(16000, np.float32)):
        ears.feed("me", s, fr)
    fed_wall = time.monotonic() - t0
    if hasattr(ears, "drain"):
        await ears.drain(1800)
    else:   # an older call_stt.py: wait for the queue, then for the item the worker still holds
        while not ears.q.empty() or len(emits) < len(closes):
            await asyncio.sleep(1)
    await asyncio.sleep(0.5)
    lags = [(emits[k][0] - closes[k][0], closes[k][1]) for k in closes if k in emits]
    print(f"{os.path.basename(a.stt)}: fed {fed:.0f} s of audio in {fed_wall:.0f} s; drained {time.monotonic() - t0:.0f} s after start")
    print(f"segments {len(closes)}  posted lines {sum(v[3] for v in emits.values())}  max_s {c['max_s']}  quiet {c['quiet']}")
    for k, (lag, dur) in sorted(((k, (emits[k][0] - closes[k][0], closes[k][1])) for k in closes if k in emits), key=lambda kv: closes[kv[0]][0]):
        print(f"  {k:8s} audio {dur:5.1f} s  lag {lag:6.1f} s  {emits[k][1]}x{emits[k][3]}")
    if lags:
        L = sorted(l for l, _ in lags)
        print(f"lag: mean {statistics.mean(L):.1f} s  median {statistics.median(L):.1f} s  p90 {L[int(.9 * (len(L) - 1))]:.1f} s  max {L[-1]:.1f} s")
    tot = sum(d for _, d in lags) or 1
    print(f"decode rtf {tm['dec'] / tot:.2f} (decode {tm['dec']:.0f} s / segment audio {tot:.0f} s); speaker scoring {tm['score']:.0f} s")


asyncio.run(main())
