"""Read-back for UTO-23068: a screen change at the sender shows at an agent's /changes long poll in under 1 s.

Runs the real receiver and the real sender loop on this host with a synthetic screen that flips at known instants,
and an agent polling /changes. Prints per-trial latency (change instant -> agent has the frame) and p50/max.
  python3 scripts/screen_latency.py [--trials 20] [--url http://host:port --write S]   (--url: measure a remote receiver)
"""
import argparse, json, os, statistics, sys, threading, time, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "server"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "capture"))
from PIL import Image, ImageDraw
import screen_sender, screen_stream

ap = argparse.ArgumentParser(); ap.add_argument("--trials", type=int, default=20)
ap.add_argument("--url", default=""); ap.add_argument("--write", default="s3cret"); a = ap.parse_args()
url = a.url
if not url:
    srv, _ = screen_stream.serve("127.0.0.1", 0, "", 0.2)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"

state = {"n": 0, "t": 0.0}
def grab():
    im = Image.new("RGB", (1920, 1080), (30, 30, 30)); d = ImageDraw.Draw(im)
    for i in range(state["n"]): d.rectangle([40 + 60 * (i % 25), 40 + 60 * (i // 25), 80 + 60 * (i % 25), 80 + 60 * (i // 25)], fill=(250, 200, 20))
    d.rectangle([900, 500, 1000, 540], fill=(255, 255, 255) if state["n"] % 2 else (0, 0, 0))
    return im
stop = False
threading.Thread(target=screen_sender.run, args=(url, a.write, 8, 1280, 70), kwargs={"grab": grab, "stop": lambda: stop}, daemon=True).start()
time.sleep(1.0)
def get(p): return json.loads(urllib.request.urlopen(url + p, timeout=40).read())
since = get("/changes")["last_seq"]; lat = []; first = None
for i in range(a.trials):
    time.sleep(0.37 + 0.11 * (i % 3))        # not aligned to the sender tick
    state["n"] += 1; t0 = time.time(); state["t"] = t0
    while True:
        r = get(f"/changes?since={since}&wait=5")["changes"]
        if r: since = r[-1]["seq"]; break
    lat.append((time.time() - t0) * 1000)
    print(f"trial {i+1}: {lat[-1]:.0f} ms (frame seq {since}, {r[-1]['bytes']} B, {r[-1]['changed_pct']}% moved)")
stop = True
h = get("/healthz")
print(f"p50 {statistics.median(lat):.0f} ms  max {max(lat):.0f} ms  under 1000 ms: {sum(l < 1000 for l in lat)}/{len(lat)}  receiver {h}")
sys.exit(0 if max(lat) < 1000 else 1)
