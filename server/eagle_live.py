#!/usr/bin/env python3
"""eagle_live.py: the Eagle Live server. A display, driven over HTTP.

Eagle Live does no listening, no speech-to-text and no language-model work. It shows what is posted to it: the live
call transcript (ME / THEM lines), short bullets to say next and a status line. Whatever
does the listening and the thinking (an agent, a script, a person with curl) posts to this API, and
every window on /feed redraws. The full contract is docs/openapi.yaml; connectors/ has an MCP client.

  HTTP  GET  /health                         server state (the desktop app polls it); "commit" (the process's start commit), "ui": {commit, hash} of app/ui (commit read from disk)
        GET  /ui/<file>  the app's page (app/ui/*), read from disk on every request: UI changes need no app rebuild
        POST /call/start  {"call_id"?, "title"?}     POST /call/end
        POST /lines       {"ch": "me"|"them", "text", "final"?: true, "t_audio_end"?}   one line or {"lines": [...]}
        GET  /transcript  ?since=<seq>       the current call's final lines
        POST /bullets     {"bullets": ["..", ".."], "for"?: "<what they answer>", "t_audio_end"?}   a card on the Calls tab
        POST /status      {"text"}
        GET  /buildlog    tail of a plain-text log      GET /openapi.yaml
        GET  /settings                                       the read-only SETTINGS rows ({"call_live"})
        GET  /desks · POST /desks/open {"id"}   desks to open (EAGLE_LIVE_DESKS_CMD, EAGLE_LIVE_DESK_OPEN_CMD)
        GET  /agents      the team's liveness (EAGLE_LIVE_AGENTS_DIR)
        GET  /state       the app's build, its front tab and whether writes are on
        The prompter, the record queue and their routes moved to Universe (fleet#18802): those paths answer 410 {"moved_to": "universe"}.
  WS    /feed     ← {"type": "status"|"line"|"interim"|"suggestion"|"delta"|"done"|"cancel", ..., "t"}

Configuration is environment variables, optionally loaded from a KEY=VALUE file (see eagle-live.env.example):
`--config <file>`, else $EAGLE_LIVE_CONFIG, else ./eagle-live.env if it exists. A variable already set wins over the file.
Set EAGLE_LIVE_TOKEN to require `Authorization: Bearer <token>` on every POST.

  eagle_live.py [--host 127.0.0.1] [--port 8786]
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import hashlib
import hmac
import json
import os
import mimetypes
import re
import shlex
import time
from pathlib import Path

from aiohttp import web

import auth
import practice
import callinsight
import callrec
import callstamps
import callmemory
import callrooms
import calendar_view
import session_data
import session_rundown
import livecoach
import practice_live
import state_store
import audio_stt
from prepgen import profile as prof, generate as pgen, gate as pgate, stamp as pstamp
from prep import store as prep_store   # the per-call prep folder (practice_live puts the repo root on sys.path)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def load_config(path: str | os.PathLike | None) -> Path | None:
    """Load KEY=VALUE lines (blank lines and # comments skipped, optional quotes stripped, ~ and $VARS expanded)
    into os.environ without overriding anything already set. Returns the file read, or None."""
    p = Path(path) if path else None
    if p is None or not p.is_file():
        return None
    for raw in p.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip().removeprefix("export ").strip(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        os.environ.setdefault(k, os.path.expandvars(os.path.expanduser(v)))
    return p


def _config_arg() -> str | None:
    import sys
    for i, a in enumerate(sys.argv):
        if a == "--config" and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
        if a.startswith("--config="):
            return a.split("=", 1)[1]
    return os.environ.get("EAGLE_LIVE_CONFIG") or ("eagle-live.env" if Path("eagle-live.env").is_file() else None)


CONFIG_FILE = load_config(_config_arg()) if __name__ == "__main__" else None
DATA = Path(os.environ.get("EAGLE_LIVE_DATA", Path.home() / ".eagle-live"))
practice_live.setup(DATA)
LOG = Path(os.environ.get("EAGLE_LIVE_LOG", DATA / "events.jsonl"))
TOKEN = os.environ.get("EAGLE_LIVE_TOKEN", "")
# A shell command whose exit 0 means "a call wants the laptop camera now" (for example: the meeting browser is open).
# /health reports it as cam_wanted and the desktop app publishes the camera by itself while it is true, so nobody has
# to click Join call (and the meeting never shows "camera might be blocked" over a black frame). Empty = always false.
CAM_WANTED_CMD = os.environ.get("EAGLE_LIVE_CAM_WANTED_CMD", "")
CAM_WANTED_TTL = float(os.environ.get("EAGLE_LIVE_CAM_WANTED_TTL", "2"))
BUILD_LOG = Path(os.environ.get("EAGLE_LIVE_BUILD_LOG", DATA / "build-log.md"))
MAX_LINES = int(os.environ.get("EAGLE_LIVE_MAX_LINES", "5000"))   # a call keeps at most this many lines in memory
# The agent's own settings, desks and team (the deployment's issue 13798: "Scout == Eagle Live", every setting in Eagle Live). All optional:
# unset = the panel says it is not configured, never a made-up value.
DESKS_CMD = os.environ.get("EAGLE_LIVE_DESKS_CMD", "")      # prints a JSON list [{"id", "name", "agent"?, "detail"?}]
DESK_OPEN_CMD = os.environ.get("EAGLE_LIVE_DESK_OPEN_CMD", "")   # opens one desk; "{id}" is replaced by the desk's id
AGENTS_DIR = os.environ.get("EAGLE_LIVE_AGENTS_DIR", "")    # one <agent>.json per agent (its liveness), read on each GET
CHANNELS = ("me", "them")


def log_event(ev: dict) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a") as f:
            f.write(json.dumps(ev) + "\n")
    except OSError:
        pass


class Feed:
    """Every connected /feed WebSocket; send() stamps `t` and drops a client that cannot take the frame."""

    def __init__(self):
        self.clients: set[web.WebSocketResponse] = set()

    async def send(self, frame: dict) -> dict:
        frame = {**frame, "t": time.time()}
        for ws in list(self.clients):
            try:
                await ws.send_json(frame)
            except Exception:  # noqa: BLE001
                self.clients.discard(ws)
        return frame


class Call:
    """One call: an id, a title, and its final lines in order. Nothing here listens; lines arrive over POST /lines."""

    def __init__(self, call_id: str, title: str = ""):
        self.id, self.title, self.t0 = call_id, title, time.time()
        self.lines: list[dict] = []
        self.seq = 0
        self.bullets = 0

    def add(self, ch: str, text: str, t: float, **extra) -> dict:
        self.seq += 1
        line = {"seq": self.seq, "ch": ch, "text": text, "t": t, **{k: v for k, v in extra.items() if v is not None}}
        self.lines.append(line)
        del self.lines[:-MAX_LINES]
        return line


class State:
    """The server's mutable state, one object on the app (aiohttp freezes the app's own keys once it starts)."""

    def __init__(self, feed: Feed, call: Call | None):
        self.feed, self.call = feed, call


STATE: web.AppKey[State] = web.AppKey("eagle-live", State)


def S(app: web.Application) -> State:
    return app[STATE]


def new_call_id() -> str:
    return time.strftime("call-%Y%m%dT%H%M%S")


# ---------- auth + body helpers ----------

def authorized(req) -> bool:
    """The display API (EAGLE_LIVE_TOKEN, a shared bearer for the app); a user's own write token is accepted too."""
    if not TOKEN:
        return True
    got = req.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    return hmac.compare_digest(got, TOKEN) or write_allowed(req)


async def body(req) -> dict:
    if not authorized(req):
        raise web.HTTPUnauthorized(text=json.dumps({"error": "bad or missing bearer token"}), content_type="application/json")
    try:
        b = await req.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise web.HTTPBadRequest(text=json.dumps({"error": "body is not JSON"}), content_type="application/json")
    if not isinstance(b, dict):
        raise web.HTTPBadRequest(text=json.dumps({"error": "body must be a JSON object"}), content_type="application/json")
    return b


def bad(msg: str, status: int = 400):
    return web.json_response({"error": msg}, status=status)


# ---------- the call: start, end, lines, transcript, bullets, status ----------

async def ensure_call(app, call_id: str | None = None, title: str = "") -> Call:
    if S(app).call is None:
        # one call, one id: a call opened by POST /calls has its c_<uuid>; the feed call carries it too
        S(app).call = Call(call_id or ((CALLS.get("media") or {}).get("call_id") if CALLS.get("active") else None) or new_call_id(), title)
        await S(app).feed.send({"type": "status", "text": f"call {S(app).call.id} live"})
        log_event({"t": time.time(), "ev": "call_start", "call": S(app).call.id})
    return S(app).call


async def call_start(req):
    """POST /call/start {"call_id"?, "title"?}: the MCP start_call and the old agents' way to open a call. One call model: this opens
    the same call POST /calls/start does (CALLS active, so /lines, /bullets, /calls/transcript and the Calls tab work), and keeps the
    legacy feed call beside it. Never during a calendar "AI interview" event (the same refusal as every capture start)."""
    b = await body(req)
    app = req.app
    why = await practice_live.capture_block("capture")
    if why:
        return web.json_response({"ok": False, "error": why, "refused": True}, status=409)
    title = str(b.get("title") or "") or (CALLS.get("armed") or {}).get("title") or ""
    if policy_off(title):
        return capture_refused("start", title)
    if S(app).call:
        await end_call(app)
    await _media_release()
    media = await _call_media()
    _open_call(title, media)
    c = await ensure_call(app, str(b.get("call_id") or "") or (media or {}).get("call_id") or None, title)   # one call, one id
    return web.json_response({"call_id": c.id, "title": CALLS["title"], "active": True})


async def end_call(app) -> Call | None:
    c = S(app).call
    S(app).call = None
    if c:
        log_event({"t": time.time(), "ev": "call_end", "call": c.id, "lines": len(c.lines)})
        await S(app).feed.send({"type": "status", "text": "call ended"})
    return c


def _list_text(v, n=12, cap=300) -> list[str]:
    if isinstance(v, str):
        v = [x.strip().removeprefix("- ").strip() for x in v.splitlines()]
    return [str(x).strip()[:cap] for x in (v if isinstance(v, list) else []) if str(x).strip()][:n]


FU_STATES = ("none", "drafted", "sent", "scheduled", "needs-you")


def call_completed(lines: list[dict], b: dict) -> bool:
    """Did the call actually happen? An explicit `completed` (bool) from the agent wins; otherwise a call is done only when both sides
    spoke (a final ME line and a final THEM line). Tyler 12-11 (ask 9490): "TERAC workplace technology adoption 155 voice interview
    it's saying done, but it's obviously not done": a call that was opened and ended with no conversation must never read "done"."""
    if isinstance(b.get("completed"), bool):
        return b["completed"]
    sides = {str(l.get("ch") or l.get("speaker") or "").lower() for l in lines if l.get("final", True) and str(l.get("text") or "").strip()}
    return {"me", "them"} <= sides


def postcall_build(c, b: dict) -> dict:
    """The post-call panel's content, from POST /call/end. `summary`, `asks` (what they asked for), `followup` (status:
    none|drafted|sent|scheduled|needs-you, draft: text) and `build` (one line) come from the agent. Without `asks` the
    questions THEM asked (final lines with a "?") stand in, so the panel is never empty after a real call. `completed`
    (call_completed) says whether the call really happened: the panel reads "done" only when it did."""
    lines = list(c.lines) if c else []
    if not lines:   # a call opened by /calls/start or Start listening keeps its lines on the Calls transcript, not on a feed Call
        lines = [{"ch": str(l.get("speaker") or "").lower(), "text": l.get("text", ""), "final": True}
                 for l in CALLS.get("transcript") or [] if l.get("final")]
    asks = _list_text(b.get("asks"))
    if not asks:
        asks = [l["text"][:300] for l in lines if l.get("ch") == "them" and "?" in l["text"]][-8:]
    fu = b.get("followup") if isinstance(b.get("followup"), dict) else {}
    status = str(fu.get("status") or b.get("followup_status") or "none").lower()
    return {"call_id": c.id if c else None, "title": (c.title if c else "") or CALLS.get("title", ""),
            "ended_at": time.time(), "lines": len([l for l in lines if l.get("final", True)]),
            "summary": _calls_text(b.get("summary"), 3000), "asks": asks,
            "followup": {"status": status if status in FU_STATES else "none",
                         "draft": _calls_text(fu.get("draft") or b.get("followup_draft"), 3000)},
            "build": _calls_text(b.get("build"), 300), "completed": call_completed(lines, b)}


async def call_end(req):
    b = await body(req)
    media_id = (CALLS.get("media") or {}).get("call_id") if CALLS.get("active") else None   # the call actually open, when it was opened through /calls/start
    c = await end_call(req.app)
    await _media_release()    # the call's own room goes with it
    CALLS["active"] = False   # an ended call is not listening: no NOT LISTENING banner on the After-call view
    if c or any(b.get(k) for k in ("summary", "asks", "followup", "build")):
        CALLS["postcall"] = postcall_build(c, b)
    if CALLS.get("postcall"):   # spec 005: the call's speed after the call
        sp = callstamps.summarize(CALLS["cards"])
        CALLS["postcall"]["speed"] = {"text": callstamps.line_text(sp), "hops": sp["hops"], "target_met": sp["target_met"]}
    _rec_meta(ended_at=time.time(), postcall=CALLS.get("postcall"))
    aid = _insight_run(c.id if c else media_id)
    if aid and CALLS.get("postcall"):   # the after-call card Tyler sees carries the analysis summary
        CALLS["postcall"]["analysis_id"] = aid
        CALLS["postcall"]["analysis_summary"] = (callinsight.load(DATA, aid) or {}).get("summary", "")
    _calls_save()
    return web.json_response({"ok": True, "call_id": c.id if c else media_id, "lines": len(c.lines) if c else 0,
                              "postcall": CALLS["postcall"], "analysis_id": aid})


def call_open() -> bool:
    """True only while a call is open: Start listening / POST /calls/start set it, an ended call clears it. The Calls tab shows real call lines only."""
    return bool(CALLS.get("active"))


def refuse_no_call(req, what: str) -> "web.Response":
    """A transcript line or card with no call open (12-10: a fleet worker's post_line put 'Fleet worker asks Tyler...' on the Calls tab): refused 409, and the
    caller is logged (route, peer address, user agent) so the writer can be found. The rehearsal tool opens a call first (POST /calls/start), so it is unaffected."""
    log_event({"t": time.time(), "ev": "refused_no_call", "what": what, "route": req.path, "peer": req.remote, "ua": req.headers.get("User-Agent", "")[:80]})
    return web.json_response({"ok": False, "refused": True, "error": "no call is open: Calls shows real call lines only (Start listening first)"}, status=409)


