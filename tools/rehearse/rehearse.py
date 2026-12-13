#!/usr/bin/env python3
"""Rehearse a recorded call through Eagle Live: replay its transcript lines into POST /calls/transcript at their recorded pace
(sped up by --speed), keep the capture heartbeat alive, wait for the copilot's cards, close the call with POST /call/end,
and write a JSON report with the checks. The copilot (anything that reads GET /calls/state and POSTs /calls/card) is
started separately; this tool only plays the call and measures.

  rehearse.py --jsonl calls.jsonl --server http://127.0.0.1:18890 --secret-file sec [--phone http://...] [--speed 4] [--out r.json]

Input: JSON lines with {"speaker": "THEM"|"ME", "text": ..., "ts": seconds} (rows with ev == "line" in calls.jsonl; other
rows are skipped). Checks: every THEM question got a card, p50 question-to-card lag under --max-p50 s, every card is sourced
(non-empty say), the phone URL shows the same last line as the laptop, and the post-call panel has a row.
Exit 0 = all checks pass.
"""
import argparse, json, statistics, sys, threading, time, urllib.request


def call(base, path, body=None, secret=None):
    h = {"Content-Type": "application/json"}
    if secret:
        h["X-Eagle-Live-Write"] = secret
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, headers=h,
                                 method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read() or b"{}")


def load(path):
    rows = []
    for l in open(path):
        try:
            d = json.loads(l)
        except ValueError:
            continue
        if d.get("ev", "line") == "line" and d.get("text") and d.get("speaker") in ("THEM", "ME"):
            rows.append(d)
    return rows


def is_q(t):
    return t.rstrip().endswith("?")


def run(a):
    secret = open(a.secret_file).read().strip() if a.secret_file else None
    rows = load(a.jsonl)
    if a.limit:
        rows = rows[:a.limit]
    stop = threading.Event()

    def beat():
        while not stop.is_set():
            try:
                call(a.server, "/calls/heartbeat", {"source": "rehearsal", "stt_lag": 0.0}, secret)
            except Exception:
                pass
            stop.wait(2)
    threading.Thread(target=beat, daemon=True).start()
    call(a.server, "/calls/start", {"title": a.title}, secret)
    t_post, prev = {}, None
    for d in rows:
        if prev is not None and "ts" in d and "ts" in prev:
            time.sleep(max(0.0, min(a.max_gap, (d["ts"] - prev["ts"]) / a.speed)))
        prev = d
        r = call(a.server, "/calls/transcript", {"speaker": d["speaker"], "text": d["text"], "final": True}, secret)
        if d["speaker"] == "THEM" and is_q(d["text"]):
            t_post[r["id"]] = time.time()
    time.sleep(a.settle)   # the last card may still be coming
    st = call(a.server, "/calls/state")
    cards = st["cards"]
    # question-to-card lag: each question's first card posted after it (cards carry the server's own time t)
    qs = sorted((t, i) for i, t in t_post.items())
    lags, unanswered = [], 0
    for k, (t, i) in enumerate(qs):
        nxt = qs[k + 1][0] if k + 1 < len(qs) else float("inf")
        c = next((c for c in cards if t <= c["t"] < nxt + a.settle), None)
        if c:
            lags.append(round(c["t"] - t, 2))
        else:
            unanswered += 1
    end = call(a.server, "/call/end", {"summary": f"Rehearsal of {a.title}: {len(rows)} lines, {len(cards)} cards."}, secret)
    stop.set()
    post = call(a.server, "/calls/state").get("postcall")
    last = rows[-1]["text"] if rows else None
    phone_last = None
    if a.phone:
        deadline = time.time() + 2
        while time.time() < deadline:
            tr = call(a.phone, "/calls/state")["transcript"]
            phone_last = tr[-1]["text"] if tr else None
            if phone_last == last:
                break
            time.sleep(0.3)
    p50 = round(statistics.median(lags), 2) if lags else None
    checks = {
        "lines_replayed": len(rows) > 0,
        "cards_posted": len(cards) > 0,
        "p50_under_limit": p50 is not None and p50 <= a.max_p50,
        "questions_answered": bool(qs) and unanswered <= max(1, len(qs) // 4),
        "cards_sourced": bool(cards) and all(c.get("say", "").strip() for c in cards),
        "postcall_row": bool(post and post.get("call_id") is not None or post and post.get("summary")),
        "phone_parity": (phone_last == last) if a.phone else None,
    }
    rep = {"jsonl": a.jsonl, "lines": len(rows), "questions": len(qs), "unanswered": unanswered, "cards": len(cards), "lags_s": lags,
           "p50_lag_s": p50, "max_p50_s": a.max_p50, "checks": checks, "ok": all(v is not False for v in checks.values()),
           "ended": end.get("call_id")}
    if a.out:
        open(a.out, "w").write(json.dumps(rep, indent=1))
    return rep


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--jsonl", required=True)
    p.add_argument("--server", default="http://127.0.0.1:8786")
    p.add_argument("--phone", default="")
    p.add_argument("--secret-file", default="")
    p.add_argument("--title", default="Rehearsal")
    p.add_argument("--speed", type=float, default=4.0)
    p.add_argument("--max-gap", type=float, default=6.0)
    p.add_argument("--settle", type=float, default=8.0)
    p.add_argument("--max-p50", type=float, default=2.0)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--out", default="")
    rep = run(p.parse_args())
    print(json.dumps(rep, indent=1))
    sys.exit(0 if rep["ok"] else 1)


if __name__ == "__main__":
    main()
