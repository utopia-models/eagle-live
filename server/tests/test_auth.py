"""Auth (server/auth.py): Eagle Live's own per-user tokens; no unix group, no shared host secret needed (UTO-12637)."""
import asyncio, importlib, json, os, stat, subprocess, sys
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))


@pytest.fixture
def env(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path / "data"))
    import auth
    importlib.reload(auth)
    return tmp_path


def app():
    import eagle_live
    return importlib.reload(eagle_live)


HB = "/calls/heartbeat"   # the write probe: a calls write (the prompter's /speaker-script moved to Universe, fleet#18802)
HB_BODY = {"source": "THEM:loop"}


def run(v, fn):
    async def go():
        async with TestClient(TestServer(v.make_app())) as c:
            return await fn(c)
    return asyncio.run(go())


def test_no_credential_means_read_only(env):
    v = app()
    async def f(c):
        s = await (await c.get("/state")).json()
        return s["write_enabled"], (await c.post(HB, json=HB_BODY)).status
    assert run(v, f) == (False, 403)


def test_user_token_writes_and_names_the_writer(env):
    import auth
    tok, row = auth.add_token("dana", "write")
    assert tok.startswith("vz_") and tok not in (env / "data" / "tokens.json").read_text()   # only the hash is kept
    assert stat.S_IMODE((env / "data" / "tokens.json").stat().st_mode) == 0o600
    v = app()
    async def f(c):
        bearer = await c.post(HB, json=HB_BODY, headers={"Authorization": f"Bearer {tok}", "X-Eagle-Live-Who": "spoof"})
        header = await c.post(HB, json=HB_BODY, headers={"X-Eagle-Live-Write": tok})
        wrong = await c.post(HB, json=HB_BODY, headers={"Authorization": "Bearer vz_nope"})
        s = await (await c.get("/state")).json()
        return bearer.status, header.status, wrong.status, s["write_enabled"]
    assert run(v, f) == (200, 200, 403, True)
    who = auth.identify({"Authorization": f"Bearer {tok}", "X-Eagle-Live-Who": "spoof"})
    assert who["user"] == "dana" and who["via"] == "token"   # the token names the writer; X-Eagle-Live-Who cannot spoof it


def test_revoke_takes_effect_on_the_next_request(env):
    import auth
    tok, _ = auth.add_token("dana")
    v = app()
    async def f(c):
        a = (await c.post(HB, json=HB_BODY, headers={"X-Eagle-Live-Write": tok})).status
        assert auth.revoke("dana") == 1
        b = (await c.post(HB, json=HB_BODY, headers={"X-Eagle-Live-Write": tok})).status
        return a, b
    assert run(v, f) == (200, 403)


def test_calls_take_a_user_token(env):
    import auth
    tok, _ = auth.add_token("dana")
    H = {"Authorization": f"Bearer {tok}"}
    v = app()
    async def f(c):
        s = await c.post("/calls/start", json={"title": "t"}, headers=H)
        h = await c.post(HB, json=HB_BODY, headers=H)
        return s.status, h.status
    assert run(v, f) == (200, 200)


def test_display_token_server_still_takes_a_user_token(env, monkeypatch):
    """EAGLE_LIVE_TOKEN guards the display API with one bearer; a user's own token in Authorization must not be refused by it."""
    monkeypatch.setenv("EAGLE_LIVE_TOKEN", "display-tok")
    import auth
    tok, _ = auth.add_token("dana")
    v = app()
    async def f(c):
        return (await c.post("/calls/start", json={"title": "t"}, headers={"Authorization": f"Bearer {tok}"})).status
    assert run(v, f) == 200


def test_approve_role_names_the_approver(env):
    """POST /approve moved to Universe with the prompter (fleet#18802); the role itself is still auth.py's."""
    import auth
    w, _ = auth.add_token("writer", "write")
    a, _ = auth.add_token("sam", "approve")
    assert not auth.can({"Authorization": f"Bearer {w}"}, "approve")
    assert auth.can({"Authorization": f"Bearer {a}"}, "approve") and auth.identify({"Authorization": f"Bearer {a}"})["user"] == "sam"


