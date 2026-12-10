"""TALK TO EAGLE: the Prep tab's switch for a live voice conversation with Eagle (a mock interview by voice, coached).

It reuses the existing path, nothing new on the laptop: eagle-voice.py (task eagle-voice) is the one LiveKit client of room `eagle` and FOLLOWS a mode
(idle | conversation | recording) that eagle-mode-proxy on Ra serves (loopback :18832, GET|POST /mode). conversation = the laptop mic is published into the
room and Eagle's voice plays out the speakers; idle = nothing leaves the laptop. This module is only the switch:

  GET  /voice/talk                  -> {ok, state: off|live|unknown, mode, venue, since, forced, refused}   (the proxy's READ-BACK, never a local flag)
  POST /voice/talk {"on": true, "venue": "alignerr"}   policy first (practice_live.capture_block: never during a calendar "AI interview" event),
                                    then the venue's pack goes to /calls/brief and the call mode becomes practice, then mode conversation, read back.
  POST /voice/talk {"on": false}    mode idle, read back; the call mode goes back to what it was.
A tick (every 30 s) forces idle when an "AI interview" slot starts while it is live, so the policy holds mid-session, not only at the switch.
Prior art: Yoodli / Final Round AI voice mock interviews (one question at a time by voice, live captions, per-answer feedback), kit voice-mock-interview-practice.
"""
from __future__ import annotations

import asyncio
import os
import time
from typing import Awaitable, Callable

import aiohttp
from aiohttp import web

MODE_URL = lambda: os.environ.get("VIZIER_EAGLE_MODE_URL", "http://127.0.0.1:18832/mode")   # noqa: E731
STATE: dict = {"venue": "", "since": None, "forced": "", "refused": "", "prev_mode": None}
_TICK: asyncio.Task | None = None
_CTX: dict = {}
_LOG: Callable[[dict], None] = lambda e: None   # set by register: one line per switch in events.jsonl, so a flip can be traced to its caller


async def _mode(method: str = "GET", mode: str | None = None) -> tuple[str, str]:
    """-> (mode, error). POST sets then the proxy reads it back; an unreachable proxy is an error, never a guess."""
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as s:
            async with s.request(method, MODE_URL(), json={"mode": mode} if mode else None) as r:
                j = await r.json(content_type=None)
                if r.status >= 400 or not j.get("ok", True):
                    return "", str(j.get("error") or f"HTTP {r.status}")[:200]
                return str(j.get("mode") or ""), ""
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
        return "", f"eagle mode switch unreachable: {type(e).__name__}"


async def tick_once() -> str | None:
    """Live and an 'AI interview' slot is on: force idle (the policy holds mid-session). -> the reason when it did, else None."""
    mode, err = await _mode()
    if STATE["refused"] and not err and mode not in CAPTURING and not await _CTX["capture_block"]("talk to Eagle"):
        STATE["refused"] = ""   # the slot is over: the switch is available again
    if err or mode not in CAPTURING:
        return None
    why = await _CTX["capture_block"]("talk to Eagle")
    if not why:
        return None
    await _mode("POST", "idle")
    _LOG({"ev": "voice_talk_forced", "was": mode, "why": why[:200]})
    STATE.update(forced=why, venue="", since=None)
    if STATE["prev_mode"] is not None and _CTX["get_mode"]() == "practice":
        _CTX["set_mode"](STATE["prev_mode"] or "copilot")
    STATE["prev_mode"] = None
    return why


MODES = ("idle", "recording", "conversation")   # Tyler's names: Idle, Listen only, Live
NAMES = {"idle": "Idle", "recording": "Listen only", "conversation": "Live"}
CAPTURING = ("recording", "conversation")        # both publish the laptop mic into the room: both are capture


