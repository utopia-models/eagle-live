import io, json, sys, threading, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image
import screen_stream


def jpg(box=None):
    im = Image.new("RGB", (640, 360), (20, 20, 20))
    if box:
        im.paste((255, 255, 255), box)
    b = io.BytesIO(); im.save(b, "JPEG"); return b.getvalue()


def test_diff_drops_unchanged_keeps_changed():
    s = screen_stream.Stream(0.2)
    assert s.ingest(jpg())["kept"]
    assert not s.ingest(jpg())["kept"]
    assert s.ingest(jpg((100, 100, 300, 200)))["kept"]
    assert s.stats()["dropped"] == 1 and s.seq == 2
    assert [m["seq"] for m in s.changes(1)] == [2]


def test_http_roundtrip_and_auth():
    srv, _ = screen_stream.serve("127.0.0.1", 0, "k", 0.2)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    u = f"http://127.0.0.1:{srv.server_address[1]}"
    def post(key):
        r = urllib.request.Request(u + "/frame", data=jpg(), method="POST", headers={"X-Screen-Write": key, "X-Capture-Ts": "1"})
        return urllib.request.urlopen(r)
    try:
        post("bad"); assert False
    except urllib.error.HTTPError as e:
        assert e.code == 401
    assert json.loads(post("k").read())["kept"]
    assert urllib.request.urlopen(u + "/latest.jpg").read()[:2] == b"\xff\xd8"
    assert json.loads(urllib.request.urlopen(u + "/changes?since=0").read())["changes"][0]["seq"] == 1
    srv.shutdown()


def test_nonloopback_needs_secret():
    try:
        screen_stream.serve("0.0.0.0", 0, "", 0.2); assert False
    except SystemExit:
        pass
