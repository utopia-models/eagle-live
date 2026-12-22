"""state_store.py (spec 006 T004): one interface, a local-disk backend and a GCS backend; the server reads and writes through it."""
import asyncio, http.server, json, os, sys, threading, urllib.parse
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import state_store as ss


def test_local_roundtrip_and_layout(tmp_path):
    s = ss.LocalStore(tmp_path)
    assert s.get("queue", "main") is None and s.keys("packs") == []
    s.put("queue", "main", '{"a":1}')
    s.put("calls", "main", "{}")
    s.put("packs", "acme.json", "{}")
    s.put("prep", "c_1", "x")
    assert (tmp_path / "queue.json").read_text() == '{"a":1}'          # the layout the server always used
    assert (tmp_path / "calls.json").is_file() and (tmp_path / "prep" / "acme.json").is_file()
    assert (tmp_path / "call-prep" / "c_1").read_text() == "x"
    assert s.keys("packs") == ["acme.json"] and s.mtime("packs", "acme.json") > 0
    s.delete("packs", "acme.json"); s.delete("packs", "acme.json")
    assert s.get("packs", "acme.json") is None and s.mtime("packs", "acme.json") is None


def test_local_dirs_override_and_bad_keys(tmp_path):
    s = ss.LocalStore(tmp_path, {"packs": tmp_path / "elsewhere"})
    s.put("packs", "a.json", "1")
    assert (tmp_path / "elsewhere" / "a.json").is_file()
    for ns, k in (("nope", "a"), ("packs", "../x"), ("packs", "a/b"), ("packs", ""), ("packs", ".hidden")):
        with pytest.raises(ValueError):
            s.get(ns, k)


def test_make_store_env(tmp_path):
    assert isinstance(ss.make_store(tmp_path, {}), ss.LocalStore)
    with pytest.raises(ValueError):
        ss.make_store(tmp_path, {"EAGLE_LIVE_STATE_BACKEND": "gcs"})   # no bucket
    with pytest.raises(ValueError):
        ss.make_store(tmp_path, {"EAGLE_LIVE_STATE_BACKEND": "redis"})
    assert isinstance(ss.make_store(tmp_path, {"EAGLE_LIVE_STATE_BACKEND": "gcs", "EAGLE_LIVE_STATE_BUCKET": "b", "EAGLE_LIVE_GCS_TOKEN": "t"}), ss.GcsStore)


class FakeGcs(http.server.BaseHTTPRequestHandler):
    objs: dict = {}
    seen_auth: list = []

    def log_message(self, *a): pass

    def _send(self, code, body=b"", ctype="application/json"):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
        FakeGcs.seen_auth.append(self.headers.get("Authorization"))
        FakeGcs.objs[q["name"][0]] = self.rfile.read(int(self.headers["Content-Length"]))
        self._send(200, b"{}")

    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
        if u.path.endswith("/o"):
            pre = q["prefix"][0]
            items = [{"name": n} for n in sorted(FakeGcs.objs) if n.startswith(pre)]
            return self._send(200, json.dumps({"items": items}).encode())
        name = urllib.parse.unquote(u.path.split("/o/", 1)[1])
        if name not in FakeGcs.objs:
            return self._send(404)
        if q.get("alt") == ["media"]:
            return self._send(200, FakeGcs.objs[name], "application/octet-stream")
        self._send(200, json.dumps({"updated": "2026-12-22T10:00:00.000Z"}).encode())

    def do_DELETE(self):
        name = urllib.parse.unquote(urllib.parse.urlparse(self.path).path.split("/o/", 1)[1])
        self._send(204 if FakeGcs.objs.pop(name, None) is not None else 404)


def test_gcs_backend_against_fake_server():
    FakeGcs.objs = {}
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeGcs)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        s = ss.GcsStore("bkt", "eagle/", token="tok", api=f"http://127.0.0.1:{srv.server_port}")
        assert s.get("queue", "main") is None
        s.put("queue", "main", '{"items":[]}')
        s.put("packs", "a.json", "A"); s.put("packs", "b.json", "B")
        assert "eagle/queue/main" in FakeGcs.objs and FakeGcs.seen_auth[0] == "Bearer tok"
        assert s.get("queue", "main") == '{"items":[]}'
        assert s.keys("packs") == ["a.json", "b.json"]
        assert s.mtime("packs", "a.json") > 1.7e9 and s.mtime("packs", "zz") is None
        s.delete("packs", "a.json"); s.delete("packs", "a.json")
        assert s.keys("packs") == ["b.json"]
    finally:
        srv.shutdown()


def test_server_uses_the_store(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path / "data"))
    import importlib, eagle_live
    v = importlib.reload(eagle_live)
    assert isinstance(v.STORE, ss.LocalStore)
    q = v.queue_load(); q["items"].append({"id": "i1", "text": "# t", "title": "t"}); v.queue_save(q)
    assert json.loads((tmp_path / "data" / "queue.json").read_text())["items"][0]["id"] == "i1"
    assert v.queue_load()["items"][0]["id"] == "i1"
    v._calls_save()
    assert (tmp_path / "data" / "calls.json").is_file()


class Mem(ss.LocalStore):
    """A non-disk backend: proves the server touches state only through STORE."""
    def __init__(self): self.d = {}
    def get(self, ns, k): return self.d.get((ns, k))
    def put(self, ns, k, t): self.d[(ns, k)] = t
    def delete(self, ns, k): self.d.pop((ns, k), None)
    def keys(self, ns): return sorted(k for n, k in self.d if n == ns)
    def mtime(self, ns, k): return 1.0 if (ns, k) in self.d else None


def test_server_runs_on_a_memory_backend(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path / "data"))
    import importlib, eagle_live
    v = importlib.reload(eagle_live)
    m = Mem(); monkeypatch.setattr(v, "STORE", m)
    q = v.queue_load(); q["items"].append({"id": "i1", "text": "# t", "title": "t"}); v.queue_save(q)
    v._calls_save()
    assert ("queue", "main") in m.d and ("calls", "main") in m.d
    assert not (tmp_path / "data" / "queue.json").exists() and not (tmp_path / "data" / "calls.json").exists()
