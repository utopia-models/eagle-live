"""PRACTICE: a mock AI interviewer (Yoodli / Final Round AI shape: the question, your answer out loud, a score card).

(GET /prep, /prep/<venue>: in vizier.py; the packs are server/prep/<venue>.json)
POST /practice/start {venue,n}   starts a run (mode -> practice); refused during a calendar event titled "AI interview..."
GET /practice/tts?text=          the question spoken (Kokoro, Voice v3); 404 when it is not on this box (the page then speaks it itself)
POST /practice/<id>/answer?q=    the answer's audio (browser mic, that answer only) -> faster-whisper -> a score card
GET /calls/practice              the runs, written to DATA/practice/<id>.json (GET /calls/practice/<id> reads one)
The policy: capture (this, /calls/start, /calls/transcript) refuses while a calendar event titled "AI interview..." is on; practice
happens before an interview, never during. The calendar is read with VIZIER_CAL_CMD (JSON events, default fleet_calendar.py events).
"""
from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import os
import re
import shlex
import sys
import time
import uuid
from pathlib import Path

from aiohttp import web

HERE = Path(__file__).resolve().parent
DATA: Path = Path.home() / ".vizier"
LOG = lambda m: print(f"[practice] {m}", file=sys.stderr, flush=True)   # noqa: E731
FLEET_CAL = "/srv/utopia-fleet/lib/_infra/scripts/fleet_calendar.py"
EVENT_RE = re.compile(r"^\s*ai[\s-]+interview", re.I)


def setup(data: Path) -> None:
    global DATA
    DATA = data


def prep_dirs() -> list[Path]:
    """DATA/prep (VIZIER_PREP_DIR) wins over the packs shipped in server/prep."""
    return [Path(os.environ.get("VIZIER_PREP_DIR") or DATA / "prep"), HERE / "prep"]


def load_pack(venue: str) -> dict | None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", venue or ""):
        return None
    for d in prep_dirs():
        try:
            p = json.loads((d / f"{venue}.json").read_text())
        except (OSError, ValueError):
            continue
        if isinstance(p, dict) and isinstance(p.get("questions"), list):
            return p
    return None


# ---------- policy: never capture during an "AI interview" event ----------

_CAL: dict = {"t": 0.0, "events": None, "err": "", "ok_t": 0.0}


def _cal_cmd() -> list[str] | None:
    c = os.environ.get("VIZIER_CAL_CMD")
    if c is not None:
        return shlex.split(c) if c.strip() and c.strip() != "off" else None
    if os.environ.get("PYTEST_CURRENT_TEST") or not Path(FLEET_CAL).exists():
        return None
    return [sys.executable, FLEET_CAL, "events", "{start}", "{end}"]


async def _read_events() -> list[dict]:
    f = os.environ.get("VIZIER_CAL_EVENTS_FILE")   # a fixed list (tests, and the live check's "AI interview: test" event)
    if f:
        return json.loads(Path(f).read_text())
    cmd = _cal_cmd()
    if not cmd:
        return []
    now = dt.datetime.now(dt.timezone.utc)
    cmd = [a.replace("{start}", (now - dt.timedelta(hours=12)).isoformat()).replace("{end}", (now + dt.timedelta(hours=12)).isoformat())
           for a in cmd]
    p = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    out, _ = await asyncio.wait_for(p.communicate(), 60)
    if p.returncode != 0:
        raise RuntimeError(f"calendar command exit {p.returncode}")
    return json.loads(out)


def _parse(s) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def match_interview(events: list[dict], now: dt.datetime) -> dict | None:
    for e in events or []:
        if e.get("all_day") or e.get("status") == "cancelled" or not EVENT_RE.match(str(e.get("summary") or "")):
            continue
        s, en = _parse(e.get("start")), _parse(e.get("end"))
        if s and en and s <= now < en:
            return e
    return None


