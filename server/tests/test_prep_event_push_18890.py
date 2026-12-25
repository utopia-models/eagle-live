"""fleet#18890: Kimi (the kimi user) builds a call's prep and POSTs it to the Eagle Live server (user eagle), which stamps and stores it
where GET /prep lists it; the timer keeps an existing pack when Kimi cannot run as its user."""
import asyncio
import contextlib
import datetime as dt
import http.server
import io
import json
import sys
import threading
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prep import build, research as rs, store  # noqa: E402
from prepgen import stamp as pstamp  # noqa: E402
from server_fixture import W, vz, run  # noqa: F401,E402
from test_prep_folder import CORPUS, fake_ask, replies  # noqa: E402

EVT = "evt-push-18890"
URL = f"http://127.0.0.1:18787/prep/event/{EVT}"
PACK = {"venue": "Acme Vision", "title": "Acme Vision Security Engineer: prep", "built": "2026-12-26T13:00:00+00:00",
        "questions": [{"q": "How would you secure GKE?", "a": "Private cluster, audit logs and alerting first.", "kind": "technical",
                       "source": "https://glassdoor.com/b"}]}
FILES = {"company": "# Acme Vision\n\nCV platform", "posting": "# Security Engineer\n", "reported_qa": "# Reported", "notes": "# Interview with Acme Vision"}


# ---------- the server route ----------