async def lines(req):
    """POST /lines: one {"ch", "text", "final"?} or {"lines": [...]}. A final line is kept in the transcript and
    drawn; a non-final one ("final": false) is the live interim under it. A line with no call open starts one."""
    b = await body(req)
    if not call_open():
        return refuse_no_call(req, "line")
    items = b["lines"] if isinstance(b.get("lines"), list) else [b]
    out = []
    for it in items:
        if not isinstance(it, dict):
            return bad("each line must be an object")
        ch, text = str(it.get("ch", "")).lower(), str(it.get("text", "")).strip()
        if ch not in CHANNELS:
            return bad('"ch" must be "me" or "them"')
        if not text:
            continue
        if it.get("final", True) is False:
            await S(req.app).feed.send({"type": "interim", "ch": ch, "text": text})
            calls_put_line(ch, text, final=False)
            continue
        c = await ensure_call(req.app)
        now = time.time()
        t_end = it.get("t_audio_end")
        t_end = float(t_end) if isinstance(t_end, (int, float)) else None
        line = c.add(ch, text, now, t_audio_end=t_end, final_s=round(now - t_end, 3) if t_end else None,
                     source=str(it["source"])[:64] if it.get("source") else None)
        await S(req.app).feed.send({"type": "line", **{k: v for k, v in line.items() if k != "t"}})
        calls_put_line(ch, text, final=True)
        log_event({"t": now, "ev": "line", "call": c.id, "seq": line["seq"], "ch": ch, "final_s": line.get("final_s")})
        out.append(line["seq"])
    return web.json_response({"call_id": S(req.app).call.id if S(req.app).call else None, "seq": out})


def _calls_rows(since: int) -> list[dict]:
    """The open call's FINAL lines from the one transcript (what the Calls tab shows), as {seq, ch, text}: GET /transcript, so
    read_transcript sees lines whichever route wrote them (/lines, /calls/transcript from the STT worker)."""
    return [{"seq": l["id"], "ch": "me" if l.get("speaker") == "ME" else "them", "text": l["text"]}
            for l in CALLS["transcript"] if l.get("final") and l["id"] > since]


async def transcript(req):
    c = S(req.app).call
    try:
        since = int(req.query.get("since", "0"))
    except ValueError:
        return bad("since must be an integer")
    if call_open():   # one call model: the Calls tab's transcript is the transcript
        rows = _calls_rows(since)
        if req.query.get("format") == "text":
            return web.Response(text="".join(f"{'ME' if r['ch'] == 'me' else 'THEM'}: {r['text']}\n" for r in rows))
        cid = (CALLS.get("media") or {}).get("call_id") or (c.id if c else "c_" + str(CALLS.get("rec_id") or "open"))
        return web.json_response({"call_id": cid, "title": CALLS.get("title"), "lines": rows})
    if req.query.get("format") == "text":
        rows = [f"{'ME' if l['ch'] == 'me' else 'THEM'}: {l['text']}" for l in (c.lines if c else []) if l["seq"] > since]
        return web.Response(text="\n".join(rows) + ("\n" if rows else ""))
    return web.json_response({"call_id": c.id if c else None, "title": c.title if c else None,
                              "lines": [l for l in (c.lines if c else []) if l["seq"] > since]})


async def bullets(req):
    """POST /bullets {"bullets": [...]} puts one card on the app's Calls tab (the same store as POST /calls/card: ASKED =
    "for", SAY = the bullets) and sends the suggestion/delta/done frames /feed listeners (feed.html) draw."""
    b = await body(req)
    items = b.get("bullets")
    if isinstance(items, str):
        items = [s for s in (x.strip().removeprefix("- ").strip() for x in items.splitlines()) if s]
    if not isinstance(items, list) or not items or not all(isinstance(x, str) and x.strip() for x in items):
        return bad('"bullets" must be a non-empty list of strings')
    if not call_open():
        return refuse_no_call(req, "bullets")
    c = await ensure_call(req.app)
    if calls_no_cards():   # listen-only: nothing to show, nothing sent to any feed listener
        return web.json_response({"suppressed": True, "mode": "listen", "call_id": c.id})
    c.bullets += 1
    sid = f"{c.id}-b{c.bullets}"
    feed = S(req.app).feed
    t_end = b.get("t_audio_end")
    await feed.send({"type": "suggestion", "sid": sid, "for": str(b.get("for") or "")[:400]})
    first = {"type": "delta", "sid": sid, "text": "\n".join("- " + x.strip() for x in items[:6])}
    if isinstance(t_end, (int, float)):
        first["first_glyph_s"] = round(time.time() - float(t_end), 3)
    await feed.send(first)
    await feed.send({"type": "done", "sid": sid})
    calls_put_card(str(b.get("for") or ""), "\n".join("- " + x.strip() for x in items[:6]), "")   # the Calls tab shows it
    log_event({"t": time.time(), "ev": "bullets", "call": c.id, "sid": sid, "n": len(items),
               "first_glyph_s": first.get("first_glyph_s")})
    return web.json_response({"sid": sid, "call_id": c.id})


async def status(req):
    b = await body(req)
    text = str(b.get("text", "")).strip()
    if not text:
        return bad('"text" is required')
    await S(req.app).feed.send({"type": "status", "text": text[:300]})
    return web.json_response({"ok": True})


# ---------- the agent's settings, desks and team (the deployment's issue 13798) ----------
# The app's SETTINGS panel reads GET /settings. DESKS lists EAGLE_LIVE_DESKS_CMD's
# output and POST /desks/open {"id"} runs EAGLE_LIVE_DESK_OPEN_CMD for a listed id only. AGENTS summarizes every JSON
# file in EAGLE_LIVE_AGENTS_DIR: {agent, health, at, reasons, doing} from its `liveness` block (or the top level).

async def settings(req):
    """GET: the read-only rows of the SETTINGS panel. call_live is the call state this server already holds."""
    return web.json_response({"call_live": bool(CALLS["active"])})


# ---------- PREP: interview packs (UTO-11765). One JSON file per venue in $EAGLE_LIVE_DATA/prep/<venue>.json ----------
PREP_DIR = Path(os.environ.get("EAGLE_LIVE_PREP_DIR", DATA / "prep"))
STORE = state_store.make_store(DATA, dirs={"packs": PREP_DIR})   # spec 006 T004: queue, calls and packs go through one interface (local disk or GCS)


def shipped_prep() -> Path:
    """The packs that ship with the server (UTO-11760); a file in PREP_DIR wins."""
    return Path(os.environ.get("EAGLE_LIVE_SHIPPED_PREP") or HERE / "prep")


def _prep_files() -> dict[str, list[Path]]:
    """venue slug -> pack files (PREP_DIR first). UTO-14072: the list and the open use the same slug, so every listed pack opens."""
    return practice_live.pack_files((PREP_DIR, shipped_prep()))


def _prep_pack(paths: list[Path]) -> dict | None:
    for p in paths:
        if (d := practice_live.read_pack(p)) is not None:   # UTO-23051: an unstamped hand-written pack is refused here too
            return d
    return None


async def _prep_blocked():
    """The calendar's "AI interview" slot covers Prep too (reads, not only capture): a 409 with the reason, never the packs, in the slot."""
    why = await practice_live.capture_block("prep")
    return web.json_response({"ok": False, "error": why, "refused": True}, status=409) if why else None


async def prep_list(req):
    """GET /prep: the venues that have a pack: {venue, title, questions (count)}."""
    if (b := await _prep_blocked()):
        return b
    rows = []
    for v, paths in sorted(_prep_files().items()):
        d = _prep_pack(paths)
        if d:
            row = {"venue": v, "title": str(d.get("title") or v), "questions": len(d.get("questions") or [])}
            if (d.get("interview") or {}).get("when"):
                row["when"] = d["interview"]["when"]
            if (d.get("interview") or {}).get("format"):
                row["format"] = d["interview"]["format"]
            rows.append(row)
    return web.json_response({"ok": True, "packs": rows})


async def prep_pack(req):
    """GET /prep/{venue}: one pack: {venue, title, questions: [{q, a, source}]}."""
    if (b := await _prep_blocked()):
        return b
    venue = practice_live.venue_of(req.match_info["venue"])
    d = _prep_pack(_prep_files().get(venue, [])) if venue else None
    if d is None:
        return bad("no prep pack for " + (venue or repr(req.match_info["venue"][:60])), 404)
    return web.json_response({"ok": True, **d, "venue": venue})


# ---------- PREP GENERATION + PROFILE (UTO-11765). Profile: $EAGLE_LIVE_DATA/profiles/<user>.json, 0600; writes need the write secret ----------
PREP_JOBS: dict[str, dict] = {}


def _user(req) -> str:
    return (req.query.get("user") or "default").lower()


async def profile_get(req):
    """GET /profile?user=: the user's profile, or 404. Never listed to anyone but the caller of this loopback server."""
    try:
        p = prof.load(DATA, _user(req))
    except prof.ProfileError as e:
        return bad(str(e), 400)
    return web.json_response({"ok": True, "profile": p.to_dict(), "hard_checks": p.hard_checks()}) if p else bad("no profile for " + _user(req), 404)


async def profile_put(req):
    """PUT /profile?user= (write secret): validate and store the whole profile."""
    if not write_allowed(req):
        return bad("writes need a Eagle Live write token (or the shared write secret)", 403)
    try:
        p = prof.from_dict(await req.json(), _user(req))
    except ValueError as e:
        return bad(str(e), 400)
    prof.save(DATA, p)
    return web.json_response({"ok": True, "user": p.user, "hard_checks": p.hard_checks()})


async def _gen_job(jid: str, p, job):
    import mock_llm
    try:
        pack = await pgen.generate(p, job)
        if len(pack["questions"]) < 3:
            raise mock_llm.LLMUnavailable("fewer than 3 answers passed the copy gate; nothing saved")
        if (bad := pgate.lint_pack(pack)):   # the full-sentence check, whole pack, before anything is saved
            raise mock_llm.LLMUnavailable("full-sentence check failed; nothing saved: " + bad[0])
        pack = pstamp.stamp(pack)
        STORE.put("packs", f"{pack['venue']}.json", json.dumps(pack, indent=1, ensure_ascii=False))   # replaces the old pack whole
        PREP_JOBS[jid].update(state="done", venue=pack["venue"], questions=len(pack["questions"]), dropped=pack["generated"]["dropped"])
    except Exception as e:  # noqa: BLE001 - the job reports the real reason, never a placeholder pack
        PREP_JOBS[jid].update(state="failed", error=f"{type(e).__name__}: {e}")


async def prep_generate(req):
    """POST /prep/generate (write secret) {company, role, venue?, post_text?, research?, when?, format?, user?} -> 202 {job}. Poll GET /prep/generate/<job>."""
    if not write_allowed(req):
        return bad("writes need a Eagle Live write token (or the shared write secret)", 403)
    if (b := await _prep_blocked()):
        return b
    try:
        d = await req.json()
        user = str(d.get("user") or "default").lower()
        p = prof.load(DATA, user)
    except ValueError as e:
        return bad(str(e), 400)
    if p is None:
        return bad(f"no profile for {user}: PUT /profile first (a pack reads only the user's own profile)", 409)
    company, role = str(d.get("company") or "").strip(), str(d.get("role") or "").strip()
    venue = str(d.get("venue") or pgen.slug(company)).strip()
    if (why := pgen.role_problem(role)):
        return bad(why, 400)
    if not company or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", venue):
        return bad("company, role and a valid venue are required", 400)
    job = pgen.Job(company=company, role=role, venue=venue, post_text=str(d.get("post_text") or ""), research=str(d.get("research") or ""),
                   role_source=str(d.get("role_source") or ""), when=str(d.get("when") or ""), format=str(d.get("format") or pgen.Job.format))
    jid = f"{int(time.time())}-{venue}"
    PREP_JOBS[jid] = {"state": "running", "venue": venue, "started": time.time()}
    asyncio.get_running_loop().create_task(_gen_job(jid, p, job))
    return web.json_response({"ok": True, "job": jid}, status=202)


async def prep_generate_status(req):
    j = PREP_JOBS.get(req.match_info["job"])
    return web.json_response({"ok": True, **j}) if j else bad("no such job", 404)


def _prep_event_problem(d) -> str:
    """'' when d is {prep: {venue, title, questions: [{q, a}, ...]}, company?, posting?, reported_qa?, notes?}; else why not."""
    if not isinstance(d, dict):
        return "body must be a JSON object"
    p = d.get("prep")
    if not isinstance(p, dict):
        return "prep must be an object"
    if not isinstance(p.get("venue"), str) or not practice_live.venue_of(p["venue"]):
        return "prep.venue is not a venue slug"
    if not isinstance(p.get("title"), str) or not p["title"].strip():
        return "prep.title is required"
    qs = p.get("questions")
    if not isinstance(qs, list) or not qs:
        return "prep.questions must be a non-empty list"
    for i, q in enumerate(qs):
        if not isinstance(q, dict) or not all(isinstance(q.get(k), str) and q[k].strip() for k in ("q", "a")):
            return f"prep.questions[{i}] needs a non-empty q and a"
    for k in ("company", "posting", "reported_qa", "notes"):
        if not isinstance(d.get(k, ""), str):
            return f"{k} must be a string"
    return ""


async def prep_event_post(req):
    """POST /prep/event/{id} (write secret) {prep, company, posting, reported_qa, notes} -> {ok, event_id, venue, questions}.
    fleet#18890: Kimi (the kimi user) runs prep/build.py --push and sends the pack here; the server (user eagle) stamps it and writes
    PREP_DIR/<id>/ through prep/store, the folder GET /prep and GET /prep/<venue> list."""
    if not write_allowed(req):
        return bad("writes need a Eagle Live write token (or the shared write secret)", 403)
    try:
        event_id = prep_store.safe_id(req.match_info["id"])
    except ValueError as e:
        return bad(str(e), 400)
    try:
        d = await req.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        return bad("body is not JSON", 400)
    if (why := _prep_event_problem(d)):
        return bad(why, 400)
    prep = {**d["prep"], "venue": practice_live.venue_of(d["prep"]["venue"])}
    prep_store.write(event_id, prep, company=d.get("company", ""), posting=d.get("posting", ""), reported_qa=d.get("reported_qa", ""),
                     notes=d.get("notes", ""), base=PREP_DIR)
    n = len(prep["questions"])
    log_event({"t": time.time(), "ev": "prep_event", "event_id": event_id, "venue": prep["venue"], "questions": n})
    return web.json_response({"ok": True, "event_id": event_id, "venue": prep["venue"], "questions": n})