async def capture_block(what: str = "capture") -> str | None:
    """None = allowed. Else the reason; a log line is written. Calendar unreadable = refused (never capture on a guess)."""
    if not (os.environ.get("VIZIER_CAL_EVENTS_FILE") or _cal_cmd()):
        return None
    now = time.time()
    if _CAL["events"] is None or now - _CAL["t"] > 60:   # the events list covers +-12 h, so a recent read still answers "is one on now"
        try:
            _CAL.update(events=await _read_events(), err="", ok_t=now)
        except Exception as e:   # noqa: BLE001
            _CAL["err"] = f"{type(e).__name__}: {e}"[:200]
            if now - _CAL.get("ok_t", 0) > 900:   # no good read in 15 min: unknown calendar = no capture
                _CAL["events"] = None
        _CAL["t"] = now
    if _CAL["events"] is None:
        msg = f"{what} refused: calendar unreadable ({_CAL['err']})"
        LOG(msg)
        return msg
    e = match_interview(_CAL["events"], dt.datetime.now(dt.timezone.utc))
    if e:
        msg = f"{what} refused: calendar event '{e.get('summary')}' is on until {e.get('end')} (practice happens before, never during)"
        LOG(msg)
        return msg
    return None


# ---------- the score card ----------

FILLER_RE = re.compile(r"\b(um+|uh+|uhm|er|erm|ah|hmm+|you know|i mean|kind of|sort of|basically|literally)\b", re.I)
STAR_RE = {
    "situation": r"\b(when|at kratos|at my job|we had|there was|the problem|was taking|was showing|used to|our team|the team|in my last|currently)\b",
    "task": r"\b(i needed|i had to|my job|my task|the goal|i was asked|i was responsible|needed to|had to|the challenge|my role)\b",
    "action": r"\b(i (built|rebuilt|wrote|traced|changed|designed|added|moved|made|set up|ran|read|checked|fixed|replaced|switched|created|"
              r"tested|reviewed|caught|decided|started|used))\b",
    "result": r"\b(result|now|cut|reduced|dropped|from \d+|to \d+|\d+ ?(ms|milliseconds|seconds|s|%|percent|x)\b|faster|never|true|accurate)",
}


def _tok(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 4}


def score_answer(q: dict, story: dict | None, text: str, duration: float) -> dict:
    words = re.findall(r"[A-Za-z0-9']+", text)
    fl: dict = {}
    for m in FILLER_RE.findall(text):
        k = (m[0] if isinstance(m, tuple) else m).lower()
        fl[k] = fl.get(k, 0) + 1
    star = {k: bool(re.search(p, text, re.I)) for k, p in STAR_RE.items()}
    used = False
    if story:
        keys = _tok(f"{story.get('title','')} {story.get('summary','')}") - {"which", "about", "would", "there", "their", "these"}
        used = len(keys & _tok(text)) >= 3
    d = max(0.0, float(duration or 0))
    verdict = "too short (under 30 s)" if d < 30 else "too long (over 90 s)" if d > 90 else "good (30-90 s)" if d > 60 else "good (30-60 s)"
    return {"question_id": q.get("id"), "q": q.get("q"), "length_s": round(d, 1), "length_verdict": verdict, "words": len(words),
            "wpm": round(len(words) / d * 60) if d >= 1 else 0, "fillers": {"count": sum(fl.values()), "by_word": fl},
            "star": {"present": [k for k, v in star.items() if v], "missing": [k for k, v in star.items() if not v]},
            "story": {"id": (story or {}).get("id"), "title": (story or {}).get("title"), "source": q.get("source"),
                      "used": used, "should_have_used": None if used else (story or {}).get("title")},
            "answer_points": q.get("answer_points", []), "transcript": text}


# ---------- runs ----------

def runs_dir() -> Path:
    return DATA / "practice"


def run_path(rid: str) -> Path | None:
    return runs_dir() / f"{rid}.json" if re.fullmatch(r"[a-z0-9-]{4,40}", rid or "") else None


def save_run(r: dict) -> None:
    runs_dir().mkdir(parents=True, exist_ok=True)
    p = run_path(r["id"])
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(r, indent=1))
    tmp.replace(p)