def test_post_stores_a_stamped_pack_that_get_prep_lists(vz, monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_SHIPPED_PREP", "/nonexistent")
    v, d = vz

    async def f(c):
        no_cred = await c.post(f"/prep/event/{EVT}", json={"prep": PACK, **FILES})
        wrong = await c.post(f"/prep/event/{EVT}", json={"prep": PACK, **FILES}, headers={"X-Eagle-Live-Write": "nope"})
        ok = await c.post(f"/prep/event/{EVT}", json={"prep": PACK, **FILES}, headers=W)
        alias = await c.post("/api/eagle-live/prep/event/evt-alias-1", json={"prep": PACK, **FILES}, headers=W)
        one = await (await c.get("/prep/acme-vision")).json()
        lst = await (await c.get("/prep")).json()
        return no_cred.status, wrong.status, ok.status, await ok.json(), alias.status, one, lst
    no_cred, wrong, status, body, alias, one, lst = run(v, f)
    assert (no_cred, wrong) == (403, 403)
    assert status == 200 and body == {"ok": True, "event_id": EVT, "venue": "acme-vision", "questions": 1}
    assert alias == 200
    assert one["venue"] == "acme-vision" and one["questions"][0]["q"] == "How would you secure GKE?"
    assert "acme-vision" in [p["venue"] for p in lst["packs"]]
    folder = d / "data" / "prep" / EVT
    stored = json.loads((folder / "prep.json").read_text())
    assert pstamp.problem(stored) == "" and stored["event_id"] == EVT and stored["venue"] == "acme-vision"
    assert (folder / "company.md").read_text() == FILES["company"] + "\n"


@pytest.mark.parametrize("path,payload,why", [
    ("/prep/event/ab", {"prep": PACK, **FILES}, "not a calendar event id"),
    ("/prep/event/bad.id", {"prep": PACK, **FILES}, "not a calendar event id"),
    (f"/prep/event/{EVT}", {"prep": {**PACK, "questions": []}, **FILES}, "non-empty list"),
    (f"/prep/event/{EVT}", {"prep": {**PACK, "questions": [{"q": "x", "a": ""}]}, **FILES}, "non-empty q and a"),
    (f"/prep/event/{EVT}", {"prep": {**PACK, "venue": "!!!"}, **FILES}, "venue"),
    (f"/prep/event/{EVT}", {"prep": {**PACK, "title": ""}, **FILES}, "title"),
    (f"/prep/event/{EVT}", {"prep": PACK, **FILES, "notes": 3}, "notes must be a string"),
    (f"/prep/event/{EVT}", "not json", "not JSON"),
])
def test_bad_requests_are_400(vz, path, payload, why):
    v, d = vz

    async def f(c):
        kw = {"data": payload} if isinstance(payload, str) else {"json": payload}
        r = await c.post(path, headers=W, **kw)
        return r.status, await r.json()
    status, body = run(v, f)
    assert status == 400 and why in body["error"]
    assert not (d / "data" / "prep").exists()


# ---------- prep/build.py --push ----------

class Resp:
    def __init__(self, b: bytes):
        self.b = b

    def read(self):
        return self.b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def push_env(monkeypatch, tmp_path, secret="kimi-push-s3cret"):
    (tmp_path / "write-secret").write_text(secret + "\n")
    monkeypatch.setenv("EAGLE_LIVE_WRITE_SECRET_FILE", str(tmp_path / "write-secret"))
    monkeypatch.setenv("EAGLE_LIVE_PREP_DIR", str(tmp_path / "local-prep"))
    monkeypatch.setattr(build, "BRIEF_DIRS", [str(tmp_path / "none")])
    monkeypatch.setattr(build, "FOR_PAGES", tmp_path / "no-for-pages")
    monkeypatch.setattr(build, "calendar_events", lambda: pytest.fail("push mode read the calendar"))
    return secret


def test_push_sends_the_pack_and_its_files_never_the_local_store(tmp_path, monkeypatch, capsys):
    secret = push_env(monkeypatch, tmp_path)
    monkeypatch.setattr(store, "read", lambda *a, **k: pytest.fail("push mode read the local store"))
    monkeypatch.setattr(store, "write", lambda *a, **k: pytest.fail("push mode wrote the local store"))
    ask, sent, real_run = fake_ask(replies()), [], build.run
    monkeypatch.setattr(build, "run", lambda **k: real_run(ask=ask, corpus=CORPUS, **k))

    def urlopen(req, timeout):
        sent.append((req.full_url, req.get_method(), dict(req.header_items()), json.loads(req.data), timeout))
        return Resp(json.dumps({"ok": True, "event_id": EVT, "venue": "acmevision", "questions": 2}).encode())
    monkeypatch.setattr(build, "urlopen", urlopen)
    rc = build.main(["--event", EVT, "--company", "Acmevision", "--start", "2026-12-26T14:00:00Z", "--push", URL])
    out = capsys.readouterr()
    assert rc == 0 and len(sent) == 1 and len(ask.calls) == 3
    url, method, headers, body, timeout = sent[0]
    assert (url, method, timeout) == (URL, "POST", 60)
    assert headers["X-eagle-live-write"] == secret and headers["Content-type"] == "application/json"
    assert set(body) == {"prep", "company", "posting", "reported_qa", "notes"}
    assert body["prep"]["venue"] == "acmevision" and len(body["prep"]["questions"]) == 2 and "stamp" not in body["prep"]
    assert body["company"].startswith("# Acmevision") and body["notes"].startswith("# Interview with Acmevision")
    assert f"- Event id: {EVT}" in body["notes"] and "Reported interview questions" in body["reported_qa"]
    assert out.out.strip() == f"pushed {EVT} acmevision 2 questions"
    assert secret not in out.out + out.err
    assert not (tmp_path / "local-prep").exists()


def test_pushed_body_is_what_the_server_stores(vz, tmp_path, monkeypatch, capsys):
    """The exact body build.py sends, posted to the real route: stored, stamped, listed."""
    monkeypatch.setenv("EAGLE_LIVE_SHIPPED_PREP", "/nonexistent")
    v, d = vz
    push_env(monkeypatch, tmp_path, secret="s3cret")
    ask, sent, real_run = fake_ask(replies()), [], build.run
    monkeypatch.setattr(build, "run", lambda **k: real_run(ask=ask, corpus=CORPUS, **k))
    monkeypatch.setattr(build, "urlopen", lambda req, timeout: sent.append(req) or Resp(b'{"ok": true}'))
    assert build.main(["--event", EVT, "--title", "Acmevision technical interview", "--role", "Security Engineer",
                       "--start", "2026-12-26T14:00:00Z", "--push", URL]) == 0
    req = sent[0]

    async def f(c):
        r = await c.post(f"/prep/event/{EVT}", data=req.data, headers={"X-Eagle-Live-Write": req.get_header("X-eagle-live-write"),
                                                                       "Content-Type": "application/json"})
        return r.status, await (await c.get("/prep/acmevision")).json()
    status, one = run(v, f)
    assert status == 200 and [q["q"] for q in one["questions"]] == ["How would you secure GKE?", "Where are you based?"]
    assert "Security Engineer" in ask.calls[0]   # --role reached the research prompt
    assert pstamp.problem(json.loads((d / "data" / "prep" / EVT / "prep.json").read_text())) == ""


@pytest.mark.parametrize("url", [
    f"http://example.com/prep/event/{EVT}",
    f"http://10.0.0.5:18787/prep/event/{EVT}",
    f"ftp://127.0.0.1/prep/event/{EVT}",
    "http://127.0.0.1:18787/prep/event/some-other-event",
    "http://127.0.0.1:18787/prep/generate",
])
def test_push_guard_exits_2_before_any_research_or_request(tmp_path, monkeypatch, capsys, url):
    secret = push_env(monkeypatch, tmp_path)
    monkeypatch.setattr(build, "run", lambda **k: pytest.fail("research started"))
    monkeypatch.setattr(build, "urlopen", lambda *a, **k: pytest.fail("a request was made"))
    assert build.main(["--event", EVT, "--company", "Acmevision", "--start", "2026-12-26T14:00:00Z", "--push", url]) == 2
    out = capsys.readouterr()
    assert "--push refused" in out.err and secret not in out.out + out.err


def test_push_without_start_exits_2(tmp_path, monkeypatch):
    push_env(monkeypatch, tmp_path)
    monkeypatch.setattr(build, "run", lambda **k: pytest.fail("research started"))
    assert build.main(["--event", EVT, "--company", "Acmevision", "--push", URL]) == 2


def test_push_refused_by_the_server_exits_1_naming_the_status_not_the_secret(tmp_path, monkeypatch, capsys):
    secret = push_env(monkeypatch, tmp_path)
    ask, real_run = fake_ask(replies()), build.run
    monkeypatch.setattr(build, "run", lambda **k: real_run(ask=ask, corpus=CORPUS, **k))

    def refuse(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b'{"error": "writes need a Eagle Live write token"}'))
    monkeypatch.setattr(build, "urlopen", refuse)
    assert build.main(["--event", EVT, "--company", "Acmevision", "--start", "2026-12-26T14:00:00Z", "--push", URL]) == 1
    out = capsys.readouterr()
    assert "HTTP 403: writes need a Eagle Live write token" in out.err
    assert secret not in out.out + out.err and "pushed" not in out.out