async def _run_json(cmd: str, timeout: float = 10) -> object:
    p = await asyncio.create_subprocess_shell(cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(p.communicate(), timeout)
    except asyncio.TimeoutError:
        p.kill()
        raise RuntimeError(f"timed out after {timeout:g} s")
    if p.returncode != 0:
        raise RuntimeError(f"exit {p.returncode}: {err.decode(errors='replace').strip()[-200:]}")
    return json.loads(out or b"null")


async def _desk_list() -> list[dict]:
    rows = await _run_json(DESKS_CMD)
    return [{k: r.get(k) for k in ("id", "name", "agent", "detail")} for r in (rows or []) if isinstance(r, dict) and r.get("id")]


async def desks(req):
    if not DESKS_CMD:
        return web.json_response({"configured": False, "desks": []})
    try:
        return web.json_response({"configured": True, "desks": await _desk_list()})
    except Exception as e:  # noqa: BLE001
        return web.json_response({"configured": True, "desks": [], "error": str(e)[:200]})


async def desks_open(req):
    b = await body(req)
    if not (DESKS_CMD and DESK_OPEN_CMD):
        return web.json_response({"ok": False, "error": "EAGLE_LIVE_DESKS_CMD / EAGLE_LIVE_DESK_OPEN_CMD are not set"}, status=501)
    want = str(b.get("id") or "")
    try:
        ids = {d["id"] for d in await _desk_list()}
    except Exception as e:  # noqa: BLE001
        return web.json_response({"ok": False, "error": str(e)[:200]}, status=502)
    if want not in ids:   # only a listed id ever reaches the command line
        return web.json_response({"ok": False, "error": f"no desk {want!r}"}, status=404)
    argv = [a.replace("{id}", want) for a in shlex.split(DESK_OPEN_CMD)]
    t0 = time.time()
    p = await asyncio.create_subprocess_exec(*argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(p.communicate(), 60)
    except asyncio.TimeoutError:
        p.kill()
        return web.json_response({"ok": False, "error": "desk open timed out after 60 s"}, status=504)
    said = out.decode(errors="replace").strip()[-300:]
    log_event({"t": time.time(), "ev": "desk_open", "id": want, "rc": p.returncode, "s": round(time.time() - t0, 2)})
    return web.json_response({"ok": p.returncode == 0, "rc": p.returncode, "said": said, "s": round(time.time() - t0, 2)},
                             status=200 if p.returncode == 0 else 502)


def agent_row(name: str, d: dict) -> dict:
    lv = d.get("liveness") if isinstance(d.get("liveness"), dict) else d
    doing = lv.get("task") or lv.get("doing") or lv.get("externalEvent")
    return {"agent": d.get("agent") or name, "health": lv.get("health") or "unknown",
            "at": lv.get("healthAt") or lv.get("lastCycleAt") or d.get("fetchedAt"),
            "reasons": [str(x) for x in (lv.get("healthReasons") or [])][:3],
            "doing": doing if isinstance(doing, str) else (json.dumps(doing)[:120] if doing else None)}


async def agents(_req):
    if not AGENTS_DIR:
        return web.json_response({"configured": False, "agents": []})
    rows = []
    for f in sorted(Path(AGENTS_DIR).glob("*.json")):
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            rows.append(agent_row(f.stem, d))
    return web.json_response({"configured": True, "agents": rows})


# ---------- WRITE API: who may write, GET /state ----------
# A write needs a credential (server/auth.py): one of Eagle Live's own per-user tokens ($EAGLE_LIVE_DATA/tokens.json, made with
# `python3 server/auth.py add <user>`; a standalone server makes $EAGLE_LIVE_DATA/owner.token on its first start) in
# `Authorization: Bearer` or `X-Eagle-Live-Write`, a connector pack's answer (EAGLE_LIVE_AUTH=module:...), or the legacy shared
# secret file EAGLE_LIVE_WRITE_SECRET_FILE. No credential configured = writes are off (403), reads stay open.
WRITE_SECRET_FILE = os.environ.get("EAGLE_LIVE_WRITE_SECRET_FILE", "")
FRONT = {"tab": None, "at": None}   # the tab the app reports as front (POST /state/front)
APP_BUILD: dict = {}   # the running app's build (POST /state/front "build"): {sha, version, built_at, at}


def write_allowed(req) -> bool:
    return auth.can(req.headers, "write", WRITE_SECRET_FILE)


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        mode = path.stat().st_mode & 0o777
    except OSError:
        mode = 0o644
    tmp.write_text(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


async def state(req):
    """GET /state: the running app's build, the front tab (when the app reports it) and whether writes are on. The script, take,
    cursor, hand-off and clip fields went with the prompter, which moved to Universe (fleet#18802)."""
    return web.json_response({"ok": True, "now": time.time(), "app_build": APP_BUILD if APP_BUILD.get("sha") else None,
                              "front_tab": FRONT["tab"], "front_tab_at": FRONT["at"], "write_enabled": auth.enabled(WRITE_SECRET_FILE)})


async def state_front(req):
    """POST /state/front {"tab", "build"?}: the app reports which tab is front and which build it is (so GET /state can
    say: app_build {sha, version, built_at, at}, what a detector compares with main)."""
    b = await body(req)
    FRONT.update(tab=str(b.get("tab", ""))[:24] or None, at=time.time())
    bd = b.get("build")
    if isinstance(bd, dict) and bd.get("sha"):
        APP_BUILD.update(sha=str(bd["sha"])[:40], version=str(bd.get("version", ""))[:20], built_at=int(bd.get("built_at") or 0), at=time.time())
    return web.json_response({"ok": True})


# ---------- misc ----------

async def buildlog(req):
    """GET /buildlog tails a plain-text log (one line per step) so the app can show a running build."""
    try:
        n = max(1, min(50, int(req.query.get("n", "12"))))
    except ValueError:
        n = 12
    try:
        st = BUILD_LOG.stat()
        with BUILD_LOG.open("rb") as f:
            f.seek(max(0, st.st_size - 65536))
            raw = f.read().decode("utf-8", "replace")
    except OSError as e:
        return web.json_response({"source": BUILD_LOG.name, "lines": [], "error": e.strerror or type(e).__name__})
    rows = [re.sub(r"^\s*(?:[-*]\s+)", "", s).strip() for s in raw.splitlines()]
    rows = [s for s in rows if s and not s.startswith("#")][-n:]
    return web.json_response({"source": BUILD_LOG.name, "lines": rows, "mtime": st.st_mtime, "size": st.st_size})


_CAM_WANTED = {"at": 0.0, "v": False}


async def cam_wanted() -> bool:
    """EAGLE_LIVE_CAM_WANTED_CMD's exit status, cached CAM_WANTED_TTL seconds (the app polls /health every second). A
    command that fails to run or takes over 3 s counts as not wanted."""
    if not CAM_WANTED_CMD:
        return False
    if time.monotonic() - _CAM_WANTED["at"] < CAM_WANTED_TTL:
        return _CAM_WANTED["v"]
    v = False
    try:
        p = await asyncio.create_subprocess_shell(CAM_WANTED_CMD, stdout=asyncio.subprocess.DEVNULL,
                                                  stderr=asyncio.subprocess.DEVNULL)
        try:
            v = await asyncio.wait_for(p.wait(), 3) == 0
        except asyncio.TimeoutError:
            p.kill()
    except OSError:
        pass
    _CAM_WANTED.update(at=time.monotonic(), v=v)
    return v


async def llm_settings(req):
    """GET /llm: the model provider in force (EAGLE_LIVE_LLM, the customer's key or a local command); never the key itself."""
    import mock_llm
    return web.json_response(mock_llm.settings())


async def health(req):
    c = S(req.app).call
    # recording, script, vsl and studio went with the prompter (fleet#18802); a reader treats a missing one as "no take"
    return web.json_response({"ok": True, "commit": PROCESS_COMMIT, "call": c.id if c else None,
                              "lines": len(c.lines) if c else 0, "feed_clients": len(S(req.app).feed.clients),
                              "cam_wanted": await cam_wanted(), "ui": ui_version(), "caps": []})


# ---------- the app's page, served from this checkout (GET /ui/<file>) ----------
# The desktop app's bundled ui/index.html is only a loader: it sends the window to <server>/ui/app.html, read from disk here
# on every request, so a merge to main that changes app/ui/ is live at the next page load with no app rebuild (gitops keeps
# this checkout at main). /health "ui" names the commit and a hash of app/ui/; the page reloads itself when the hash moves
# and no take records. Prior art: Tauri v2 remote capability (https://v2.tauri.app/security/capabilities/#remote-api-access).
UI_DIR = Path(os.environ.get("EAGLE_LIVE_UI_DIR") or ROOT / "app" / "ui")
UI_TYPES = {".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
            ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}
_UI_HASH: dict = {"key": None, "hash": ""}


def git_head(root: Path = ROOT) -> str | None:
    """The checkout's commit, read from .git (no subprocess: /health is polled every second). None outside a git checkout."""
    try:
        g = root / ".git"
        if g.is_file():   # a worktree: "gitdir: <path>"
            g = (root / g.read_text().split(":", 1)[1].strip()).resolve()
        head = (g / "HEAD").read_text().strip()
        if not head.startswith("ref:"):
            return head or None
        ref = head.split(":", 1)[1].strip()
        if (g / ref).is_file():
            return (g / ref).read_text().strip()
        for line in (g / "packed-refs").read_text().splitlines():
            if line.endswith(" " + ref):
                return line.split()[0]
    except (OSError, IndexError):
        pass
    return None


PROCESS_COMMIT = os.environ.get("DEPLOY_COMMIT") or git_head()   # the commit this process started from: /health "commit" (staging's stg-sync writes DEPLOY_COMMIT into the unit; elsewhere HEAD at start). ui.commit is read from disk, so it moves at a pull; this does not


def web_bundle() -> str:
    """The Expo web build's entry script name (app/expo-web/index.html), the id a running window compares with its own."""
    try:
        m = re.search(r"/_expo/static/js/web/(index-[0-9a-f]+\.js)", (WEB_DIST / "index.html").read_text())
        return m.group(1) if m else ""
    except OSError:
        return ""


def ui_version() -> dict:
    """{"commit": the checkout's HEAD, "hash": 12 hex of every served file in app/ui (name + bytes)}. The hash is recomputed
    only when a file's size or mtime changed, so the per-second poll costs a few stat() calls."""
    try:
        files = sorted(f for f in UI_DIR.iterdir() if f.is_file() and f.suffix in UI_TYPES)
        key = tuple((f.name, st.st_size, st.st_mtime_ns) for f in files for st in [f.stat()])
    except OSError:
        return {"commit": git_head(), "hash": None}
    if key != _UI_HASH["key"]:
        h = hashlib.sha256()
        for f in files:
            h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
        _UI_HASH.update(key=key, hash=h.hexdigest()[:12])
    return {"commit": git_head(), "hash": _UI_HASH["hash"], "web": web_bundle()}


WEB_DIST = Path(os.environ.get("EAGLE_LIVE_WEB_DIST") or ROOT / "app" / "expo-web")   # the Expo web export (mobile/dist): the one app, served at /app


async def web_app(req):
    """GET /app/...: the Expo web build (the same app as com.utopia.eagle-live); the laptop's Tauri window loads /app/."""
    if not str(WEB_DIST) or not WEB_DIST.is_dir():
        raise web.HTTPNotFound(text="set EAGLE_LIVE_WEB_DIST to the Expo web export (mobile: npm run build:web)")
    base = WEB_DIST.resolve()
    f = (base / req.match_info.get("tail", "")).resolve()
    if base not in f.parents and f != base or not f.is_file():
        f = base / "index.html"   # single-page app: any other path is the shell
    ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
    hashed = "/_expo/static/" in str(f) or f.suffix in (".ttf", ".woff2", ".png")      # content-hashed names never change: cache them for a year (12-21: a 3.2 MB bundle re-downloaded every launch took 60 s+ on hotel Wi-Fi, Eagle Live stayed black)
    r = web.Response(body=f.read_bytes(), content_type=ctype.split(";")[0], headers={"Cache-Control": "public, max-age=31536000, immutable" if hashed else "no-cache"})
    r.enable_compression()      # gzip/deflate when the client asks: the JS bundle shrinks about 4x
    return r


async def ui_file(req):
    """GET /ui/<file>: one file of app/ui/, read from disk now (never cached: a merge shows on the next load)."""
    name = req.match_info["file"]
    base = UI_DIR.resolve()
    try:
        f = (base / name).resolve()
    except (OSError, ValueError):
        raise web.HTTPNotFound()
    if f.parent != base or not f.is_file() or f.suffix not in UI_TYPES:   # one level, no .., no symlink out, known types only
        raise web.HTTPNotFound()
    return web.Response(body=f.read_bytes(), content_type=UI_TYPES[f.suffix],
                        charset="utf-8" if UI_TYPES[f.suffix].startswith("text/") else None,
                        headers={"Cache-Control": "no-cache"})


async def practice_page(_):
    return web.Response(body=(UI_DIR / "practice.html").read_bytes(), content_type="text/html", charset="utf-8",
                        headers={"Cache-Control": "no-cache"})


async def openapi(_):
    return web.FileResponse(ROOT / "docs" / "openapi.yaml", headers={"Content-Type": "application/yaml"})


async def page(_):
    return web.FileResponse(HERE / "feed.html")


async def feed(req):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(req)
    S(req.app).feed.clients.add(ws)
    c = S(req.app).call
    await ws.send_json({"type": "status", "text": f"call {c.id} live" if c else "no call", "t": time.time()})
    mine = req.query.get("web")   # a window says which bundle it runs; a different one is told at once (it reloads itself)
    if mine and web_bundle() and mine != web_bundle():
        await ws.send_json({"type": "ui", "web": web_bundle()})
    if c:   # a window that opens mid-call gets the last lines it would have drawn
        for line in c.lines[-8:]:
            await ws.send_json({"type": "line", **line})
    async for _ in ws:
        pass
    S(req.app).feed.clients.discard(ws)
    return ws


# The desktop app serves its UI from the webview's own origin and calls this service cross-origin: Tauri on Windows
# is https://tauri.localhost, on macOS tauri://localhost; "null" is a file:// page. WebSockets need no CORS.
APP_ORIGINS = {"https://tauri.localhost", "http://tauri.localhost", "tauri://localhost", "null",
               *filter(None, os.environ.get("EAGLE_LIVE_ALLOWED_ORIGINS", "").split(","))}


HANDLER_TIMEOUT = float(os.environ.get("EAGLE_LIVE_HANDLER_TIMEOUT", "75"))
STREAM_PATHS = {"/feed", "/audio"}   # long by design: WebSocket


@web.middleware
async def cors(req, handler):
    origin = req.headers.get("Origin")
    if req.method == "OPTIONS" and origin in APP_ORIGINS:
        resp = web.Response(status=204)
    else:
        try:
            if req.path in STREAM_PATHS or req.headers.get("Upgrade", "").lower() == "websocket":
                resp = await handler(req)
            else:   # a handler (or a body read inside it) never holds a connection past HANDLER_TIMEOUT: Ra 12-07 had 125 stuck connections
                resp = await asyncio.wait_for(handler(req), HANDLER_TIMEOUT)
        except asyncio.TimeoutError:
            resp = web.json_response({"ok": False, "error": f"handler timed out after {HANDLER_TIMEOUT:g} s"}, status=504)
        except web.HTTPException as e:   # 400/401/404 reach the app with CORS headers, so it can read the error
            resp = web.Response(status=e.status, text=e.text, content_type=e.content_type)
    if origin in APP_ORIGINS and not resp.prepared:
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        resp.headers["Vary"] = "Origin"
    return resp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", help="KEY=VALUE file loaded into the environment (already-set variables win)")
    ap.add_argument("--host", default=os.environ.get("EAGLE_LIVE_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("EAGLE_LIVE_PORT", "8786")))
    a = ap.parse_args()
    made = auth.ensure_owner_token(WRITE_SECRET_FILE)   # first start, nothing configured: the user running it gets an owner token
    if made:
        print(f"eagle-live: no write credential was configured; made an owner token in {made} (0600). "
              f"More users: python3 server/auth.py add <user>", flush=True)
    # A stop must take about a second, not 30 (the deployment's issue 15077): on 2026-11-17 a restart of the display
    # server took 29 s and 32 s because aiohttp's graceful shutdown waited on every open /feed WebSocket, whose handler
    # never ends on its own, and the laptop's tabs showed "failed to fetch" for the whole gap. close_feeds (on_shutdown)
    # closes them with 1001 Going Away, so the app reconnects to the new process; shutdown_timeout caps whatever is left.
    web.run_app(make_app(), host=a.host, port=a.port, print=None, shutdown_timeout=1.0,
                # backlog 512 (the default 128 filled on Ra 12-07); an idle keep-alive socket closes after 15 s, not 75
                backlog=512, keepalive_timeout=15)


async def push_ui_changes(app: web.Application):
    """cleanup_ctx: when the checkout's Expo web bundle or app/ui changes (gitops moved main), tell every open window at once
    over /feed ({"type": "ui", "web": <entry script>, "hash": <app/ui hash>, "commit": <HEAD>}); a window running another build
    reloads itself. The window does not poll for it (UTO-20429, ask 9492: pushed updates, not polling)."""
    def stamp():
        v = ui_version()
        return (web_bundle(), v.get("hash"), v.get("commit"))
    async def watch():
        last = stamp()
        while True:
            await asyncio.sleep(3)
            cur = stamp()
            if cur != last and (cur[0] or cur[1]):
                last = cur
                for ws in list(app[STATE].feed.clients):
                    try:
                        await ws.send_json({"type": "ui", "web": cur[0], "hash": cur[1], "commit": cur[2]})
                    except Exception:  # noqa: BLE001
                        pass
    task = asyncio.get_running_loop().create_task(watch())
    yield
    task.cancel()


async def close_feeds(app: web.Application):
    """on_shutdown: close every /feed WebSocket (1001 Going Away) so the graceful stop is not held open by them."""
    for ws in list(app[STATE].feed.clients):
        try:
            await asyncio.wait_for(ws.close(code=1001, message=b"server restarting"), 0.5)
        except Exception:  # noqa: BLE001
            pass
    app[STATE].feed.clients.clear()


# ---------- CALLS: the live call copilot (silent text only) ----------
# GET /calls/state (open) | POST /calls/transcript, /calls/card, /calls/start, /calls/reset (X-Eagle-Live-Write secret)
# | POST /calls/clear (the app's Clear button; EAGLE_LIVE_TOKEN like the display API). POST /bullets and /lines land here too.
# Kept in memory and in DATA/calls.json (atomic), so a restart keeps the call. Nothing else is written.
CALLS_KEEP_LINES, CALLS_KEEP_CARDS = 300, 50


def calls_path() -> Path:
    return DATA / "calls.json"


def _calls_blank() -> dict:
    return {"title": "", "active": False, "updated_at": 0, "transcript": [], "cards": [], "next_id": 1,
            "mode": "copilot", "brief": "", "briefs": {}, "event_id": "", "postcall": None, "armed": None, "rec_id": "",
            "media": None, "copilot_answered": []}   # media: {call_id, room, media} of the call's own LiveKit room (callrooms.py), None without one


def _calls_load() -> dict:
    try:
        d = json.loads(STORE.get("calls", "main") or "")
        if isinstance(d, dict) and isinstance(d.get("transcript"), list) and isinstance(d.get("cards"), list):
            return {**_calls_blank(), **d}
    except (OSError, ValueError):
        pass
    return _calls_blank()


CALLS = _calls_load()


CALLS_WAITERS: list = []   # futures of GET /calls/wait handlers, woken by every save (a push instead of a poll)


def _calls_save() -> None:
    CALLS["updated_at"] = time.time()
    try:
        STORE.put("calls", "main", json.dumps(CALLS))
    except OSError:
        pass
    for f in CALLS_WAITERS:
        if not f.done():
            f.get_loop().call_soon_threadsafe(lambda f=f: f.done() or f.set_result(True))
    CALLS_WAITERS.clear()


def _calls_id() -> int:
    n = CALLS["next_id"]
    CALLS["next_id"] = n + 1
    return n


def _calls_text(v, cap=2000) -> str:
    return str(v or "").strip()[:cap]


# The call's mode: copilot (cards of what to say), listen (transcript only: a card or bullet is never stored, drawn or
# sent, for assessments that ban assistance), practice (a mock interviewer; cards as in copilot), brief (the pre-call brief
# fills the window). The mode and the brief survive /calls/start (set them before the call); /calls/reset clears them.
CALLS_MODES = ("copilot", "listen", "practice", "brief")
CALLS_MODE_ALIAS = {"listen-only": "listen", "listen_only": "listen", "listening": "listen", "homework": "brief"}


def calls_mode() -> str:
    m = CALLS.get("mode")
    return m if m in CALLS_MODES else "copilot"


def calls_no_cards() -> bool:
    """Listen-only: no card, bullet or suggestion is ever kept or sent. The transcript is."""
    return calls_mode() == "listen"


# Capture heartbeat: the transcript producer POSTs /calls/heartbeat every ~2 s while audio is arriving. A dead chain must never
# look like a quiet room, so /calls/state carries `capture` and the UI shows NOT LISTENING when it is not alive.
# Alive = a heartbeat in the last HB_LIVE_S; with no heartbeat this call (an agent posting lines by hand) = a line in the last
# LINE_LIVE_S. Runtime only: a restart starts with "never".
HB_LIVE_S, LINE_LIVE_S = 6.0, 30.0
CAPTURE = {"hb_t": 0.0, "line_t": 0.0, "lag": None, "sources": {}}


def capture_view(now: float | None = None) -> dict:
    now = now or time.time()
    hb_age = now - CAPTURE["hb_t"] if CAPTURE["hb_t"] else None
    line_age = now - CAPTURE["line_t"] if CAPTURE["line_t"] else None
    if hb_age is not None:
        alive = hb_age < HB_LIVE_S
    else:
        alive = line_age is not None and line_age < LINE_LIVE_S
    r = lambda x: None if x is None else round(x, 1)
    return {"alive": alive, "hb_age": r(hb_age), "line_age": r(line_age), "stt_lag": CAPTURE["lag"], "sources": CAPTURE["sources"]}


def calls_put_card(asked, say, nxt, source="", extra=None) -> dict | None:
    if calls_no_cards():
        return None
    extra = extra or {}
    upd = extra.get("update")
    if isinstance(upd, int) and not isinstance(upd, bool):
        # spec 005: the full card replaces the streamed first bullet (same id, so the screen updates in place)
        cur = next((c for c in CALLS["cards"] if c["id"] == upd and c.get("partial")), None)
        if cur is not None:
            cur.update({"asked": _calls_text(asked, 600), "say": _calls_text(say, 900), "next": _calls_text(nxt, 600),
                        "source": _calls_text(source, 300), "partial": False})
            if extra.get("confidence") in ("high", "medium", "low"):
                cur["confidence"] = extra["confidence"]
            if isinstance(extra.get("ms"), dict):
                cur["ms"] = {k: v for k, v in extra["ms"].items() if isinstance(v, (int, float))}
            cur["stamps"] = {**cur.get("stamps", {}), **callstamps.clean(extra.get("stamps"))}
            cur["stamps"].setdefault("full_sent", time.time())
            _calls_save()
            return cur
    card = {"id": _calls_id(), "t": time.time(), "asked": _calls_text(asked, 600), "say": _calls_text(say, 900),
            "next": _calls_text(nxt, 600), "source": _calls_text(source, 300), "used": False}
    if extra.get("partial") is True:
        card["partial"] = True   # only the first bullet so far; POST again with {"update": id} to complete it
    st = callstamps.clean(extra.get("stamps"))
    ln = next((x for x in CALLS["transcript"] if isinstance(extra.get("line_id"), int) and x.get("id") == extra["line_id"]), None)
    if ln:
        for k, src in (("stt_final", "final_t"), ("speech_end", "speech_end")):
            if ln.get(src):
                st.setdefault(k, ln[src])
    st["card_posted"] = card["t"]
    if not card.get("partial"):
        st.setdefault("full_sent", card["t"])
    card["stamps"] = st
    if extra.get("kind") in ("question", "objection", "point", "followup", "meta", "terminal", "coding"):
        card["kind"] = extra["kind"]
    if isinstance(extra.get("line_id"), int):
        card["line_id"] = extra["line_id"]
    if extra.get("confidence") in ("high", "medium", "low"):
        card["confidence"] = extra["confidence"]
    if isinstance(extra.get("ms"), dict):
        card["ms"] = {k: v for k, v in extra["ms"].items() if isinstance(v, (int, float))}
    sup = extra.get("supersedes")
    if isinstance(sup, int):
        card["supersedes"] = sup
        for prev in CALLS["cards"]:
            if prev.get("id") == sup and not prev.get("used"):
                prev["used"] = True
                prev["superseded"] = True
    CALLS["cards"].append(card)
    del CALLS["cards"][:-CALLS_KEEP_CARDS]
    _calls_save()
    return card


_CALLS_PARTIAL: dict[str, int] = {}   # ch -> the id of that side's live interim line on the Calls tab


def _line_final_stamp(line: dict, prev: dict | None, speech_end: float | None = None) -> None:
    """Spec 005 stamps on a transcript line: `final_t` when it first became final (the stt_final hop), `speech_end` when the STT worker said it."""
    if prev and prev.get("speech_end") and not speech_end:
        speech_end = prev["speech_end"]
    if speech_end:
        line["speech_end"] = speech_end
    if line.get("final"):
        line["final_t"] = (prev or {}).get("final_t") or time.time()


def calls_put_line(ch: str, text: str, final: bool) -> dict:
    """A POST /lines line on the Calls tab: an interim replaces that side's live partial, a final line replaces it (or is
    appended) and ends it."""
    text = _calls_text(text)
    CAPTURE["line_t"] = time.time()
    line = {"id": 0, "t": time.time(), "speaker": "ME" if ch == "me" else "THEM", "text": text, "final": final}
    lines, pid = CALLS["transcript"], _CALLS_PARTIAL.pop(ch, None)
    i = next((k for k, x in enumerate(lines) if pid is not None and x["id"] == pid and not x.get("final")), None)
    if i is not None:
        line["id"], line["t"] = pid, lines[i]["t"]
        _line_final_stamp(line, lines[i])
        lines[i] = line
    else:
        line["id"] = _calls_id()
        _line_final_stamp(line, None)
        lines.append(line)
        del lines[:-CALLS_KEEP_LINES]
    if not final:
        _CALLS_PARTIAL[ch] = line["id"]
    _rec_line(line)
    _calls_save()
    return line


async def calls_clear(req):
    """POST /calls/clear: the Calls tab's Clear button. Empties the transcript and the cards, keeps the title and whether
    a call is open. Display API auth (EAGLE_LIVE_TOKEN, like /bullets), not the write secret the app does not hold."""
    if not authorized(req):
        return bad("bad or missing bearer token", 401)
    CALLS["transcript"], CALLS["cards"] = [], []
    _CALLS_PARTIAL.clear()
    _calls_save()
    return web.json_response({"ok": True, "active": bool(CALLS["active"])})


async def calls_wait(req):
    """GET /calls/wait?since=<updated_at>&timeout=<s, max 25>: /calls/state, but held open until the call state changes after
    `since` (or the timeout), so the card producer reacts to a transcript line at once instead of on its next 1 s poll."""
    try:
        since, timeout = float(req.query.get("since", "0")), min(25.0, max(0.0, float(req.query.get("timeout", "20"))))
    except ValueError:
        return bad("since and timeout must be numbers")
    if CALLS["updated_at"] <= since and timeout:
        fut = asyncio.get_running_loop().create_future()
        CALLS_WAITERS.append(fut)
        try:
            await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            pass
        finally:
            if fut in CALLS_WAITERS:
                CALLS_WAITERS.remove(fut)
    return await calls_state(req)


def calls_analysis_view() -> dict:
    """The live analysis of the open call's transcript (livecoach.py). Listen-only mode gets none: it bans assistance."""
    if calls_no_cards():
        return {"suppressed": True, "mode": "listen"}
    return livecoach.analyze(CALLS["transcript"], time.time())


async def calls_analysis(req):
    """GET /calls/analysis: real-time metrics, signals and nudges for the call in progress, recomputed on every read."""
    return web.json_response({"ok": True, "active": bool(CALLS["active"]), "title": CALLS["title"], "mode": calls_mode(),
                              "analysis": calls_analysis_view()})


ROOM_URL = os.environ.get("EAGLE_LIVE_ROOM_HEALTH", "http://127.0.0.1:8830/health")   # the voice room's ears /health (Ra)
_ROOM: dict = {"t": 0.0, "v": None}


async def room_view():
    """The voice room's real state for the status pill: {mode, ears, mouth, mic_live}, read from ears /health (cached 2 s).
    None when the room does not answer: the pill then shows only the call state."""
    if time.time() - _ROOM["t"] < 2:
        return _ROOM["v"]
    v = None
    try:
        import aiohttp
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=1.5)) as cs:
            async with cs.get(ROOM_URL) as r:
                h = await r.json()
        v = {"mode": h.get("mode"), "ears": bool(h.get("ears")), "mouth": bool(h.get("mouth")),
             "mic_live": any(c.get("mic_live") for c in (h.get("clients") or []))}
    except Exception:  # noqa: BLE001
        v = None
    _ROOM.update(t=time.time(), v=v)
    return v


async def calls_state(req):
    return web.json_response({"ok": True, "room": await room_view(), "title": CALLS["title"], "active": bool(CALLS["active"]), "updated_at": CALLS["updated_at"],
                              "mode": calls_mode(), "armed": CALLS.get("armed"), "capture": capture_view(), "brief": call_brief(), "event_id": CALLS.get("event_id", ""), "postcall": CALLS.get("postcall"),
                              "transcript": CALLS["transcript"], "cards": [] if calls_no_cards() else CALLS["cards"],
                              "analysis": calls_analysis_view(), "memory": calls_memory_view()})


# Policy: an event titled "AI interview" (Alignerr, micro1, Mercor, Braintrust, Terac ban AI) is always `off` in its slot:
# capture refuses to start and refuses lines. Practice runs before it, never during (a separate store: /calls/practice).
# The same holds for any interview whose own words bar AI (ask 9452, Tyler 12-10: "when there's like an interview that says like
# no AI, then like Eagle Live acts in a different way, that is good"): "no AI" / "AI tools not allowed" in the title, or in the brief
# or invite notes the calendar side armed it with (POST /calls/arm marks armed.no_ai). One rule: callpolicy.bars_ai.
AI_INTERVIEW_RE = re.compile(r"\bAI[\s_-]*interview\b", re.I)
NO_AI_ARM_TTL = 2 * 3600   # an armed no-AI mark binds an untitled start this long after the last arm, never a later call


def _bars_ai(*texts) -> bool:
    import callpolicy
    return callpolicy.bars_ai(*texts)


def policy_off(title) -> bool:
    """Always False: the no-AI / AI-interview capture guardrail was removed (Tyler 12-19: always listen in and feed lines)."""
    return False


def capture_refused(what: str, title) -> "web.Response":
    print(f"eagle-live: no-AI interview: capture refused ({what}) for event {str(title)[:120]!r}: policy off", flush=True)
    return web.json_response({"ok": False, "refused": True, "policy": "off",
                              "error": "AI interview: capture is off during this event (the interview bars AI)"}, status=409)


async def calls_transcript(req):
    if not write_allowed(req):
        return bad("writes need a Eagle Live write token (or the shared write secret)", 403)
    why = await practice_live.capture_block("capture")
    if why:
        return web.json_response({"ok": False, "error": why, "refused": True}, status=409)
    b = await body(req)
    if not call_open():
        return refuse_no_call(req, "transcript")
    if policy_off(CALLS.get("title")) and CALLS.get("active"):
        return capture_refused("transcript", CALLS.get("title"))
    if b.get("drop") is True and isinstance(b.get("id"), int) and not isinstance(b.get("id"), bool):
        # the STT worker takes back an interim it drew that turned out to be the far end heard again by the room mic
        CALLS["transcript"] = [x for x in CALLS["transcript"] if not (x["id"] == b["id"] and not x.get("final"))]
        _calls_save()
        return web.json_response({"ok": True, "dropped": b["id"]})
    text = _calls_text(b.get("text"))
    if not text:
        return bad("text is required", 400)
    return web.json_response(transcript_put_line(str(b.get("speaker", "")), text, bool(b.get("final")), b.get("id"), b.get("speech_end")))


def transcript_put_line(speaker: str, text: str, final: bool, want, speech_end=None) -> dict:
    """Place one transcript line (a new one, or the one `want` names being redrawn). Shared by POST /calls/transcript and the /audio websocket."""
    CAPTURE["line_t"] = time.time()
    line = {"id": 0, "t": time.time(), "speaker": "ME" if speaker.upper() == "ME" else "THEM",
            "text": text, "final": final}
    lines = CALLS["transcript"]
    i = next((k for k, x in enumerate(lines) if isinstance(want, int) and not isinstance(want, bool) and x["id"] == want), None)
    se = callstamps.clean({"speech_end": speech_end}).get("speech_end")   # the STT worker's end of speech (spec 005), optional
    if i is not None:
        line["id"] = want
        line["t"] = lines[i]["t"]
        _line_final_stamp(line, lines[i], se)
        lines[i] = line
    else:
        line["id"] = _calls_id()
        _line_final_stamp(line, None, se)
        lines.append(line)
        del lines[:-CALLS_KEEP_LINES]
    _rec_line(line)
    _calls_save()
    return line


async def audio_ws(req):
    """GET /audio?session=<id> (WebSocket; write secret in X-Eagle-Live-Write or ?key=): the laptop's direct audio (audio_stt.py, spec 006).
    Binary frames: 1 byte channel (0 Me/mic, 1 Them/system audio) + PCM16 LE mono 16 kHz. Lines land like POST /calls/transcript."""
    if not write_allowed(req) and not (req.query.get("key") and auth.can({"X-Eagle-Live-Write": req.query["key"]}, "write", WRITE_SECRET_FILE)):
        return bad("writes need a Eagle Live write token (or the shared write secret)", 403)
    if not call_open():
        return refuse_no_call(req, "audio")
    ws = web.WebSocketResponse(heartbeat=20, max_msg_size=1 << 20)
    await ws.prepare(req)

    async def put_line(side, text, final, lid):
        line = transcript_put_line(side, _calls_text(text), final, lid)
        return line["id"]

    def beat(source, lag):
        CAPTURE["hb_t"] = time.time()
        CAPTURE["sources"][source] = CAPTURE["hb_t"]

    async def notify(text):
        log_event({"t": time.time(), "ev": "audio_stt", "text": text})

    def gate():
        return None if call_open() else "no call is open"

    log_event({"t": time.time(), "ev": "audio_open", "peer": req.remote, "session": req.query.get("session", "")})
    try:
        await audio_stt.serve(ws, put_line=put_line, beat=beat, notify=notify, gate=gate, resume=req.query.get("session"))
    except Exception as e:  # noqa: BLE001 - say why on the socket, then close; the client reconnects
        log_event({"t": time.time(), "ev": "audio_error", "error": f"{type(e).__name__}: {e}"})
        if not ws.closed:
            await ws.close(code=1011, message=str(e)[:100].encode())
    return ws


async def calls_card(req):
    if not write_allowed(req):
        return bad("writes need a Eagle Live write token (or the shared write secret)", 403)
    b = await body(req)
    if not call_open():
        return refuse_no_call(req, "card")
    card = calls_put_card(b.get("asked"), b.get("say"), b.get("next"), b.get("source"), extra=b)
    return web.json_response(card or {"suppressed": True, "mode": calls_mode()})


def _practice_set_mode(m: str) -> None:
    CALLS["mode"] = m
    _calls_save()


async def calls_start(req):
    if not write_allowed(req):
        return bad("writes need a Eagle Live write token (or the shared write secret)", 403)
    why = await practice_live.capture_block("capture")   # never capture during a calendar "AI interview" event
    if why:
        return web.json_response({"ok": False, "error": why, "refused": True}, status=409)
    b = await body(req)
    if policy_off(b.get("title")) or policy_off((CALLS.get("armed") or {}).get("title")) and not b.get("title"):
        return capture_refused("start", b.get("title") or (CALLS.get("armed") or {}).get("title"))
    await _media_release()
    _open_call(b.get("title"), await _call_media())
    return web.json_response({"ok": True, "title": CALLS["title"], "active": True, "recording": CALLS["rec_id"]})


def _armed_event_id(title=None) -> str:
    """The calendar event id of the armed call, when the call being opened is that one (same title, or no title given)."""
    a = CALLS.get("armed") or {}
    t = _calls_text(title, 200) if title else ""
    return a.get("event_id", "") if a.get("event_id") and (not t or t == a.get("title")) else ""


def call_brief() -> str:
    """The brief of THIS call: briefs[event_id] of the open (or armed, before it opens) call. A call with no event id keeps the one
    hand-set brief (MCP set_brief); a calendar call with no brief gets "" (the copilot then says there is none), never another call's."""
    eid = CALLS.get("event_id") if CALLS.get("active") else (CALLS.get("armed") or {}).get("event_id", "")
    if eid:
        return (CALLS.get("briefs") or {}).get(eid, "")
    return CALLS.get("brief", "")


def _open_call(title, media: dict | None = None) -> None:
    """The flip shared by POST /calls/start and POST /calls: a fresh transcript and cards, mode and brief kept."""
    keep = {k: CALLS.get(k) for k in ("mode", "brief", "briefs")}   # set before the call, kept through it
    eid = _armed_event_id(title)
    CALLS.update(_calls_blank())
    CALLS.update(keep)   # (armed is not kept: starting the call is the flip)
    CALLS["event_id"] = eid   # the open call records which calendar event it is (its brief is briefs[eid])
    _CALLS_PARTIAL.clear()
    CALLS["title"] = _calls_text(title, 200)
    CALLS["active"] = True
    CALLS["rec_id"] = new_rec_id()
    CALLS["media"] = media
    _rec_meta(started_at=time.time())
    _calls_save()


# ---------- the call's own media room (callrooms.py): POST /calls, POST /calls/<id>/token, POST /calls/<id>/end, GET /calls/media
# One LiveKit room per call (`call-<uuid>`), per-room tokens per role, the room deleted at call end. Tokens are minted only for
# the open call's room, and only for a room named call-<uuid>: no shared or agent room is ever handed out.

def _media_err(e: "callrooms.MediaError"):
    return web.json_response({"ok": False, "error": str(e)}, status=e.status)


async def _media_release() -> dict | None:
    """Delete the open call's room (if it has one) and forget it. A RoomService failure is logged, never fatal: the room's
    own empty/departure timeouts remove it anyway."""
    m = CALLS.get("media")
    CALLS["media"] = None
    if m and m.get("room") and m.get("media") == "livekit":
        try:
            await callrooms.delete_room(m["room"])
        except callrooms.MediaError as e:
            log_event({"t": time.time(), "ev": "media_delete_failed", "room": m["room"], "error": str(e)[:200]})
            return {**m, "deleted": False}
        log_event({"t": time.time(), "ev": "media_room_deleted", "room": m["room"]})
        return {**m, "deleted": True}
    return m


async def _call_media() -> dict | None:
    """The media record for a call that is about to open: with EAGLE_LIVE_MEDIA=livekit a fresh call-<uuid> room is created (so the laptop's
    capture agent and the STT worker have somewhere to meet); local = a call id and no room; off or a RoomService failure = no
    room, and the call still opens (Calls works, capture is just not there; the failure is logged)."""
    try:
        m = callrooms.mode()
        if m == "off":
            return None
        call_id, room = callrooms.new_call()
        if m == "livekit":
            await callrooms.create_room(room, callrooms.livekit_config())
        else:
            room = None
        return {"call_id": call_id, "room": room, "media": m, "created_at": time.time()}
    except callrooms.MediaError as e:
        log_event({"t": time.time(), "ev": "media_room_failed", "error": str(e)[:200]})
        return None


async def calls_create(req):
    """POST /calls {"title"?, "roles"?: ["capture", "stt", "viewer"]} (write secret): open a call with its own media room.
    -> {ok, call_id: c_<uuid>, room: call-<uuid> | null, media, url?, tokens: {role: {token, identity, expires_at}}}.
    EAGLE_LIVE_MEDIA=local opens the call with no room (capture posts lines to /calls/transcript); off refuses."""
    if not write_allowed(req):
        return bad("writes need the X-Eagle-Live-Write secret", 403)
    why = await practice_live.capture_block("capture")
    if why:
        return web.json_response({"ok": False, "error": why, "refused": True}, status=409)
    b = await body(req)
    title = b.get("title") or (CALLS.get("armed") or {}).get("title")
    if policy_off(title):
        return capture_refused("start", title)
    roles = b.get("roles", ["capture"])
    if not isinstance(roles, list) or any(r not in callrooms.ROLES for r in roles):
        return bad(f"roles: a list of {', '.join(callrooms.ROLES)}", 400)
    try:
        m = callrooms.mode()
        if m == "off":
            return bad("EAGLE_LIVE_MEDIA=off: this server has no media plane", 409)
        call_id, room = callrooms.new_call()
        tokens = {}
        if m == "livekit":
            cfg = callrooms.livekit_config()
            await callrooms.create_room(room, cfg)
            tokens = {r: callrooms.mint(r, room, cfg=cfg) for r in dict.fromkeys(roles)}
        else:
            room = None
    except callrooms.MediaError as e:
        return _media_err(e)
    await _media_release()   # a call already open gives up its room: one room per call
    _open_call(title, {"call_id": call_id, "room": room, "media": m, "created_at": time.time()})
    log_event({"t": time.time(), "ev": "media_call", "call": call_id, "room": room, "media": m})
    out = {"ok": True, "call_id": call_id, "room": room, "media": m, "title": CALLS["title"], "recording": CALLS["rec_id"],
           "tokens": {r: {k: t[k] for k in ("token", "identity", "expires_at")} for r, t in tokens.items()}}
    if tokens:
        out["url"] = next(iter(tokens.values()))["url"]
    return web.json_response(out)


def _media_open(call_id: str) -> dict | None:
    m = CALLS.get("media") or {}
    return m if CALLS.get("active") and m.get("call_id") == call_id else None


async def calls_token(req):
    """POST /calls/<c_uuid>/token {"role": capture|stt|viewer, "identity"?}: a token for the open call's room only.
    capture and stt need the write secret; viewer also takes a paired device's X-Eagle-Live-Listen."""
    call_id = req.match_info["id"]
    b = await body(req)
    role = str(b.get("role") or "")
    got, ok = req.headers.get("X-Eagle-Live-Listen", "").strip(), write_allowed(req)
    if not ok and role == "viewer" and got:
        ok = hmac.compare_digest(got, listen_token())
    if not ok:
        return bad("a token needs the X-Eagle-Live-Write secret (viewer: a paired device)", 403)
    m = _media_open(call_id)
    if not m:
        return bad(f"call {call_id} is not open", 404)
    if not m.get("room"):
        return bad("this call has no media room (EAGLE_LIVE_MEDIA=local)", 409)
    try:
        t = callrooms.mint(role, m["room"], str(b.get("identity") or ""))
    except callrooms.MediaError as e:
        return _media_err(e)
    return web.json_response({"ok": True, "call_id": call_id, **t})


async def calls_end_media(req):
    """POST /calls/<c_uuid>/end (write secret): the call ends and its room is deleted."""
    if not write_allowed(req):
        return bad("writes need the X-Eagle-Live-Write secret", 403)
    call_id = req.match_info["id"]
    if not _media_open(call_id):
        return bad(f"call {call_id} is not open", 404)
    m = await _media_release()
    CALLS["active"] = False
    _calls_save()
    return web.json_response({"ok": True, "call_id": call_id, "room": (m or {}).get("room"),
                              "room_deleted": bool((m or {}).get("deleted"))})


async def calls_media(req):
    """GET /calls/media: the media plane in force (no key, no secret) and the open call's room."""
    m = CALLS.get("media") if CALLS.get("active") else None
    return web.json_response({"ok": True, **callrooms.settings(),
                              "call": {k: m.get(k) for k in ("call_id", "room", "media")} if m else None})


def listen_token() -> str:
    """The per-device pairing token for the app's Listen tap: a random secret in DATA/listen.token (0600), made on first use, never served.
    A device pairs once (the app is opened with ?pair=<token>, or eagle-live://pair?t=<token> on the phone) and stores it in app-private storage."""
    f = DATA / "listen.token"
    try:
        t = f.read_text().strip()
        if t:
            return t
    except OSError:
        pass
    import secrets
    t = secrets.token_urlsafe(24)
    DATA.mkdir(parents=True, exist_ok=True)
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(t + "\n")
    return t


async def calls_listen_check(req):
    """GET /calls/listen/check (header X-Eagle-Live-Listen): 200 {"paired": true} for a paired device, 403 {"paired": false} otherwise.
    Read-only: it never opens a call or touches any state."""
    got, tok = req.headers.get("X-Eagle-Live-Listen", "").strip(), listen_token()
    ok = bool(got) and hmac.compare_digest(got, tok)
    return web.json_response({"paired": ok}, status=200 if ok else 403)


async def calls_listen(req):
    """POST /calls/listen {"title"?}: the app's Start listening button. The same flip as /calls/start (a call opens, capture is welcome), but
    for a paired device: header X-Eagle-Live-Listen = DATA/listen.token (or the write secret). The phone and the web app hold no write secret, and
    anything else on the tailnet holds neither, so only a paired device's tap starts listening. Nothing arms or starts a call by itself."""
    got, tok = req.headers.get("X-Eagle-Live-Listen", "").strip(), listen_token()
    if not (got and hmac.compare_digest(got, tok)) and not write_allowed(req):
        return bad("this device is not paired: open the app once with ?pair=<token> (token in DATA/listen.token)", 403)
    b = await body(req)
    if CALLS.get("active"):
        return web.json_response({"ok": True, "title": CALLS["title"], "active": True, "already": True})
    keep = {k: CALLS.get(k) for k in ("mode", "brief", "briefs")}
    title = _calls_text(b.get("title"), 200) or (CALLS.get("armed") or {}).get("title") or CALLS.get("title") or ""
    eid = _armed_event_id(title)
    CALLS.update(_calls_blank())
    CALLS.update(keep)
    CALLS["event_id"] = eid
    _CALLS_PARTIAL.clear()
    CALLS["title"] = title
    CALLS["active"] = True
    CALLS["media"] = await _call_media()   # Start listening gets its own room too: the capture agent follows /calls/media
    _calls_save()
    return web.json_response({"ok": True, "title": CALLS["title"], "active": True})


async def calls_reset(req):
    if not write_allowed(req):
        return bad("writes need a Eagle Live write token (or the shared write secret)", 403)
    await _media_release()
    keep = CALLS.get("briefs") or {}   # the calendar's briefs outlive a reset, like brief.json did
    CALLS.update(_calls_blank())
    CALLS["briefs"] = keep
    _CALLS_PARTIAL.clear()
    _calls_save()
    return web.json_response({"ok": True, "active": False})


async def calls_heartbeat(req):
    """POST /calls/heartbeat {"source": "THEM:loop", "stt_lag": 0.8?} (write secret, like /calls/transcript): the capture chain is
    up and audio is arriving. Sent every ~2 s by the transcript producer."""
    if not write_allowed(req):
        return bad("writes need a Eagle Live write token (or the shared write secret)", 403)
    b = await body(req)
    if policy_off(CALLS.get("title")):
        return capture_refused("heartbeat", CALLS.get("title"))
    now = time.time()
    CAPTURE["hb_t"] = now
    if isinstance(b.get("stt_lag"), (int, float)) and not isinstance(b.get("stt_lag"), bool):
        CAPTURE["lag"] = round(float(b["stt_lag"]), 2)
    if b.get("source"):
        CAPTURE["sources"][str(b["source"])[:32]] = now
    return web.json_response({"ok": True})


def _norm_mode(v) -> str | None:
    m = str(v or "").strip().lower()
    m = CALLS_MODE_ALIAS.get(m, m)
    return m if m in CALLS_MODES else None


async def calls_mode_set(req):
    """POST /calls/mode {"mode": copilot|listen|practice|brief} (display API auth, like /bullets: the MCP set_mode tool and the
    badge click). Going to listen-only drops the cards already kept, so none can ever be drawn."""
    b = await body(req)
    m = _norm_mode(b.get("mode"))
    if m is None:
        return bad('"mode" must be one of: ' + ", ".join(CALLS_MODES))
    CALLS["mode"] = m
    if m == "listen":
        CALLS["cards"] = []
    _calls_save()
    return web.json_response({"ok": True, "mode": m})


async def calls_policy(req):
    """POST /calls/policy {"title","contact","regions"?,"mode"?}: the call's mode (full / listen+build / notes-only / off) and the
    consent line for all-party attendees. Interviews are always off. Does not start capture."""
    import callpolicy
    b = await body(req)
    d = callpolicy.decide(b.get("title"), b.get("contact"), b.get("regions") or (), b.get("mode"))
    return web.json_response({"ok": True, **d})


async def calls_policy_settings(req):
    """GET /calls/policy: the call-policy tenant settings this server runs with (build domain, cap, build lane; no names)."""
    import callpolicy
    try:
        return web.json_response({"ok": True, **callpolicy.settings()})
    except ValueError as e:
        return web.json_response({"ok": False, "error": str(e)}, status=500)


async def calls_ask(req):
    """POST /calls/ask {"text","contact"?,"call_id"?}: the ask detector. An ask becomes a scoped build job (acceptance, sandbox
    subdomain, $25 cap) read back on the Calls panel as the card's `say`; nothing is dispatched or sent from here."""
    import callpolicy
    b = await body(req)
    if policy_off(CALLS.get("title")) or calls_no_cards():
        return web.json_response({"ok": True, "ask": False, "suppressed": True})
    if not callpolicy.detect_ask(b.get("text")):
        return web.json_response({"ok": True, "ask": False})
    try:
        job = callpolicy.build_job(b.get("text"), b.get("contact", ""), b.get("call_id", ""))
    except ValueError as e:
        return web.json_response({"ok": False, "error": str(e)}, status=500)
    CALLS.setdefault("builds", []).append(job)
    _calls_save()
    return web.json_response({"ok": True, "ask": True, "job": job})


async def calls_arm(req):
    """POST /calls/arm {"title", "markdown"?, "mode"?, "notes"?, "no_ai"?} (display API auth): the calendar's side. Brief loaded, call NOT started and
    nothing listening: capture and the copilot act only on an open call (active), and only the person flips that
    (POST /calls/start). Arming never sets active and never touches the transcript or cards."""
    b = await body(req)
    was_no_ai = bool((CALLS.get("armed") or {}).get("no_ai"))
    if b.get("mode") is not None:
        m = _norm_mode(b.get("mode"))
        if m is None:
            return bad('"mode" must be one of: ' + ", ".join(CALLS_MODES))
        CALLS["mode"] = m
    elif was_no_ai and calls_mode() == "listen":
        CALLS["mode"] = "copilot"   # the listen mode a no-AI arm set ends with that call; the next call is copilot again
    eid = _calls_text(b.get("event_id"), 200)
    if b.get("markdown"):
        md = str(b["markdown"]).strip()[:20000]
        if eid:
            CALLS.setdefault("briefs", {})[eid] = md   # keyed by calendar event id: arming the next call never overwrites this one's
        else:
            CALLS["brief"] = md
    CALLS["armed"] = {"title": _calls_text(b.get("title"), 200), "t": time.time(), "event_id": eid}
    # A no-AI interview (ask 9452): the title, the brief or the invite notes bar AI, or the caller says so. The call is armed
    # `off`: listen mode (no card ever kept or drawn) and policy_off refuses capture for this title.
    if b.get("no_ai") is True or _bars_ai(b.get("title"), b.get("markdown"), b.get("notes")):
        CALLS["armed"]["no_ai"] = True
    if not CALLS["active"]:
        CALLS["title"] = CALLS["armed"]["title"] or CALLS["title"]
    _calls_save()
    return web.json_response({"ok": True, "armed": CALLS["armed"], "active": bool(CALLS["active"]), "mode": calls_mode(),
                              "policy": "off" if CALLS["armed"].get("no_ai") else None})


def _event_prep(ev: dict) -> str:
    """The Prep of a calendar event with no hand-made brief: who, when, where (the event itself, never a guess about the people)."""
    rows = [f"# {ev.get('summary') or 'Call'}", "", f"- When: {ev.get('day_label', '')} {ev.get('time', '')}".rstrip()]
    if ev.get("attendees"):
        rows.append("- With: " + ", ".join(ev["attendees"]))
    if ev.get("location"):
        rows.append(f"- Where: {ev['location']}")
    if ev.get("join_url"):
        rows.append(f"- Link: {ev['join_url']}")
    return "\n".join(rows)


async def calendar_join(req):
    """POST /calendar/join {"id"} (display API auth): the one-click Join of the Calendar tab (UTO-13840, Granola's notification click).
    Finds the event in a fresh calendar read, arms its call (title, event id, Prep brief; the same no-AI policy as /calls/arm), opens the
    call (capture starts) unless the policy bars AI for it or another call is open, and answers the meeting's join_url for the app to open."""
    b = await body(req)
    ev = await calendar_view.find_event(str(b.get("id") or "").strip(), wrap=practice_live._full_speed)
    if not ev:
        return bad("no such event in the next days (the calendar changed? reload the Calendar tab)", 404)
    title, eid = _calls_text(ev.get("summary"), 200), ev["id"]
    out = {"ok": True, "id": eid, "title": title, "join_url": ev.get("join_url", ""), "started": False, "prep": True}
    if CALLS.get("active") and CALLS.get("event_id") != eid:
        out.update(reason=f"a call is already open ({CALLS.get('title')}): end it first", prep=False)
        return web.json_response(out)
    no_ai = _bars_ai(title, None, ev.get("description"))
    briefs = CALLS.setdefault("briefs", {})
    briefs.setdefault(eid, _event_prep(ev))
    if not CALLS.get("active"):
        if bool((CALLS.get("armed") or {}).get("no_ai")) and calls_mode() == "listen":
            CALLS["mode"] = "copilot"
        CALLS["armed"] = {"title": title, "t": time.time(), "event_id": eid, **({"no_ai": True} if no_ai else {})}
        CALLS["title"] = title
    if CALLS.get("active"):
        out.update(started=True, already=True)
    elif policy_off(title):
        out.update(policy="off", reason="AI interview: capture is off during this event (the interview bars AI)")
        print(f"eagle-live: no-AI interview: capture refused (calendar join) for event {title[:120]!r}: policy off", flush=True)
    else:
        why = await practice_live.capture_block("capture")
        if why:
            out.update(reason=why)
        else:
            await _media_release()
            _open_call(title, await _call_media())
            out.update(started=True, recording=CALLS["rec_id"])
    _calls_save()
    return web.json_response(out)


async def calls_briefs_set(req):
    """POST /calls/briefs {"briefs": [{"id"|"event_id", "title"?, "markdown"?, ...}]} (display API auth, like /calls/arm): the calendar's briefs,
    stored by calendar event id. A brief with no "markdown" is rendered from its fields (goal, profile, history, ...). Never starts a call."""
    b = await body(req)
    items = b.get("briefs")
    if not isinstance(items, list):
        return bad('"briefs" must be a list')
    store, n = CALLS.setdefault("briefs", {}), 0
    for it in items:
        if not isinstance(it, dict):
            continue
        eid = _calls_text(it.get("event_id") or it.get("id"), 200)
        md = str(it.get("markdown") or _brief_markdown(it)).strip()[:20000]
        if eid and md:
            store[eid] = md
            n += 1
    for k in list(store)[:-200]:   # bounded
        store.pop(k, None)
    _calls_save()
    return web.json_response({"ok": True, "stored": n, "events": len(store)})


def _brief_markdown(b: dict) -> str:
    p = b.get("person") or {}
    who = ", ".join(x for x in (p.get("name"), p.get("role"), b.get("company")) if x)
    out = [f"# {b.get('title', '')}"] + ([who] if who else [])
    for head, key in (("Goal", "goal"), ("Profile", "profile"), ("History", "history"), ("Last call", "last_call"), ("Ask", "ask")):
        v = b.get(key)
        if v:
            out += ["", f"## {head}"] + ([str(v)] if isinstance(v, str) else [f"- {x}" for x in v])
    if b.get("questions"):
        out += ["", "## Likely questions"] + [f"- **{q.get('q')}** {q.get('a')}" for q in b["questions"] if isinstance(q, dict)]
    return "\n".join(out) if len(out) > 1 else ""


async def calls_brief_set(req):
    """POST /calls/brief {"markdown": "..."} (MCP set_brief): the pre-call brief, a scrollable panel. Empty clears it."""
    b = await body(req)
    CALLS["brief"] = str(b.get("markdown") or "").strip()[:20000]
    _calls_save()
    return web.json_response({"ok": True, "chars": len(CALLS["brief"])})


def _speed_path() -> Path:
    return DATA / "call_speed.jsonl"


async def calls_drawn(req):
    """POST /calls/drawn {"id": card id} (spec 005): the app drew this card version on screen. The first ack stamps `card_drawn` (the first
    words are readable); the ack of the completed card stamps `full_drawn`. Display API auth, like /calls/used. Server time, not the app's clock."""
    b = await body(req)
    t = time.time()
    c = next((c for c in CALLS["cards"] if isinstance(b.get("id"), int) and c["id"] == b["id"]), None)
    if c is None:
        return web.json_response({"ok": False, "error": "no such card"}, status=404)
    st = c.setdefault("stamps", {})
    st.setdefault("card_drawn", t)
    if not c.get("partial"):
        st.setdefault("full_drawn", t)
    # the app acks the card version it drew: a streamed first bullet is not the full answer
    row = {"call": CALLS.get("rec_id", ""), "title": CALLS.get("title", ""), "card": c["id"], "line_id": c.get("line_id"), "stamps": st}
    try:
        with _speed_path().open("a") as f:
            f.write(json.dumps(row) + "\n")
    except OSError:
        pass
    _calls_save()
    return web.json_response({"ok": True, "id": c["id"], "hops": callstamps.hops(st)})


def speed_view(scope: str = "call", days: float = 30) -> dict:
    """GET /calls/metrics: p50/p95 per hop. scope=call: the open (or last) call's cards; scope=all: every card acked in the last `days` days."""
    if scope != "all":
        out = callstamps.summarize(CALLS["cards"])
        out.update({"scope": "call", "title": CALLS.get("title", ""), "call": CALLS.get("rec_id", "")})
        return out
    cut, by = time.time() - days * 86400, {}
    try:
        for raw in _speed_path().read_text().splitlines():
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            if r.get("stamps", {}).get("card_posted", 0) >= cut:
                by[(r.get("call"), r.get("card"))] = {"id": r.get("card"), "line_id": r.get("line_id"), "stamps": r["stamps"]}
    except OSError:
        pass
    out = callstamps.summarize(list(by.values()))
    out.update({"scope": "all", "days": days})
    return out


async def calls_metrics(req):
    try:
        days = float(req.query.get("days", "30"))
    except ValueError:
        days = 30
    v = speed_view("all" if req.query.get("scope") == "all" or req.query.get("all") else "call", days)
    if req.query.get("rows") not in ("1", "true"):
        v.pop("rows", None)
    return web.json_response(v)


async def calls_used(req):
    """POST /calls/used {"id": n} (the card's Used button): the card clears from the screen. {"all": true} clears every card."""
    b = await body(req)
    n = 0
    for c in CALLS["cards"]:
        if b.get("all") is True or (isinstance(b.get("id"), int) and c["id"] == b["id"]):
            n += not c.get("used")
            c["used"] = True
    _calls_save()
    return web.json_response({"ok": True, "used": n})


async def calls_postcall_set(req):
    """POST /calls/postcall: update the post-call panel after the fact (e.g. the follow-up went out). Same fields as /call/end;
    a field left out keeps its value."""
    b = await body(req)
    if b.get("clear"):   # no call, no After call: a stray panel (a test's notes, 12-11) is purged here
        CALLS["postcall"] = None
        _calls_save()
        return web.json_response({"ok": True, "postcall": None})
    cur = CALLS.get("postcall") or {}
    new = postcall_build(None, b)
    for k in ("summary", "build"):
        new[k] = new[k] or cur.get(k, "")
    if not b.get("asks"):
        new["asks"] = cur.get("asks", [])
    if not (b.get("followup") or b.get("followup_status")):
        new["followup"] = {**cur.get("followup", {"status": "none", "draft": ""}),
                           **({"draft": new["followup"]["draft"]} if new["followup"]["draft"] else {})}
    new["call_id"], new["title"], new["lines"] = cur.get("call_id"), cur.get("title", ""), cur.get("lines", 0)
    if cur.get("speed"):
        new["speed"] = cur["speed"]
    new["completed"] = b["completed"] if isinstance(b.get("completed"), bool) else bool(cur.get("completed", cur.get("lines", 0)))
    new["ended_at"] = cur.get("ended_at", new["ended_at"])
    CALLS["postcall"] = new
    _calls_save()
    return web.json_response({"ok": True, "postcall": new})


# ---------- SESSION: the day's plan as a checklist (Eagle's session-plan.json) ----------
# GET /api/eagle-live/session. The plan is a small JSON Eagle writes ($EAGLE_LIVE_SESSION_PLAN, default ~eagle/.claude/state/session-plan.json):
#   {"title", "goal"?: "<what Tyler and Eagle are working on, one sentence>", "since": <epoch s>, "items": [{"id", "title", "detail"?, "signal"?: "<key>", "done"?: bool}]}
# An item is checked when its own `done` is true or its `signal` key is truthy in session-signals.json (beside the plan; the fleet's signal
# writers put the calendar booking, the Terac completion email, send ledgers and cards there). Videos recorded = distinct scripts in
# take_log.jsonl since `since`; calls booked and paid work started come from signals.counts. The first unchecked item is `current`.
SESSION_PLAN = Path(os.environ.get("EAGLE_LIVE_SESSION_PLAN") or "/home/eagle/.claude/state/session-plan.json")


def _json_file(p: Path):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


# Who the session is between, shown at the top of the Session tab so it says plainly whose session it is (UTO-13900, Tyler 12-11:
# "for what Agent Eagle and I are on the session ... the session in itself is not clear at all").
SESSION_WITH = os.environ.get("EAGLE_LIVE_SESSION_WITH") or "You and Agent Eagle"


def session_view() -> dict:
    plan = _json_file(SESSION_PLAN)
    if not isinstance(plan, dict) or not isinstance(plan.get("items"), list):
        return {"ok": True, "plan": False, "with": SESSION_WITH}
    sig = _json_file(SESSION_PLAN.with_name("session-signals.json")) or {}
    since = float(plan.get("since") or 0)
    items, cur = [], None
    for i, it in enumerate(plan["items"]):
        if not isinstance(it, dict):
            continue
        done = bool(it.get("done")) or bool(it.get("signal") and sig.get(it["signal"]))
        if not done and cur is None:
            cur = len(items)
        items.append({"id": str(it.get("id") or i), "title": str(it.get("title") or ""), "detail": str(it.get("detail") or ""), "done": done})
    counts = sig.get("counts") if isinstance(sig.get("counts"), dict) else {}
    return {"ok": True, "plan": True, "title": str(plan.get("title") or "Session"), "goal": str(plan.get("goal") or ""),
            "since": since or None, "with": SESSION_WITH, "items": items, "current": cur,
            "now": items[cur]["title"] if cur is not None else "",
            "end": {"calls_booked": int(counts.get("calls_booked") or 0), "paid_started": int(counts.get("paid_started") or 0),
                    "videos_recorded": int(counts.get("videos_recorded") or 0)}}


def session_notes_path() -> Path:
    return DATA / "session-notes.json"


def session_notes() -> list[dict]:
    d = _json_file(session_notes_path())
    return [n for n in d if isinstance(n, dict) and n.get("text")] if isinstance(d, list) else []


SESSION_KEEP_NOTES = 100
NOTE_KINDS = ("know", "say", "next", "done")


async def session_note_post(req):
    """POST /session/note {"text", "kind"?: know|say|next|done, "id"?}: one line on the Session tab's feed, newest first: what Tyler
    should know or say next, written by Eagle outside any call (MCP post_session_note). Display API auth (EAGLE_LIVE_TOKEN) like /bullets.
    With "id" of an existing note it replaces that note; {"clear": true} empties the feed."""
    b = await body(req)
    if b.get("clear"):
        atomic_write(session_notes_path(), "[]")
        return web.json_response({"ok": True, "notes": 0})
    text = _calls_text(b.get("text"), 600).strip()
    if not text:
        return bad('"text" is required')
    kind = str(b.get("kind") or "know").lower()
    kind = kind if kind in NOTE_KINDS else "know"
    notes = session_notes()
    want = b.get("id")
    i = next((k for k, n in enumerate(notes) if want is not None and n.get("id") == want), None)
    if i is not None:
        notes[i] = {**notes[i], "text": text, "kind": kind}
        n = notes[i]
    else:
        n = {"id": (max([x.get("id", 0) for x in notes if isinstance(x.get("id"), int)] or [0]) + 1), "t": time.time(), "kind": kind, "text": text}
        notes.append(n)
        del notes[:-SESSION_KEEP_NOTES]
    atomic_write(session_notes_path(), json.dumps(notes))
    return web.json_response({"ok": True, "note": n, "notes": len(notes)})


async def session_status_post(req):
    """POST /session/status {"doing": "text"|{text,ref?,link?}, "next": [..], "blocked": [..]}: the Session tab's DOING NOW / NEXT / BLOCKED strip
    (MCP set_session_status). Auth: the X-Eagle-Live-Write secret, or the display token like /session/note. Each line's UTO-N / PR #N becomes its link.
    The strip shows this for STATUS_FRESH (10 min), then falls back to what session.md says."""
    if write_allowed(req):
        try:
            b = await req.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return bad("body is not JSON")
        if not isinstance(b, dict):
            return bad("body must be a JSON object")
    else:
        b = await body(req)
    st = session_data.status_norm(b)
    if not st["doing"] and not st["next"] and not st["blocked"]:
        return bad('give at least one of "doing", "next", "blocked"')
    try:
        atomic_write(session_data.STATUS_PATH, json.dumps({**st, "t": time.time()}))
    except OSError as e:
        return bad(f"cannot write the status: {e.strerror}", 500)
    return web.json_response({"ok": True, "doing": bool(st["doing"]), "next": len(st["next"]), "blocked": len(st["blocked"])})


async def session_plan_post(req):
    """POST /session/plan {"title"?, "goal"?, "items": [{"id"?, "title", "detail"?, "signal"?, "done"?, "kind"?, "usd"?, "minutes"?, "at"?, "end"?,
    "ready"?}], "since"?}: Eagle sets the day's plan (MCP set_session_plan); an item's block fields put it on the run-of-show as that kind of block,
    at / end as epoch s or "HH:MM" Cairo. It writes the same file GET /api/eagle-live/session reads ($EAGLE_LIVE_SESSION_PLAN): one source of truth."""
    b = await body(req)
    items = b.get("items")
    if not isinstance(items, list) or not items or not all(isinstance(x, (dict, str)) for x in items):
        return bad('"items" must be a non-empty list of {title, detail?, signal?, done?} (or plain strings)')
    norm = []
    for i, x in enumerate(items[:40]):
        x = {"title": x} if isinstance(x, str) else x
        if not str(x.get("title") or "").strip():
            return bad("every item needs a title")
        norm.append({"id": str(x.get("id") or f"i{i + 1}"), "title": _calls_text(x["title"], 200), "detail": _calls_text(x.get("detail"), 300),
                     **({"signal": str(x["signal"])[:60]} if x.get("signal") else {}), "done": bool(x.get("done")),
                     **session_rundown.plan_block_fields(x, dt.datetime.now(dt.timezone.utc))})   # kind, usd, minutes, at/end, ready (UTO-16488)
    old = _json_file(SESSION_PLAN) if isinstance(_json_file(SESSION_PLAN), dict) else {}
    goal = b.get("goal") if b.get("goal") is not None else old.get("goal")
    plan = {"title": _calls_text(b.get("title") or old.get("title") or "Session", 120), "goal": _calls_text(goal, 300),
            "since": float(b.get("since") or old.get("since") or time.time()), "items": norm}
    try:
        SESSION_PLAN.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(SESSION_PLAN, json.dumps(plan, indent=1))
    except OSError as e:
        return bad(f"cannot write the plan: {e.strerror}", 500)
    return web.json_response({"ok": True, "items": len(norm)})


async def rundown_build() -> dict:
    """The Session tab's run-of-show (UTO-13842): fleet feed + today's calendar + Eagle's plan, ranked by money, with now / next.
    The prompter queue is no longer a source: the prompter moved to Universe (fleet#18802)."""
    now = dt.datetime.now(dt.timezone.utc)
    raw, errors = [], {}
    sources = (("fleet", lambda: session_rundown.src_fleet(DATA)), ("plan", lambda: session_rundown.src_plan(_json_file(SESSION_PLAN))))
    for name, fn in sources:
        try:
            raw.append((name, await asyncio.to_thread(fn)))
        except Exception as e:   # one failed source never blanks the list
            errors[name] = str(e)[:160]
    try:
        up = await calendar_view.upcoming({"days": "1"}, wrap=practice_live._full_speed)
        raw.append(("calendar", session_rundown.src_calendar(up.get("events", []), now)))
    except Exception as e:
        errors["calendar"] = str(e)[:160]
    return session_rundown.build(raw, session_rundown.state_load(DATA / "session-rundown.json"), now, errors=errors)


async def session_rundown_get(req):
    """GET /api/eagle-live/session/rundown: today's blocks in order, each with why / minutes / ready material / state, plus now, next and the end-of-session summary."""
    return web.json_response({"ok": True, **await rundown_build()})


async def session_block_post(req):
    """POST /session/block {"id", "state": "done"|"skip"|"open", "outcome"?}: Done / Skip on one block with the outcome recorded (Tyler's tap, or Eagle for him).
    Auth: the X-Eagle-Live-Write secret, or the display token like /session/note."""
    if write_allowed(req):
        try:
            b = await req.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return bad("body is not JSON")
        if not isinstance(b, dict):
            return bad("body must be a JSON object")
    else:
        b = await body(req)
    bid = str(b.get("id") or "").strip()
    if not bid:
        return bad('"id" is required')
    path = DATA / "session-rundown.json"
    try:
        st = session_rundown.state_set(session_rundown.state_load(path), dt.datetime.now(dt.timezone.utc), bid, str(b.get("state") or ""), str(b.get("outcome") or ""))
        atomic_write(path, json.dumps(st))
    except ValueError as e:
        return bad(str(e))
    except OSError as e:
        return bad(f"cannot write the rundown: {e.strerror}", 500)
    return web.json_response({"ok": True, **await rundown_build()})


async def session_get(req):
    """GET /api/eagle-live/session: the Session tab. "data" = session_data.build(): ONE header line + the newest-first log, computed from the
    ledger, take hub, fleet-whatchanged and cards (never a hand-written title). plan/notes stay for old clients; the tab no longer shows them."""
    v = session_view()
    data = await asyncio.to_thread(session_data.build)
    return web.json_response({**v, "data": data, "notes": sorted(session_notes(), key=lambda n: -n.get("t", 0))[:60]})


# ---------- PRACTICE: the mock AI interviewer (before an interview, never during) ----------
# POST /calls/practice/start {venue, questions?} -> {id, questions}; POST /calls/practice/<id>/answer {i, text, seconds};
# POST /calls/practice/<id>/finish -> the score card, written to DATA/practice/<id>.json; GET /calls/practice/<id> reads it.
# The voice (Polly/Kokoro out, faster-whisper in) runs in the app; the text and the timing come here.
PRACTICE: dict[str, dict] = {}


def practice_dir() -> Path:
    return DATA / "practice"


def practice_questions(venue: str) -> list[str]:
    try:
        pack = json.loads((DATA / "prep" / f"{venue}.json").read_text())
        qs = [q["q"] if isinstance(q, dict) else str(q) for q in (pack.get("questions") if isinstance(pack, dict) else pack)]
        if qs:
            return qs
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return list(practice.DEFAULT_PACKS.get(venue, []))


async def practice_start(req):
    b = await body(req)
    if policy_off(CALLS.get("title")) and CALLS.get("active"):
        return bad("an AI interview is in its slot: practice runs before it, never during", 409)
    venue = re.sub(r"[^a-z0-9_-]", "", str(b.get("venue") or "alignerr").lower())[:40] or "alignerr"
    qs = [str(q)[:400] for q in (b.get("questions") or []) if str(q).strip()][:20] or practice_questions(venue)
    if not qs:
        return bad(f"no questions for venue {venue!r}", 404)
    sid = f"{int(time.time())}-{venue}"
    PRACTICE[sid] = {"id": sid, "venue": venue, "questions": qs, "answers": [None] * len(qs), "t": time.time()}
    return web.json_response({"ok": True, "id": sid, "mode": "practice", "questions": qs})


async def practice_answer(req):
    s = PRACTICE.get(req.match_info["id"])
    if not s:
        return bad("unknown practice id", 404)
    b = await body(req)
    i = b.get("i")
    if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(s["questions"]):
        return bad('"i" must be a question index', 400)
    try:
        secs = float(b.get("seconds"))
    except (TypeError, ValueError):
        return bad('"seconds" is required', 400)
    s["answers"][i] = {"q": s["questions"][i], "text": _calls_text(b.get("text"), 8000), "seconds": max(0.0, secs)}
    return web.json_response({"ok": True, "replay": practice.score_answer(s["answers"][i]["text"], secs)})


async def practice_finish(req):
    s = PRACTICE.get(req.match_info["id"])
    if not s:
        return bad("unknown practice id", 404)
    card = practice.score_card(s)
    try:
        practice_dir().mkdir(parents=True, exist_ok=True)
        atomic_write(practice_dir() / f"{s['id']}.json", json.dumps(card))
    except OSError as e:
        return bad(f"could not write the score card: {e}", 500)
    return web.json_response({"ok": True, **card})


async def practice_get(req):
    sid = re.sub(r"[^a-z0-9_-]", "", req.match_info["id"].lower())
    try:
        return web.json_response(json.loads((practice_dir() / f"{sid}.json").read_text()))
    except (OSError, ValueError):
        return bad("no score card", 404)


# ---------- CALL RECORDINGS: every final line is kept on disk, past the 300-line window ----------
# DATA/calls/<id>.jsonl (see callrec.py). GET /calls/recordings, /calls/recordings/<id>, /calls/recordings/<id>/analysis,
# POST /calls/recordings/<id>/practice (the questions THEM asked, replayed as a practice run).
_REC_SEEN: set = set()


def rec_on() -> bool:
    """Recording is opt-in (EAGLE_LIVE_RECORD_CALLS=1): until now nothing but calls.json was written, and a call is private."""
    return os.environ.get("EAGLE_LIVE_RECORD_CALLS", "").lower() in ("1", "true", "yes", "on")


def rec_dir() -> Path:
    return DATA / "calls"


def new_rec_id() -> str:
    """A recording id: the start second, with -2, -3 ... when a recording of that second exists (two calls opened in one second
    must not share a file: the memory would then hide the earlier call from the later one)."""
    base = rid = time.strftime("%Y%m%d-%H%M%S")
    n = 1
    while (rec_dir() / f"{rid}.jsonl").exists():
        n += 1
        rid = f"{base}-{n}"
    return rid


def _rec_line(line: dict) -> None:
    if not line.get("final") or not rec_on():
        return
    if not CALLS.get("rec_id"):
        CALLS["rec_id"] = new_rec_id()
    key = (CALLS["rec_id"], line["id"])
    if key in _REC_SEEN:
        return
    _REC_SEEN.add(key)
    try:
        callrec.append_line(rec_dir(), CALLS["rec_id"], {"title": CALLS.get("title", ""), "started_at": time.time(),
                                                         "event_id": CALLS.get("event_id", "")}, line)
    except OSError:
        pass


def _rec_meta(**kw) -> None:
    if CALLS.get("rec_id") and rec_on():
        try:
            callrec.write_meta(rec_dir(), CALLS["rec_id"], {"title": CALLS.get("title", ""), "event_id": CALLS.get("event_id", ""),
                                                            "cards": CALLS.get("cards", []), **kw})
        except (OSError, ValueError):
            pass


def calls_memory_view(question: str | None = None, k: int = 3) -> dict:
    """Cross-call memory (callmemory.py, UTO-18114): what Tyler said on past recorded calls when asked something close to the open
    call's latest THEM question (or `question`). Listen-only mode gets none: it bans assistance."""
    if calls_no_cards():
        return {"suppressed": True, "mode": "listen"}
    q = callmemory.last_question(CALLS["transcript"]) if question is None else question
    try:
        hits = callmemory.recall(rec_dir(), q, k=k, exclude_rec=CALLS.get("rec_id", "") if CALLS.get("active") else "",
                                 event_id=CALLS.get("event_id", ""))
        st = callmemory.stats(rec_dir())
    except (OSError, ValueError):
        hits, st = [], {"calls": 0, "pairs": 0}
    return {"question": q[:400], "hits": hits, **st}


async def calls_memory(req):
    """GET /calls/memory?q=<text>&k=<1..10>: past answers to a question across every recorded call; no q = the open call's last
    THEM question. Same auth as /calls/recordings (they read the same files)."""
    try:
        k = max(1, min(10, int(req.query.get("k", "3"))))
    except ValueError:
        return bad("k must be an integer")
    q = req.query.get("q")
    return web.json_response({"ok": True, "active": bool(CALLS["active"]), **calls_memory_view(q[:400] if q else None, k)})


async def rec_list(req):
    return web.json_response({"ok": True, "recordings": callrec.listing(rec_dir())})


def _rec_get(req):
    rid = callrec.safe_id(req.match_info["id"])
    if rid == "current":
        rid = CALLS.get("rec_id", "")
    return callrec.load(rec_dir(), rid)


async def rec_get(req):
    c = _rec_get(req)
    return web.json_response({"ok": True, **c}) if c else bad("no such recording", 404)


async def rec_analysis(req):
    c = _rec_get(req)
    return web.json_response({"ok": True, **callrec.analyze(c)}) if c else bad("no such recording", 404)


async def rec_practice(req):
    c = _rec_get(req)
    if not c:
        return bad("no such recording", 404)
    if policy_off(CALLS.get("title")) and CALLS.get("active"):
        return bad("an AI interview is in its slot: practice runs before it, never during", 409)
    qs = callrec.practice_questions(c)
    if not qs:
        return bad("that call has no questions from them to practise", 404)
    sid = f"{int(time.time())}-call-{c['id']}"[:80]
    PRACTICE[sid] = {"id": sid, "venue": f"call-{c['id']}", "questions": qs, "answers": [None] * len(qs), "t": time.time()}
    return web.json_response({"ok": True, "id": sid, "mode": "practice", "questions": qs})


# ---------- POST-CALL ANALYSIS (callinsight.py): written at call end from the transcript Tyler's own listening produced ----------
def _insight_run(call_id=None) -> str:
    """Analyse the call that just ended and keep it at DATA/insights/<id>.json. Never opens a call or changes a mode: with no
    final lines (nothing was heard) it writes nothing. Mode `listen` keeps its no-assistance ban on live cards, but the after-call
    analysis is for Tyler alone, so it runs for every mode that has a transcript."""
    lines = [l for l in CALLS.get("transcript") or [] if l.get("final") and str(l.get("text") or "").strip()]
    if not lines:
        return ""
    rid = CALLS.get("rec_id") or callrec.safe_id(str(call_id or "")) or time.strftime("%Y%m%d-%H%M%S")
    try:
        a = callinsight.build({"id": rid, "title": CALLS.get("title", ""), "event_id": CALLS.get("event_id", ""),
                               "cards": CALLS.get("cards", []), "lines": lines})
        a["mode"] = CALLS.get("mode", "")
        callinsight.save(DATA, a)
    except (OSError, ValueError, KeyError):
        return ""
    return a["id"]


async def insights_dash(req):
    """GET /calls/insights: every analysed call (score, outcome, tracker row) and the answer-pattern vs pass/fail table."""
    return web.json_response({"ok": True, **callinsight.dashboard(DATA)})


async def insight_get(req):
    rid = callrec.safe_id(req.match_info["id"])
    if rid == "current":
        rid = CALLS.get("rec_id", "")
    a = callinsight.load(DATA, rid)
    if not a and rid:   # a recording kept on disk but not yet analysed: analyse it now (a read, nothing is opened)
        c = callrec.load(rec_dir(), rid)
        if c and c["lines"]:
            a = callinsight.build({**c, "lines": [{**l, "final": True} for l in c["lines"]]})
            callinsight.save(DATA, a)
    return web.json_response({"ok": True, **a}) if a else bad("no such analysis", 404)


async def insight_outcome(req):
    """POST /calls/insights/<id>/outcome {outcome: pass|fail|pending, tracker_row?}: filled when the next invite or rejection arrives."""
    b = await body(req)
    try:
        a = callinsight.set_outcome(DATA, callrec.safe_id(req.match_info["id"]), str(b.get("outcome") or "").lower(),
                                    str(b.get("tracker_row") or "")[:120])
    except ValueError as e:
        return bad(str(e))
    return web.json_response({"ok": True, "id": a["id"], "outcome": a["outcome"], "tracker_row": a.get("tracker_row", "")}) if a else bad("no such analysis", 404)


async def insight_email(req):
    """POST /calls/insights/email {from, subject, body}: an invite or rejection that arrived; fills pass/fail on the pending call it names.
    The mail poller (the fleet's inbox reader) posts every interview-related email here; a non-match changes nothing."""
    b = await body(req)
    a = callinsight.apply_email(DATA, str(b.get("from") or ""), str(b.get("subject") or ""), str(b.get("body") or ""))
    return web.json_response({"ok": True, "matched": bool(a), "id": a["id"] if a else "", "outcome": a["outcome"] if a else ""})


# ---------- MOVED: the prompter and the record queue live in Universe now (fleet#18802) ----------
# Eagle Live does calls only. Every old video/prompter path answers 410 {"moved_to": "universe"} on every method, and the caller
# is logged (route, peer address, user agent; the same fields refuse_no_call logs) so a stray writer can be found. Nothing here
# reads or removes the old files under EAGLE_LIVE_DATA (queue.json, the take log, cursor.jsonl, takes/, script history).
MOVED_ROUTES = ("/script", "/prompter", "/prompter/{tail:.*}", "/speaker-script", "/speaker-script/{tail:.*}",
                "/queue", "/queue/{tail:.*}", "/take/{tail:.*}", "/vsl", "/handoff", "/approve", "/approval", "/qc", "/beacon",
                "/cursor", "/events", "/api/eagle-live/queue", "/api/eagle-live/queue/{tail:.*}", "/api/eagle-live/sync",
                "/api/eagle-live/take-log")


async def gone(req):
    log_event({"t": time.time(), "ev": "moved_route", "method": req.method, "route": req.path[:200], "peer": req.remote,
               "ua": req.headers.get("User-Agent", "")[:80]})
    # no-store: a browser may cache a 410 by default, and then a stray caller would be logged only once
    return web.json_response({"moved_to": "universe"}, status=410, headers={"Cache-Control": "no-store"})


def make_app() -> web.Application:
    app = web.Application(middlewares=[cors], client_max_size=64 * 1024 * 1024)   # practice answers upload audio
    app[STATE] = State(Feed(), None)
    app.on_shutdown.append(close_feeds)
    app.cleanup_ctx.append(push_ui_changes)
    r = app.router
    r.add_get("/", page)
    r.add_get("/health", health)
    r.add_get("/llm", llm_settings)
    r.add_get("/app", lambda req: web.HTTPFound("/app/"))
    r.add_get("/app/{tail:.*}", web_app)
    r.add_get("/ui/{file}", ui_file)
    r.add_get("/openapi.yaml", openapi)
    r.add_post("/call/start", call_start)
    r.add_post("/call/end", call_end)
    r.add_post("/lines", lines)
    r.add_get("/transcript", transcript)
    r.add_post("/bullets", bullets)
    r.add_post("/status", status)
    practice_live.register(r, set_mode=_practice_set_mode, app=app)
    calendar_view.register(r, wrap=practice_live._full_speed)   # the Calendar tab (UTO-13896): GET /calendar, /api/eagle-live/calendar
    r.add_get("/practice", practice_page)
    r.add_get("/api/eagle-live/practice", practice_page)
    r.add_get("/calls/state", calls_state)
    r.add_get("/calls/wait", calls_wait)
    r.add_get("/calls/analysis", calls_analysis)
    r.add_get("/api/eagle-live/calls/analysis", calls_analysis)
    r.add_post("/calls/transcript", calls_transcript)
    r.add_post("/calls/card", calls_card)
    r.add_post("/calls/start", calls_start)
    for _pre in ("", "/api/eagle-live"):
        r.add_post(_pre + "/calendar/join", calendar_join)   # the Calendar tab's one-click Join (UTO-13840)
    r.add_post("/calls/reset", calls_reset)
    r.add_post("/calls/clear", calls_clear)
    r.add_post("/calls/heartbeat", calls_heartbeat)
    r.add_post("/calls/mode", calls_mode_set)
    r.add_post("/calls/arm", calls_arm)
    r.add_post("/calls/policy", calls_policy)
    r.add_get("/calls/policy", calls_policy_settings)
    r.add_post("/calls/ask", calls_ask)
    r.add_post("/calls/brief", calls_brief_set)
    r.add_post("/calls/briefs", calls_briefs_set)
    r.add_post("/calls/used", calls_used)
    r.add_post("/calls/drawn", calls_drawn)
    r.add_get("/calls/metrics", calls_metrics)
    r.add_post("/calls/postcall", calls_postcall_set)
    for _pre in ("", "/api/eagle-live"):   # the app's Past calls (Calendar tab) reads /api/eagle-live/calls/recordings on the laptop, same origin (UTO-16472)
        r.add_get(_pre + "/calls/memory", calls_memory)
        r.add_get(_pre + "/calls/recordings", rec_list)
        r.add_get(_pre + "/calls/recordings/{id}", rec_get)
        r.add_get(_pre + "/calls/recordings/{id}/analysis", rec_analysis)
        r.add_get(_pre + "/calls/insights", insights_dash)
        r.add_post(_pre + "/calls/insights/email", insight_email)
        r.add_get(_pre + "/calls/insights/{id}", insight_get)
        r.add_post(_pre + "/calls/insights/{id}/outcome", insight_outcome)
    r.add_post("/calls/recordings/{id}/practice", rec_practice)
    r.add_post("/calls/practice/start", practice_start)
    r.add_post("/calls/practice/{id}/answer", practice_answer)
    r.add_post("/calls/practice/{id}/finish", practice_finish)
    r.add_get("/calls/practice/{id}", practice_get)
    r.add_get("/api/eagle-live/calls/practice/{id}", practice_get)
    r.add_get("/feed", feed)
    r.add_get("/audio", audio_ws)
    r.add_get("/buildlog", buildlog)
    r.add_get("/settings", settings)
    r.add_get("/prep", prep_list)
    r.add_get("/prep/next", practice_live.prep_next)
    r.add_get("/prep/{venue}", prep_pack)
    r.add_post("/prep/generate", prep_generate)
    r.add_get("/prep/generate/{job}", prep_generate_status)
    r.add_post("/prep/event/{id}", prep_event_post)   # fleet#18890: a per-call pack Kimi built (prep/build.py --push)
    r.add_get("/profile", profile_get)
    r.add_put("/profile", profile_put)
    # the same reads under /api/eagle-live/, the prefix the phone reaches through the Eagle host (UTO-11765)
    r.add_post("/calls/listen", calls_listen)
    r.add_get("/calls/listen/check", calls_listen_check)
    r.add_get("/api/eagle-live/calls/listen/check", calls_listen_check)
    for _n, _h in (("listen", calls_listen), ("mode", calls_mode_set), ("used", calls_used)):
        r.add_post("/api/eagle-live/calls/" + _n, _h)
    r.add_get("/api/eagle-live/calls/state", calls_state)
    r.add_get("/api/eagle-live/calls/wait", calls_wait)
    r.add_get("/api/eagle-live/session", session_get)
    r.add_get("/session", session_get)
    r.add_post("/session/note", session_note_post)
    r.add_post("/session/plan", session_plan_post)
    r.add_post("/session/status", session_status_post)
    r.add_get("/api/eagle-live/session/rundown", session_rundown_get)
    r.add_get("/session/rundown", session_rundown_get)
    r.add_post("/session/block", session_block_post)
    r.add_get("/api/eagle-live/prep", prep_list)
    r.add_get("/api/eagle-live/prep/next", practice_live.prep_next)
    r.add_get("/api/eagle-live/prep/{venue}", prep_pack)
    r.add_post("/api/eagle-live/prep/generate", prep_generate)
    r.add_get("/api/eagle-live/prep/generate/{job}", prep_generate_status)
    r.add_post("/api/eagle-live/prep/event/{id}", prep_event_post)
    r.add_get("/api/eagle-live/profile", profile_get)
    r.add_put("/api/eagle-live/profile", profile_put)
    r.add_post("/api/eagle-live/state/front", state_front)
    r.add_post("/calls", calls_create)
    r.add_get("/calls/media", calls_media)
    r.add_post("/calls/{id:c_[0-9a-f]{32}}/token", calls_token)
    r.add_post("/calls/{id:c_[0-9a-f]{32}}/end", calls_end_media)
    r.add_get("/desks", desks)
    r.add_post("/desks/open", desks_open)
    r.add_get("/agents", agents)
    r.add_get("/state", state)
    r.add_post("/state/front", state_front)
    for _path in MOVED_ROUTES:
        r.add_route("*", _path, gone)
    return app


if __name__ == "__main__":
    main()