def load_run(rid: str) -> dict | None:
    p = run_path(rid)
    try:
        return json.loads(p.read_text()) if p else None
    except (OSError, ValueError):
        return None


def summarize(r: dict) -> dict:
    a = r["answers"]
    if not a:
        return {}
    return {"answered": len(a), "of": len(r["questions"]), "avg_length_s": round(sum(x["length_s"] for x in a) / len(a), 1),
            "total_fillers": sum(x["fillers"]["count"] for x in a),
            "star_missing": {k: sum(1 for x in a if k in x["star"]["missing"]) for k in ("situation", "task", "action", "result")},
            "stories_missed": [x["story"]["should_have_used"] for x in a if x["story"]["should_have_used"]]}


# STT / TTS run as subprocesses in the venvs that have them (module-level so tests swap them)
def _py(env: str, *cands: str) -> str | None:
    for c in (os.environ.get(env), *cands):
        if c and Path(c).expanduser().exists():
            return str(Path(c).expanduser())
    return None


async def stt(audio: Path) -> dict:
    py = _py("VIZIER_STT_PY", "~/.cache/eagle-ears-venv/bin/python")
    if not py:
        raise RuntimeError("no faster-whisper venv (VIZIER_STT_PY)")
    p = await asyncio.create_subprocess_exec(py, str(HERE / "practice_stt.py"), str(audio), stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.PIPE)
    out, err = await asyncio.wait_for(p.communicate(), 300)
    if p.returncode != 0:
        raise RuntimeError("stt failed: " + err.decode()[-200:])
    return json.loads(out.decode().strip().splitlines()[-1])


_TTS_LOCK = None


async def tts(text: str) -> Path | None:
    py = _py("VIZIER_TTS_PY", "/opt/voice-v3/venv/bin/python")
    if not py:
        return None
    out = runs_dir() / "tts" / (hashlib.sha256(text.encode()).hexdigest()[:20] + ".wav")
    if out.exists():
        return out
    global _TTS_LOCK
    _TTS_LOCK = _TTS_LOCK or asyncio.Lock()
    async with _TTS_LOCK:
        if out.exists():
            return out
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp.wav")
        p = await asyncio.create_subprocess_exec(py, str(HERE / "practice_tts.py"), str(tmp), text,
                                                 stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        try:
            await asyncio.wait_for(p.wait(), 120)
        except asyncio.TimeoutError:
            p.kill()
            return None
        if p.returncode != 0 or not tmp.exists():
            return None
        tmp.replace(out)
        return out


# ---------- handlers ----------

def _j(d, status=200):
    return web.json_response(d, status=status)


async def practice_start(req, set_mode=None):
    try:
        b = await req.json()
    except ValueError:
        b = {}
    why = await capture_block("practice")
    if why:
        return _j({"ok": False, "error": why, "refused": True}, 409)
    venue = str(b.get("venue") or "").lower()
    pack = load_pack(venue)
    if not pack:
        return _j({"ok": False, "error": "no prep pack for that venue"}, 404)
    qs = pack["questions"]
    n = b.get("n")
    if isinstance(n, int) and not isinstance(n, bool) and 0 < n < len(qs):
        qs = qs[:n]
    stories = {s["id"]: s for s in pack.get("stories", []) if isinstance(s, dict) and s.get("id")}
    r = {"id": time.strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:4], "venue": venue, "started_at": time.time(), "questions": qs,
         "stories": stories, "answers": [], "status": "running", "summary": {}}
    save_run(r)
    if set_mode:
        set_mode("practice")
    LOG(f"run {r['id']} started: {venue}, {len(qs)} questions")
    for q in qs:   # warm the interviewer's voice while Tyler hears the first one
        asyncio.get_event_loop().create_task(tts(q["q"]))
    return _j({"ok": True, "id": r["id"], "venue": venue, "questions": [{k: q.get(k) for k in ("id", "q", "story", "source")} for q in qs]})