# ---------- the real opener (build.urlopen, unpatched) against loopback listeners: no redirect, no proxy, no secret in output ----------

@contextlib.contextmanager
def listener(status=200, location=""):
    """A loopback HTTP server on a free port that records every request line and answers `status` (with Location when given)."""
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def _any(self):
            seen.append((self.command, self.path, self.headers.get("X-Eagle-Live-Write")))
            n = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(n)
            self.send_response(status)
            if location:
                self.send_header("Location", location)
            body = b'{"ok": true, "venue": "acmevision", "questions": 2}' if status == 200 else b""
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        do_GET = do_POST = do_PUT = do_CONNECT = _any

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}", seen
    finally:
        srv.shutdown()
        srv.server_close()


def real_push_env(monkeypatch, tmp_path, secret_text):
    push_env(monkeypatch, tmp_path)
    (tmp_path / "write-secret").write_text(secret_text)
    ask, real_run = fake_ask(replies()), build.run
    monkeypatch.setattr(build, "run", lambda **k: real_run(ask=ask, corpus=CORPUS, **k))
    for k in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(k, raising=False)


def test_real_opener_follows_no_redirect_and_no_proxy(tmp_path, monkeypatch, capsys):
    secret = "opener-s3cret-18890"
    real_push_env(monkeypatch, tmp_path, secret + "\n")
    with listener() as (b_url, b_seen), listener() as (proxy_url, proxy_seen), \
            listener(302, f"{b_url}/prep/event/{EVT}") as (a_url, a_seen):
        for k in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
            monkeypatch.setenv(k, proxy_url)
        rc = build.main(["--event", EVT, "--company", "Acmevision", "--start", "2026-12-26T14:00:00Z", "--push", f"{a_url}/prep/event/{EVT}"])
    out = capsys.readouterr()
    assert rc == 1 and "HTTP 302" in out.err
    assert a_seen == [("POST", f"/prep/event/{EVT}", secret)]   # straight to the loopback URL, not through the proxy
    assert b_seen == [] and proxy_seen == []                    # the redirect was not followed; the proxy got nothing
    assert secret not in out.out + out.err


def test_real_opener_success_prints_the_pushed_line(tmp_path, monkeypatch, capsys):
    real_push_env(monkeypatch, tmp_path, "opener-s3cret-18890\n")
    with listener() as (url, seen):
        rc = build.main(["--event", EVT, "--company", "Acmevision", "--start", "2026-12-26T14:00:00Z", "--push", f"{url}/prep/event/{EVT}"])
    out = capsys.readouterr()
    assert rc == 0 and len(seen) == 1 and out.out.strip() == f"pushed {EVT} acmevision 2 questions"


