"""Eagle Live gateway: many people on one host, each with their own Eagle Live.

Copied from JupyterHub (https://github.com/jupyterhub/jupyterhub): one public port, one single-user server per person
spawned on demand behind a proxy under /user/<name>/, a per-user token, an admin API that adds and removes users, and an
idle culler. Here the single-user server is the ordinary `eagle_live.py`, unchanged: each tenant gets its own process, its
own EAGLE_LIVE_DATA directory and its own port on 127.0.0.1, so nothing (scripts, queue, calls, transcripts, takes) is
shared, because nothing is in the same process or the same directory.

    python gateway.py add ann            # prints Ann's token and write secret ONCE (only a hash is kept)
    python gateway.py serve              # http://127.0.0.1:8780 (EAGLE_LIVE_GATEWAY_HOST / _PORT)

Ann's clients use either base URL; every Eagle Live path works under it, HTTP, SSE and the /feed WebSocket alike:

    https://host/t/ann            with  Authorization: Bearer <token>  (agents, curl, the MCP connector)
                                  or    ?token=<token> once in a browser (sets an HttpOnly cookie for /t/ann/)
    https://host/k/<token>        a capability URL for clients that cannot send a header (the desktop app's "server")

The tenant's token never reaches its Eagle Live: the gateway checks it and forwards with that process's own internal token.
POSTs that need Eagle Live's write secret send `X-Eagle-Live-Write: <write secret>` as on a single install.

Admin API (Authorization: Bearer <admin token>; the token is EAGLE_LIVE_GATEWAY_ADMIN_TOKEN or the file
EAGLE_LIVE_GATEWAY_ADMIN_TOKEN_FILE, and with neither set the admin API is off):
    GET    /hub/api/tenants                    the tenants: id, created, running, idle seconds (never a token)
    POST   /hub/api/tenants {"id"}             add one; 201 with its token, write secret and URLs, shown once
    POST   /hub/api/tenants/<id>/rotate        a new token (the old one stops working at once)
    POST   /hub/api/tenants/<id>/stop          stop its process (it starts again on its next request)
    DELETE /hub/api/tenants/<id>[?purge=1]     remove it; purge also deletes its data directory
    GET    /hub/health                         open: {ok, tenants, running}, counts only

Settings (environment):
    EAGLE_LIVE_GATEWAY_ROOT        tenants.json and one data directory per tenant (default ~/.eagle-live-gateway)
    EAGLE_LIVE_GATEWAY_HOST/_PORT  listen address (default 127.0.0.1:8780)
    EAGLE_LIVE_GATEWAY_IDLE        stop a tenant's process after this many idle seconds with no open stream; 0 = never
                               (default 0). Its data stays; the next request starts it again (about a second).
    EAGLE_LIVE_GATEWAY_MAX_RUNNING at most this many tenant processes at once; the longest-idle one is stopped first (50)
    EAGLE_LIVE_GATEWAY_PASS_ENV    comma-separated EAGLE_LIVE_* names copied from the gateway's environment into every tenant
                               (for example EAGLE_LIVE_STT,EAGLE_LIVE_MEDIA). No other EAGLE_LIVE_* setting of the operator reaches
                               a tenant. A tenant's own settings go in <root>/tenants/<id>/eagle_live.env (KEY=VALUE).
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import socket
import sys
import time
from pathlib import Path

import aiohttp
from aiohttp import web

HERE = Path(__file__).resolve().parent
EAGLE_LIVE_PY = HERE / "eagle_live.py"
TENANT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
COOKIE = "eagle_live_t_{}"
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "trailers",
       "transfer-encoding", "upgrade", "host", "content-length"}
START_TIMEOUT = float(os.environ.get("EAGLE_LIVE_GATEWAY_START_TIMEOUT", "20"))


def sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def root_dir() -> Path:
    return Path(os.environ.get("EAGLE_LIVE_GATEWAY_ROOT") or Path.home() / ".eagle-live-gateway").expanduser()


class Registry:
    """<root>/tenants.json: {"tenants": {id: {"token_sha256", "created"}}}. Only hashes are stored."""

    def __init__(self, root: Path):
        self.root = root
        self.path = root / "tenants.json"
        self.data = {"tenants": {}}
        if self.path.exists():
            self.data = json.loads(self.path.read_text())
            self.data.setdefault("tenants", {})

    @property
    def tenants(self) -> dict:
        return self.data["tenants"]

    def save(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1, sort_keys=True))
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    def data_dir(self, tid: str) -> Path:
        return self.root / "tenants" / tid

    def add(self, tid: str) -> dict:
        if not TENANT_ID.match(tid or ""):
            raise ValueError("id must be 1-40 of a-z, 0-9 and '-', starting with a letter or digit")
        if tid in self.tenants:
            raise KeyError(tid)
        token, write = "vzt_" + secrets.token_urlsafe(32), "vzw_" + secrets.token_urlsafe(24)
        d = self.data_dir(tid)
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o700)
        wf = d / "write-secret"
        wf.write_text(write + "\n")
        os.chmod(wf, 0o600)
        self.tenants[tid] = {"token_sha256": sha(token), "created": int(time.time())}
        self.save()
        return {"id": tid, "token": token, "write_secret": write}

    def rotate(self, tid: str) -> str:
        token = "vzt_" + secrets.token_urlsafe(32)
        self.tenants[tid]["token_sha256"] = sha(token)
        self.save()
        return token

    def remove(self, tid: str, purge: bool = False) -> None:
        self.tenants.pop(tid, None)
        self.save()
        if purge:
            shutil.rmtree(self.data_dir(tid), ignore_errors=True)

    def check(self, tid: str, token: str) -> bool:
        t = self.tenants.get(tid)
        return bool(t and token) and hmac.compare_digest(t["token_sha256"], sha(token))

    def by_token(self, token: str) -> str | None:
        h = sha(token)
        for tid, t in self.tenants.items():
            if hmac.compare_digest(t["token_sha256"], h):
                return tid
        return None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def tenant_env(reg: Registry, tid: str, port: int, internal: str) -> dict:
    """A clean environment: the operator's EAGLE_LIVE_* settings (scripts, commands, cameras, desks) never reach a tenant,
    except the names in EAGLE_LIVE_GATEWAY_PASS_ENV."""
    passed = {x.strip() for x in os.environ.get("EAGLE_LIVE_GATEWAY_PASS_ENV", "").split(",") if x.strip()}
    env = {k: v for k, v in os.environ.items() if not k.startswith("EAGLE_LIVE_") or k in passed}
    d = reg.data_dir(tid)
    env.update({"EAGLE_LIVE_HOST": "127.0.0.1", "EAGLE_LIVE_PORT": str(port), "EAGLE_LIVE_DATA": str(d),
                "EAGLE_LIVE_TOKEN": internal, "EAGLE_LIVE_WRITE_SECRET_FILE": str(d / "write-secret"),
                "EAGLE_LIVE_CONFIG": str(d / "eagle_live.env"), "EAGLE_LIVE_TENANT": tid})
    return env


class Tenant:
    def __init__(self, tid: str):
        self.id, self.proc, self.port, self.internal = tid, None, 0, ""
        self.last, self.streams, self.lock = time.time(), 0, asyncio.Lock()

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    def touch(self) -> None:
        self.last = time.time()


class Hub:
    def __init__(self, reg: Registry):
        self.reg, self.live, self.session = reg, {}, None

    def tenant(self, tid: str) -> Tenant:
        return self.live.setdefault(tid, Tenant(tid))

    async def ensure(self, t: Tenant) -> None:
        async with t.lock:
            if t.running:
                return
            await self.make_room(t.id)
            t.port, t.internal = free_port(), secrets.token_urlsafe(24)
            env = tenant_env(self.reg, t.id, t.port, t.internal)
            log = open(self.reg.data_dir(t.id) / "server.log", "ab")
            t.proc = await asyncio.create_subprocess_exec(sys.executable, str(EAGLE_LIVE_PY), cwd=str(HERE), env=env,
                                                          stdin=asyncio.subprocess.DEVNULL, stdout=log, stderr=log)
            log.close()
            deadline = time.time() + START_TIMEOUT
            while time.time() < deadline:
                if t.proc.returncode is not None:
                    raise web.HTTPBadGateway(text=f"tenant {t.id}: Eagle Live exited {t.proc.returncode} at start")
                try:
                    async with self.session.get(f"http://127.0.0.1:{t.port}/health",
                                                timeout=aiohttp.ClientTimeout(total=1)) as r:
                        if r.status == 200:
                            t.touch()
                            return
                except (aiohttp.ClientError, asyncio.TimeoutError):
                    pass
                await asyncio.sleep(0.1)
            await self.stop(t)
            raise web.HTTPGatewayTimeout(text=f"tenant {t.id}: Eagle Live did not answer /health in {START_TIMEOUT:.0f} s")

    async def stop(self, t: Tenant) -> None:
        p = t.proc
        if p is None or p.returncode is not None:
            return
        p.terminate()
        try:
            await asyncio.wait_for(p.wait(), 5)
        except asyncio.TimeoutError:
            p.kill()
            await p.wait()

    async def make_room(self, starting: str) -> None:
        cap = int(os.environ.get("EAGLE_LIVE_GATEWAY_MAX_RUNNING", "50"))
        up = sorted((t for t in self.live.values() if t.running and t.id != starting), key=lambda t: (t.streams > 0, t.last))
        while len(up) >= cap and up and up[0].streams == 0:
            await self.stop(up.pop(0))

    async def cull(self) -> None:
        idle = float(os.environ.get("EAGLE_LIVE_GATEWAY_IDLE", "0"))
        if idle <= 0:
            return
        for t in list(self.live.values()):
            if t.running and t.streams == 0 and time.time() - t.last > idle:
                await self.stop(t)


HUB = web.AppKey("hub", Hub)
PREFIX = web.RequestKey("vz_prefix", str) if hasattr(web, "RequestKey") else "vz_prefix"   # the public prefix, /t/<id> or /k/<token>


def bearer(req) -> str:
    return req.headers.get("Authorization", "").removeprefix("Bearer ").strip()


def admin_token() -> str:
    tok = os.environ.get("EAGLE_LIVE_GATEWAY_ADMIN_TOKEN", "")
    f = os.environ.get("EAGLE_LIVE_GATEWAY_ADMIN_TOKEN_FILE", "")
    if not tok and f:
        try:
            tok = Path(f).expanduser().read_text().strip()
        except OSError:
            tok = ""
    return tok


def require_admin(req) -> None:
    want = admin_token()
    if not want:
        raise web.HTTPNotFound(text="admin API off: set EAGLE_LIVE_GATEWAY_ADMIN_TOKEN or _FILE")
    if not hmac.compare_digest(bearer(req), want):
        raise web.HTTPUnauthorized(text="admin token required")


def urls(req, tid: str, token: str) -> dict:
    base = f"{req.scheme}://{req.host}"
    return {"url": f"{base}/t/{tid}", "server_url": f"{base}/k/{token}", "browser_url": f"{base}/t/{tid}/?token={token}"}


async def hub_health(req):
    h = req.app[HUB]
    return web.json_response({"ok": True, "tenants": len(h.reg.tenants), "running": sum(t.running for t in h.live.values())})


async def api_list(req):
    require_admin(req)
    h, now = req.app[HUB], time.time()
    rows = []
    for tid, meta in sorted(h.reg.tenants.items()):
        t = h.live.get(tid)
        rows.append({"id": tid, "created": meta["created"], "running": bool(t and t.running),
                     "streams": t.streams if t else 0, "idle_s": round(now - t.last) if t else None})
    return web.json_response({"tenants": rows})


async def api_add(req):
    require_admin(req)
    try:
        b = await req.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise web.HTTPBadRequest(text="body must be JSON {\"id\": ...}")
    try:
        out = req.app[HUB].reg.add(str((b or {}).get("id", "")))
    except KeyError:
        raise web.HTTPConflict(text="tenant exists")
    except ValueError as e:
        raise web.HTTPBadRequest(text=str(e))
    return web.json_response({**out, **urls(req, out["id"], out["token"])}, status=201)


def known(req) -> str:
    tid = req.match_info["tid"]
    if tid not in req.app[HUB].reg.tenants:
        raise web.HTTPNotFound(text="no such tenant")
    return tid


async def api_rotate(req):
    require_admin(req)
    tid = known(req)
    token = req.app[HUB].reg.rotate(tid)
    return web.json_response({"id": tid, "token": token, **urls(req, tid, token)})


async def api_stop(req):
    require_admin(req)
    tid = known(req)
    h = req.app[HUB]
    await h.stop(h.tenant(tid))
    return web.json_response({"id": tid, "running": False})


async def api_delete(req):
    require_admin(req)
    tid = known(req)
    h = req.app[HUB]
    await h.stop(h.tenant(tid))
    h.live.pop(tid, None)
    h.reg.remove(tid, purge=req.query.get("purge") in ("1", "true"))
    return web.json_response({"id": tid, "deleted": True})


def fwd_headers(req, t: Tenant) -> dict:
    out = {k: v for k, v in req.headers.items() if k.lower() not in HOP and k.lower() not in ("authorization", "cookie")}
    out["Authorization"] = f"Bearer {t.internal}"
    out["X-Forwarded-For"] = req.remote or ""
    out["X-Forwarded-Proto"] = req.scheme
    out["X-Forwarded-Prefix"] = req[PREFIX]
    return out


async def proxy_ws(req, h: Hub, t: Tenant, url: str):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(req)
    t.streams += 1
    try:
        async with h.session.ws_connect(url, headers={"Authorization": f"Bearer {t.internal}"}, heartbeat=20) as up:
            async def down_to_up():
                async for m in ws:
                    if m.type == aiohttp.WSMsgType.TEXT:
                        await up.send_str(m.data)
                    elif m.type == aiohttp.WSMsgType.BINARY:
                        await up.send_bytes(m.data)
                await up.close()

            async def up_to_down():
                async for m in up:
                    if m.type == aiohttp.WSMsgType.TEXT:
                        await ws.send_str(m.data)
                    elif m.type == aiohttp.WSMsgType.BINARY:
                        await ws.send_bytes(m.data)
                await ws.close()

            tasks = [asyncio.ensure_future(down_to_up()), asyncio.ensure_future(up_to_down())]
            _, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for p in pending:
                p.cancel()
    except aiohttp.ClientError:
        await ws.close(code=1011, message=b"tenant server unreachable")
    finally:
        t.streams -= 1
        t.touch()
    return ws


async def proxy(req, tid: str, tail: str, set_cookie: str | None = None):
    h = req.app[HUB]
    t = h.tenant(tid)
    await h.ensure(t)
    t.touch()
    q = [(k, v) for k, v in req.query.items() if k != "token"]
    url = f"http://127.0.0.1:{t.port}/{tail}"
    if req.headers.get("Upgrade", "").lower() == "websocket":
        return await proxy_ws(req, h, t, url.replace("http://", "ws://", 1) + ("?" + "&".join(f"{k}={v}" for k, v in q) if q else ""))
    data = await req.read() if req.can_read_body else None
    try:
        up = await h.session.request(req.method, url, params=q, headers=fwd_headers(req, t), data=data,
                                     allow_redirects=False, timeout=aiohttp.ClientTimeout(total=None, sock_connect=5))
    except aiohttp.ClientError as e:
        raise web.HTTPBadGateway(text=f"tenant {tid}: {type(e).__name__}")
    t.streams += 1
    try:
        resp = web.StreamResponse(status=up.status, reason=up.reason)
        for k, v in up.headers.items():
            if k.lower() in HOP:
                continue
            if k.lower() == "location" and v.startswith("/") and not v.startswith("//"):
                v = req[PREFIX] + v
            resp.headers.add(k, v)
        if "Content-Length" in up.headers:   # the body is passed through as is (auto_decompress off)
            resp.content_length = int(up.headers["Content-Length"])
        if set_cookie:
            resp.set_cookie(COOKIE.format(tid), set_cookie, path=f"/t/{tid}/", httponly=True,
                            secure=req.scheme == "https", samesite="Lax", max_age=30 * 86400)
        await resp.prepare(req)
        async for chunk in up.content.iter_any():
            await resp.write(chunk)
            t.touch()
        await resp.write_eof()
        return resp
    except (ConnectionResetError, asyncio.CancelledError):
        raise
    finally:
        t.streams -= 1
        t.touch()
        up.release()


async def by_name(req):
    tid = req.match_info["tid"]
    reg = req.app[HUB].reg
    if tid not in reg.tenants:
        raise web.HTTPNotFound(text="no such tenant")
    q = req.query.get("token", "")
    tok = bearer(req) or q or req.cookies.get(COOKIE.format(tid), "")
    if not reg.check(tid, tok):
        raise web.HTTPUnauthorized(text="tenant token required: Authorization: Bearer <token>, ?token=, or /k/<token>/",
                                   headers={"WWW-Authenticate": 'Bearer realm="eagle-live"'})
    req[PREFIX] = f"/t/{tid}"
    if q and req.method == "GET" and req.headers.get("Upgrade", "").lower() != "websocket":
        # a browser's first visit: keep the token in a cookie for /t/<id>/ and take it out of the address bar
        rest = [(k, v) for k, v in req.query.items() if k != "token"]
        loc = req.path + ("?" + "&".join(f"{k}={v}" for k, v in rest) if rest else "")
        r = web.HTTPFound(loc)
        r.set_cookie(COOKIE.format(tid), tok, path=f"/t/{tid}/", httponly=True, secure=req.scheme == "https",
                     samesite="Lax", max_age=30 * 86400)
        raise r
    return await proxy(req, tid, req.match_info.get("tail", ""))


async def by_key(req):
    tok = req.match_info["key"]
    tid = req.app[HUB].reg.by_token(tok)
    if not tid:
        raise web.HTTPUnauthorized(text="unknown key")
    req[PREFIX] = f"/k/{tok}"
    return await proxy(req, tid, req.match_info.get("tail", ""))


async def bare(req):
    raise web.HTTPFound(req.path + "/")


async def _culler(app):
    async def loop():
        while True:
            await asyncio.sleep(30)
            try:
                await app[HUB].cull()
            except Exception:  # noqa: BLE001
                pass
    task = asyncio.ensure_future(loop())
    yield
    task.cancel()


async def _session(app):
    app[HUB].session = aiohttp.ClientSession(auto_decompress=False, cookie_jar=aiohttp.DummyCookieJar())
    yield
    for t in list(app[HUB].live.values()):
        await app[HUB].stop(t)
    await app[HUB].session.close()


def make_app(reg: Registry | None = None) -> web.Application:
    app = web.Application(client_max_size=64 * 1024 * 1024)
    app[HUB] = Hub(reg or Registry(root_dir()))
    app.cleanup_ctx.append(_session)
    app.cleanup_ctx.append(_culler)
    r = app.router
    r.add_get("/hub/health", hub_health)
    r.add_get("/hub/api/tenants", api_list)
    r.add_post("/hub/api/tenants", api_add)
    r.add_post("/hub/api/tenants/{tid}/rotate", api_rotate)
    r.add_post("/hub/api/tenants/{tid}/stop", api_stop)
    r.add_delete("/hub/api/tenants/{tid}", api_delete)
    r.add_get("/t/{tid}", bare)
    r.add_route("*", "/t/{tid}/{tail:.*}", by_name)
    r.add_get("/k/{key}", bare)
    r.add_route("*", "/k/{key}/{tail:.*}", by_key)
    return app


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Eagle Live gateway: one isolated Eagle Live per tenant behind one port")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default=os.environ.get("EAGLE_LIVE_GATEWAY_HOST", "127.0.0.1"))
    s.add_argument("--port", type=int, default=int(os.environ.get("EAGLE_LIVE_GATEWAY_PORT", "8780")))
    a = sub.add_parser("add")
    a.add_argument("id")
    sub.add_parser("list")
    rt = sub.add_parser("rotate")
    rt.add_argument("id")
    rm = sub.add_parser("remove")
    rm.add_argument("id")
    rm.add_argument("--purge", action="store_true")
    o = ap.parse_args(argv)
    reg = Registry(root_dir())
    if o.cmd == "serve":
        web.run_app(make_app(reg), host=o.host, port=o.port, print=None, shutdown_timeout=2.0)
        return 0
    if o.cmd == "list":
        print(json.dumps([{"id": k, "created": v["created"]} for k, v in sorted(reg.tenants.items())]))
        return 0
    if o.cmd not in ("add",) and o.id not in reg.tenants:
        print(f"no such tenant: {o.id}", file=sys.stderr)
        return 1
    if o.cmd == "add":
        try:
            print(json.dumps(reg.add(o.id)))
        except KeyError:
            print(f"tenant exists: {o.id}", file=sys.stderr)
            return 1
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 2
    elif o.cmd == "rotate":
        print(json.dumps({"id": o.id, "token": reg.rotate(o.id)}))
    elif o.cmd == "remove":
        reg.remove(o.id, purge=o.purge)
        print(json.dumps({"id": o.id, "deleted": True}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