def test_legacy_shared_secret_still_writes_with_no_group(env, monkeypatch):
    """Tenant 1 keeps its shared secret file until it moves to tokens; any readable file works, nothing checks a group."""
    (env / "secret").write_text("legacy\n")
    monkeypatch.setenv("EAGLE_LIVE_WRITE_SECRET_FILE", str(env / "secret"))
    v = app()
    async def f(c):
        return (await c.post(HB, json=HB_BODY, headers={"X-Eagle-Live-Write": "legacy", "X-Eagle-Live-Who": "horus"})).status
    assert run(v, f) == 200


def test_connector_pack(env, monkeypatch):
    (env / "s").write_text("packsecret")
    monkeypatch.setenv("EAGLE_LIVE_AUTH", "module:" + str(ROOT / "examples" / "auth-pack" / "shared_secret.py"))
    monkeypatch.setenv("AUTH_PACK_SECRET_FILE", str(env / "s"))
    v = app()
    async def f(c):
        ok = (await c.post(HB, json=HB_BODY, headers={"X-Eagle-Live-Write": "packsecret", "X-Eagle-Live-Who": "agent"})).status
        bad = (await c.post(HB, json=HB_BODY, headers={"X-Eagle-Live-Write": "nope"})).status
        return ok, bad
    assert run(v, f) == (200, 403)
    import auth
    assert auth.identify({"X-Eagle-Live-Write": "packsecret", "X-Eagle-Live-Who": "agent"})["user"] == "agent"


def test_broken_pack_refuses(env, monkeypatch):
    (env / "pack.py").write_text("def authenticate(h):\n    raise RuntimeError('down')\n")
    monkeypatch.setenv("EAGLE_LIVE_AUTH", f"module:{env / 'pack.py'}")
    v = app()
    async def f(c):
        return (await c.post(HB, json=HB_BODY, headers={"X-Eagle-Live-Write": "x"})).status
    assert run(v, f) == 403


def test_auth_off_is_read_only_even_with_a_token(env, monkeypatch):
    import auth
    tok, _ = auth.add_token("dana")
    monkeypatch.setenv("EAGLE_LIVE_AUTH", "off")
    v = app()
    async def f(c):
        return (await c.post(HB, json=HB_BODY, headers={"X-Eagle-Live-Write": tok})).status
    assert run(v, f) == 403


def test_first_start_makes_an_owner_token_once(env):
    import auth
    p = auth.ensure_owner_token()
    assert p == env / "data" / "owner.token" and stat.S_IMODE(p.stat().st_mode) == 0o600
    tok = p.read_text().strip()
    assert auth.can({"X-Eagle-Live-Write": tok}, "write") and auth.can({"X-Eagle-Live-Write": tok}, "approve")
    assert auth.ensure_owner_token() is None and p.read_text().strip() == tok   # never remade, never overwritten


def test_no_owner_token_when_a_credential_is_configured(env, monkeypatch):
    import auth
    (env / "secret").write_text("legacy\n")
    monkeypatch.setenv("EAGLE_LIVE_WRITE_SECRET_FILE", str(env / "secret"))
    assert auth.ensure_owner_token() is None and not (env / "data" / "owner.token").exists()


def test_cli_add_list_revoke(env):
    e = {**os.environ}
    r = subprocess.run([sys.executable, str(ROOT / "server" / "auth.py"), "add", "dana", "--role", "approve"], capture_output=True, text=True, env=e)
    assert r.returncode == 0 and r.stdout.strip().startswith("vz_")
    l = subprocess.run([sys.executable, str(ROOT / "server" / "auth.py"), "list"], capture_output=True, text=True, env=e)
    assert "dana\tapprove" in l.stdout and r.stdout.strip() not in l.stdout
    x = subprocess.run([sys.executable, str(ROOT / "server" / "auth.py"), "revoke", "dana"], capture_output=True, text=True, env=e)
    assert x.returncode == 0 and "revoked 1" in x.stdout


def test_no_fleet_group_or_host_secret_in_the_product():
    for f in ("server/eagle_live.py", "server/auth.py", "scripts/eagle-live-say"):
        t = (ROOT / f).read_text()
        assert "fleet-eagle-live-write" not in t and "/etc/eagle-live" not in t, f