def test_two_line_secret_is_refused_and_never_printed(tmp_path, monkeypatch, capsys):
    real_push_env(monkeypatch, tmp_path, "line-one-s3cret\nline-two-s3cret\n")
    with listener() as (url, seen):
        rc = build.main(["--event", EVT, "--company", "Acmevision", "--start", "2026-12-26T14:00:00Z", "--push", f"{url}/prep/event/{EVT}"])
    out = capsys.readouterr()
    assert rc == 1 and "is not one printable line" in out.err and seen == []
    assert "line-one-s3cret" not in out.out + out.err and "line-two-s3cret" not in out.out + out.err


def test_a_bad_header_value_from_http_client_never_reaches_output(tmp_path, monkeypatch, capsys):
    """Past write_secret's check (patched here), http.client's ValueError carries the value: push_sink keeps only its type."""
    real_push_env(monkeypatch, tmp_path, "unused\n")
    monkeypatch.setattr(build, "write_secret", lambda: "line-one-s3cret\nline-two-s3cret")
    with listener() as (url, seen):
        with pytest.raises(build.PushError) as e:
            build.push_sink(f"{url}/prep/event/{EVT}")(EVT, PACK, FILES)
    out = capsys.readouterr()
    assert "ValueError" in str(e.value) and seen == []
    for s in (str(e.value), out.out, out.err):
        assert "line-one-s3cret" not in s and "line-two-s3cret" not in s


# ---------- the timer when Kimi is not this user ----------

def timer_env(monkeypatch, tmp_path):
    monkeypatch.setenv("USER", "eagle")
    monkeypatch.delenv("EAGLE_LIVE_PREP_KIMI_CMD", raising=False)
    monkeypatch.setenv("EAGLE_LIVE_PREP_DIR", str(tmp_path / "prep"))
    monkeypatch.setattr(build, "BRIEF_DIRS", [str(tmp_path / "none")])
    monkeypatch.setattr(build, "FOR_PAGES", tmp_path / "no-for-pages")

    async def no_process(*a, **k):
        pytest.fail("a process was started")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", no_process)


def test_kimi_available(monkeypatch):
    monkeypatch.delenv("EAGLE_LIVE_PREP_KIMI_CMD", raising=False)
    monkeypatch.setenv("USER", "eagle")
    assert not rs.kimi_available()
    monkeypatch.setenv("USER", "kimi")
    assert rs.kimi_available()
    monkeypatch.setenv("USER", "eagle")
    monkeypatch.setenv("EAGLE_LIVE_PREP_KIMI_CMD", "kimi")
    assert rs.kimi_available()


def test_timer_keeps_the_pack_when_kimi_is_not_this_user(tmp_path, monkeypatch, capsys):
    timer_env(monkeypatch, tmp_path)
    now = dt.datetime.now(dt.timezone.utc)
    old = (now - dt.timedelta(hours=1)).isoformat()
    ev = {"id": "timer-evt-18890", "start": (now + dt.timedelta(minutes=5)).isoformat(), "title": "Interview with Acmevision (moved)", "people": []}
    store.write(ev["id"], {**PACK, "venue": "acmevision", "built": old, "refreshed": old, "generated": {"fingerprint": "0000000000000000"}},
                **FILES)
    ask, real_run = fake_ask(replies()), build.run
    monkeypatch.setattr(build, "calendar_events", lambda: [ev])
    monkeypatch.setattr(build, "run", lambda **k: real_run(ask=ask, corpus=CORPUS, **k))
    assert build.main([]) == 0
    out = capsys.readouterr().out
    assert ask.calls == [] and f"kept {ev['id']}: Kimi is not this user, the pack stays" in out
    kept = store.read(ev["id"])
    assert kept and kept["refreshed"] > old and kept["built"] == old and kept["questions"] == PACK["questions"]
    assert store.read_file(ev["id"], "company.md") == FILES["company"] + "\n"


def test_timer_with_no_pack_and_no_kimi_still_fails(tmp_path, monkeypatch, capsys):
    timer_env(monkeypatch, tmp_path)
    now = dt.datetime.now(dt.timezone.utc)
    ev = {"id": "timer-new-18890", "start": (now + dt.timedelta(minutes=30)).isoformat(), "title": "Interview with Acmevision", "people": []}
    real_run = build.run
    monkeypatch.setattr(build, "calendar_events", lambda: [ev])
    monkeypatch.setattr(build, "run", lambda **k: real_run(corpus=CORPUS, **k))   # the real kimi_ask: KIMI_OFF before any process
    assert build.main([]) == 1
    assert "Kimi research is off" in capsys.readouterr().err
    assert store.read(ev["id"]) is None