async def practice_answer(req):
    rid = req.match_info["id"]
    r = load_run(rid)
    if not r:
        return _j({"ok": False, "error": "no such run"}, 404)
    why = await capture_block("practice answer")
    if why:
        return _j({"ok": False, "error": why, "refused": True}, 409)
    q = next((x for x in r["questions"] if x.get("id") == req.query.get("q")), None)
    if not q:
        return _j({"ok": False, "error": "unknown question id (q=)"}, 400)
    raw = await req.read()
    ctype = req.headers.get("Content-Type", "")
    audio = None
    if ctype.startswith("application/json"):   # a typed/synthetic answer: {"text", "duration_s"}
        try:
            b = json.loads(raw or b"{}")
        except ValueError:
            b = {}
        res = {"text": str(b.get("text") or ""), "duration": float(b.get("duration_s") or 0)}
    else:
        if not raw:
            return _j({"ok": False, "error": "empty audio"}, 400)
        ext = ".wav" if "wav" in ctype else ".webm"
        ad = runs_dir() / r["id"]
        ad.mkdir(parents=True, exist_ok=True)
        audio = ad / f"{q['id']}{ext}"
        audio.write_bytes(raw)
        res = None
    if req.query.get("wait") == "1" or audio is None:
        return await _finish(r["id"], q, audio, res)
    # STT can take minutes on a busy box and the server kills a handler at 75 s: answer 202 now, the card lands in the run
    # (GET /calls/practice/<id>: answers[], or errors[<q>])
    t = asyncio.get_event_loop().create_task(_finish(r["id"], q, audio, None, quiet=True))
    _TASKS.add(t)
    t.add_done_callback(_TASKS.discard)
    return _j({"ok": True, "pending": True, "question_id": q["id"]}, 202)


_TASKS: set = set()
_RUN_LOCK: dict = {}


async def _finish(rid: str, q: dict, audio, res, quiet: bool = False):
    lock = _RUN_LOCK.setdefault(rid, asyncio.Lock())
    try:
        if res is None:
            res = await stt(audio)
    except Exception as e:   # noqa: BLE001
        LOG(f"stt error: {e}")
        async with lock:
            r = load_run(rid)
            r.setdefault("errors", {})[q["id"]] = str(e)[:300]
            save_run(r)
        return None if quiet else _j({"ok": False, "error": str(e)[:300]}, 502)
    async with lock:
        r = load_run(rid)
        card = score_answer(q, r["stories"].get(q.get("story")), res["text"], res["duration"])
        r["answers"] = [a for a in r["answers"] if a["question_id"] != q["id"]] + [card]
        r.get("errors", {}).pop(q["id"], None)
        r["summary"] = summarize(r)
        if len(r["answers"]) >= len(r["questions"]):
            r["status"] = "done"
        save_run(r)
    return None if quiet else _j({"ok": True, "card": card, "status": r["status"], "summary": r["summary"]})


async def practice_tts(req):
    text = (req.query.get("text") or "").strip()[:600]
    if not text:
        return _j({"ok": False, "error": "text required"}, 400)
    f = await tts(text)
    if not f:
        return _j({"ok": False, "error": "no TTS on this box"}, 404)
    return web.FileResponse(f, headers={"Cache-Control": "max-age=86400"})


async def runs_list(_):
    d = runs_dir()
    out = []
    for f in sorted(d.glob("*.json"), reverse=True)[:50] if d.is_dir() else []:
        r = load_run(f.stem)
        if r:
            out.append({"id": r["id"], "venue": r["venue"], "status": r["status"], "summary": r.get("summary", {})})
    return _j({"ok": True, "runs": out})


async def run_get(req):
    r = load_run(req.match_info["id"])
    return _j({"ok": True, **r}) if r else _j({"ok": False, "error": "no such run"}, 404)


def register(r: web.UrlDispatcher, set_mode=None) -> None:
    async def start(req):
        return await practice_start(req, set_mode)
    r.add_post("/practice/start", start)
    r.add_post("/practice/{id}/answer", practice_answer)
    r.add_get("/practice/tts", practice_tts)
    r.add_get("/calls/practice", runs_list)