def view(mode: str, err: str) -> dict:
    live = mode in CAPTURING
    state = "unknown" if err else "live" if mode == "conversation" else "listen" if mode == "recording" else "refused" if STATE["refused"] else "off"   # a refusal stays shown until the next switch or the tick sees the slot over
    return {"ok": not err, "state": state, "mode": mode, "error": err,
            "name": NAMES.get(mode, mode), "venue": STATE["venue"] if live else "", "since": STATE["since"] if live else None,
            "forced": STATE["forced"], "refused": STATE["refused"]}


def pack_brief(pack: dict, venue: str) -> str:
    qs = pack.get("questions") or []
    lines = [f"# Mock interview: {pack.get('title') or venue}", "", "Eagle asks these one at a time by voice, listens, and coaches (length, fillers, STAR gaps).", ""]
    for i, q in enumerate(qs, 1):
        lines.append(f"{i}. {q.get('q', '')}")
        if q.get("a"):
            lines.append(f"   - Model answer: {q['a']}")
        if q.get("source"):
            lines.append(f"   - Source: {q['source']}")
    return "\n".join(lines)[:18000]


def register(r: web.UrlDispatcher, *, body: Callable[[web.Request], Awaitable[dict]], get_mode: Callable[[], str], set_mode: Callable[[str], None],
             set_brief: Callable[[str], None], capture_block: Callable[[str], Awaitable[str | None]], load_pack: Callable[[str], dict | None], log: Callable[[dict], None] | None = None,
             app: web.Application | None = None) -> None:
    global _LOG
    if log:
        _LOG = log

    async def get(_req):
        mode, err = await _mode()
        return web.json_response(view(mode, err))

    async def post(req):
        b = await body(req)
        want = str(b.get("mode") or ("conversation" if b.get("on") is True else "idle"))   # {"mode": idle|recording|conversation} or the old {"on": bool}
        if want not in MODES:
            return web.json_response({"ok": False, "error": f"mode must be one of {', '.join(MODES)}"}, status=400)
        who = {"ip": req.remote, "ua": (req.headers.get("User-Agent") or "")[:50], "ref": (req.headers.get("Referer") or "")[-40:]}
        _LOG({"ev": "voice_talk", "want": want, "venue": str(b.get("venue") or ""), **who})
        if want in CAPTURING:
            venue = str(b.get("venue") or "")
            why = await capture_block("talk to Eagle")
            if why:
                STATE["refused"] = why
                return web.json_response({**view("idle", ""), "ok": False, "state": "refused", "refused": why, "error": why}, status=409)
            pack = load_pack(venue) if venue else None
            if venue and not pack:
                return web.json_response({"ok": False, "error": f"no prep pack for {venue}"}, status=404)
            STATE.update(refused="", forced="", venue=venue, since=time.time())
            if pack and STATE["prev_mode"] is None:
                STATE["prev_mode"] = get_mode()
                set_brief(pack_brief(pack, venue)); set_mode("practice")
            mode, err = await _mode("POST", want)
            if err or mode != want:
                return web.json_response({**view(mode, err or f"the switch did not read back {want}"), "ok": False}, status=502)
            return web.json_response(view(mode, ""))
        STATE["refused"] = ""
        mode, err = await _mode("POST", "idle")
        if STATE["prev_mode"] is not None and get_mode() == "practice":
            set_mode(STATE["prev_mode"] or "copilot")
        STATE["prev_mode"] = None
        return web.json_response(view(mode, err), status=502 if err or mode != "idle" else 200)

    for pre in ("", "/api/vizier"):
        r.add_get(pre + "/voice/talk", get)
        r.add_post(pre + "/voice/talk", post)

    _CTX.update(get_mode=get_mode, set_mode=set_mode, capture_block=capture_block)

    if app is not None and not os.environ.get("PYTEST_CURRENT_TEST"):
        async def start(_app):
            async def loop():
                while True:
                    await asyncio.sleep(30)
                    try:
                        await tick_once()
                    except Exception:   # noqa: BLE001 - the policy tick must never die
                        pass
            global _TICK
            _TICK = asyncio.get_running_loop().create_task(loop())
        app.on_startup.append(start)
