"""Call rooms: the media plane a call's audio travels on. One LiveKit room per call, short-lived per-room tokens, the room
deleted when the call ends. Nothing here names a host, a user, a fleet or an agent room.

A call is `c_<uuid>` and its room is `call-<uuid>` (the same uuid). A token is only ever minted for a room of that shape,
so a capture agent, an STT worker or a viewer can never be handed an agent's room (or any other shared room) by Eagle Live.

Media plane (EAGLE_LIVE_MEDIA):
  local (default)  single-user, no media server: a call opens with no room; capture posts lines straight to /calls/transcript
                   on this server. Nothing to install, nothing to key.
  livekit          your own LiveKit server (self-hosted, Apache-2.0) or LiveKit Cloud; the same code for both.
                   EAGLE_LIVE_LIVEKIT_URL         the ws(s):// URL a capture agent / viewer connects to (as the client sees it)
                   EAGLE_LIVE_LIVEKIT_API_URL     the http(s):// URL this server reaches RoomService on (default: from the ws URL)
                   EAGLE_LIVE_LIVEKIT_API_KEY     your API key (BYOK)
                   EAGLE_LIVE_LIVEKIT_API_SECRET  its secret (or EAGLE_LIVE_LIVEKIT_API_SECRET_FILE, a file holding it)
                   EAGLE_LIVE_LIVEKIT_TOKEN_TTL   token lifetime in seconds (default 21600, a long call; max 86400)
  off              no media plane: POST /calls refuses (the server stays a display and API only).

Roles (one token each, for one room):
  capture   publishes the call's audio tracks `me` (mic) and `them` (system loopback); subscribes to nothing
  stt       subscribes to the room's audio, publishes data (transcript lines); never publishes audio
  viewer    data only: receives the room's data messages; publishes nothing, subscribes to no track
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import time
import uuid
from pathlib import Path

ROOM_RE = re.compile(r"^call-([0-9a-f]{32})$")
CALL_RE = re.compile(r"^c_([0-9a-f]{32})$")
ROLES = ("capture", "stt", "viewer")
TRACKS = ("me", "them")
DEFAULT_TTL = 6 * 3600
MAX_TTL = 24 * 3600
IDENT_RE = re.compile(r"^[A-Za-z0-9_.:@-]{1,64}$")


class MediaError(Exception):
    """A media-plane request that cannot be served: bad config, a bad room, RoomService down. `status` is the HTTP code."""

    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


# ---------------------------------------------------------------- ids


def new_call() -> tuple[str, str]:
    """(call_id, room) for a new call: `c_<uuid>` and `call-<uuid>`."""
    u = uuid.uuid4().hex
    return f"c_{u}", f"call-{u}"


def room_for(call_id: str) -> str:
    m = CALL_RE.match(str(call_id or ""))
    if not m:
        raise MediaError(f"not a call id: {str(call_id)[:80]!r} (want c_<uuid>)", 404)
    return f"call-{m.group(1)}"


def check_room(room: str) -> str:
    """The room, if it is a per-call room; else MediaError. The only gate every token passes through."""
    if not ROOM_RE.match(str(room or "")):
        raise MediaError(f"refused: {str(room)[:80]!r} is not a per-call room (call-<uuid>); Eagle Live mints tokens for no other room", 403)
    return room


# ---------------------------------------------------------------- config


def mode() -> str:
    v = (os.environ.get("EAGLE_LIVE_MEDIA") or "local").strip().lower()
    if v not in ("local", "livekit", "off"):
        raise MediaError(f"EAGLE_LIVE_MEDIA={v!r}: use local, livekit or off", 500)
    return v


def _secret() -> str:
    s = os.environ.get("EAGLE_LIVE_LIVEKIT_API_SECRET", "").strip()
    f = os.environ.get("EAGLE_LIVE_LIVEKIT_API_SECRET_FILE", "").strip()
    if not s and f:
        try:
            s = Path(f).expanduser().read_text().strip()
        except OSError as e:
            raise MediaError(f"EAGLE_LIVE_LIVEKIT_API_SECRET_FILE: {e.strerror}", 500)
    return s


def livekit_config() -> dict:
    """{url, api_url, key, secret, ttl} for mode livekit; MediaError naming the first missing setting."""
    url = os.environ.get("EAGLE_LIVE_LIVEKIT_URL", "").strip().rstrip("/")
    key = os.environ.get("EAGLE_LIVE_LIVEKIT_API_KEY", "").strip()
    secret = _secret()
    for name, val in (("EAGLE_LIVE_LIVEKIT_URL", url), ("EAGLE_LIVE_LIVEKIT_API_KEY", key), ("EAGLE_LIVE_LIVEKIT_API_SECRET", secret)):
        if not val:
            raise MediaError(f"EAGLE_LIVE_MEDIA=livekit needs {name}", 500)
    if not re.match(r"^(wss?|https?)://", url):
        raise MediaError(f"EAGLE_LIVE_LIVEKIT_URL={url!r}: want ws://, wss://, http:// or https://", 500)
    api = os.environ.get("EAGLE_LIVE_LIVEKIT_API_URL", "").strip().rstrip("/")
    if not api:
        api = re.sub(r"^ws", "http", url)
    try:
        ttl = int(os.environ.get("EAGLE_LIVE_LIVEKIT_TOKEN_TTL") or DEFAULT_TTL)
    except ValueError:
        raise MediaError("EAGLE_LIVE_LIVEKIT_TOKEN_TTL must be a whole number of seconds", 500)
    return {"url": url, "api_url": api, "key": key, "secret": secret, "ttl": max(60, min(ttl, MAX_TTL))}


def settings() -> dict:
    """What GET /calls/media shows: the mode and whether it is ready. Never a key or a secret."""
    try:
        m = mode()
    except MediaError as e:
        return {"media": "invalid", "ready": False, "error": str(e)}
    out = {"media": m, "room_per_call": m == "livekit", "room_pattern": "call-<uuid>"}
    if m == "livekit":
        try:
            c = livekit_config()
            out.update(ready=True, url=c["url"], token_ttl=c["ttl"])
        except MediaError as e:
            out.update(ready=False, error=str(e))
    else:
        out["ready"] = m == "local"
    return out


# ---------------------------------------------------------------- tokens (LiveKit access tokens: HS256 JWT, video grant)


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def jwt_hs256(claims: dict, secret: str) -> str:
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps(claims, separators=(",", ":")).encode())
    sig = hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{_b64(sig)}"


def claims_of(token: str) -> dict:
    """The (unverified) claims of a token: what a capture agent reads to see which room it was handed."""
    try:
        p = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
    except (IndexError, ValueError):
        return {}


def grant(role: str, room: str) -> dict:
    check_room(room)
    g = {"room": room, "roomJoin": True, "canUpdateOwnMetadata": False, "hidden": role == "stt"}
    if role == "capture":
        g.update(canPublish=True, canSubscribe=False, canPublishData=False,
                 canPublishSources=["microphone", "screen_share_audio"])
    elif role == "stt":
        g.update(canPublish=False, canSubscribe=True, canPublishData=True)
    elif role == "viewer":
        g.update(canPublish=False, canSubscribe=False, canPublishData=False)
    else:
        raise MediaError(f"role {role!r}: use one of {', '.join(ROLES)}", 400)
    return g


def mint(role: str, room: str, identity: str = "", cfg: dict | None = None, now: float | None = None) -> dict:
    """A token for one role in one per-call room: {token, url, room, identity, role, expires_at}."""
    cfg = cfg or livekit_config()
    check_room(room)
    identity = identity or f"{role}-{uuid.uuid4().hex[:8]}"
    if not IDENT_RE.match(identity):
        raise MediaError("identity: 1-64 of letters, digits and _.:@-", 400)
    t = int(now if now is not None else time.time())
    claims = {"iss": cfg["key"], "sub": identity, "name": identity, "nbf": t - 10, "exp": t + cfg["ttl"],
              "jti": uuid.uuid4().hex, "video": grant(role, room),
              "attributes": {"role": role, "eagle-live": "call"}, "metadata": json.dumps({"role": role})}
    if role == "capture":
        claims["attributes"]["tracks"] = ",".join(TRACKS)
    return {"token": jwt_hs256(claims, cfg["secret"]), "url": cfg["url"], "room": room, "identity": identity,
            "role": role, "expires_at": claims["exp"]}


def admin_token(room: str, cfg: dict) -> str:
    """A 2-minute server token for RoomService calls on one per-call room."""
    check_room(room)
    t = int(time.time())
    return jwt_hs256({"iss": cfg["key"], "sub": "eagle-live-server", "nbf": t - 10, "exp": t + 120,
                      "video": {"room": room, "roomCreate": True, "roomAdmin": True, "roomList": True}}, cfg["secret"])


# ---------------------------------------------------------------- RoomService (Twirp over HTTP JSON)


async def _twirp(method: str, payload: dict, room: str, cfg: dict) -> dict:
    import aiohttp
    url = f"{cfg['api_url']}/twirp/livekit.RoomService/{method}"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.post(url, json=payload, headers={"Authorization": f"Bearer {admin_token(room, cfg)}"}) as r:
                txt = await r.text()
                if r.status != 200:
                    raise MediaError(f"LiveKit {method}: HTTP {r.status}: {txt[:200]}", 502)
                return json.loads(txt or "{}")
    except aiohttp.ClientError as e:
        raise MediaError(f"LiveKit {method}: {type(e).__name__}: {e}", 502)


async def create_room(room: str, cfg: dict | None = None) -> dict:
    cfg = cfg or livekit_config()
    check_room(room)
    # empty_timeout: a room nobody joined goes away by itself; departure_timeout: so does one everybody left
    return await _twirp("CreateRoom", {"name": room, "empty_timeout": 600, "departure_timeout": 120, "max_participants": 8,
                                        "metadata": json.dumps({"eagle-live": "call"})}, room, cfg)


async def delete_room(room: str, cfg: dict | None = None) -> None:
    cfg = cfg or livekit_config()
    check_room(room)
    try:
        await _twirp("DeleteRoom", {"room": room}, room, cfg)
    except MediaError as e:
        if "not_found" not in str(e) and "404" not in str(e):
            raise
