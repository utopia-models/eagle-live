"""PRACTICE: a mock AI interviewer (Yoodli / Final Round AI shape: the question, your answer out loud, a score card).

(GET /prep, /prep/<venue>: in eagle_live.py; the packs are server/prep/<venue>.json)
POST /practice/start {venue,n}   starts a run (mode -> practice); refused during a calendar event titled "AI interview..."
GET /practice/tts?text=          the question spoken (Kokoro, Voice v3); 404 when it is not on this box (the page then speaks it itself)
POST /practice/<id>/answer?q=    the answer's audio (browser mic, that answer only) -> speech-to-text -> a score card
GET /calls/practice              the runs, written to DATA/practice/<id>.json (GET /calls/practice/<id> reads one)
GET /practice/providers          which calendar and speech-to-text this Eagle Live uses, and whether they are ready
The policy: capture (this, /calls/start, /calls/transcript) refuses while a calendar event titled "AI interview..." (or one whose title or description bars AI, ask 9452) is on; practice
happens before an interview, never during. The calendar and the speech-to-text are providers (providers.py): EAGLE_LIVE_CALENDAR
(none by default; an ICS feed, a JSON file, a command or a connector pack) and EAGLE_LIVE_STT (bundled faster-whisper by default, or BYOK).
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

import mock_llm
import mock_report
import providers
from prepgen import stamp

HERE = Path(__file__).resolve().parent
DATA: Path = Path.home() / ".eagle-live"
LOG = lambda m: print(f"[practice] {m}", file=sys.stderr, flush=True)   # noqa: E731
EVENT_RE = re.compile(r"^\s*ai[\s-]+interview", re.I)
# "next interview" on the Prep home: any interview or phone screen on the calendar (the capture policy above stays AI-only)
NEXT_RE = re.compile(r"interview|phone[\s-]+screen|screening call", re.I)


def setup(data: Path) -> None:
    global DATA
    DATA = data


def prep_dirs() -> list[Path]:
    """DATA/prep (EAGLE_LIVE_PREP_DIR) wins over the packs shipped in server/prep."""
    return [Path(os.environ.get("EAGLE_LIVE_PREP_DIR") or DATA / "prep"), HERE / "prep"]


VENUE_RE = r"[a-z0-9][a-z0-9_-]{0,40}"


def venue_of(name) -> str:
    """A pack file stem or a requested name -> its venue slug ("Innovative Solutions" -> "innovative-solutions"); "" when nothing is left.
    UTO-14072: GET /prep listed packs by raw file name and GET /prep/<venue> refused those names with "bad venue"; both now use this slug."""
    s = re.sub(r"[^a-z0-9_-]+", "-", str(name or "").lower()).strip("-_")[:41].strip("-_")
    return s if re.fullmatch(VENUE_RE, s) else ""


def pack_files(dirs) -> dict[str, list[Path]]:
    """venue slug -> its pack files, the first directory first (a file in DATA/prep wins over a shipped one). Only these files are ever opened."""
    out: dict[str, list[Path]] = {}
    for d in dirs:
        for f in sorted(d.glob("*.json")) if d.is_dir() else []:
            v = venue_of(f.stem)
            if v:
                out.setdefault(v, []).append(f)
    return out


def shipped_dir() -> Path:
    return Path(os.environ.get("EAGLE_LIVE_SHIPPED_PREP") or HERE / "prep")


_REFUSED: set = set()


def read_pack(f: Path) -> dict | None:
    """One pack file, or None. Packs shipped in the repo are reviewed and tested in CI; any other pack (the user's prep folder) is served
    only with the generator's stamp (prepgen/stamp.py). A hand-written or hand-edited file is refused and logged (UTO-23051)."""
    try:
        p = json.loads(f.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(p, dict):
        return None
    try:
        shipped = f.resolve().parent == shipped_dir().resolve()
    except OSError:
        shipped = False
    if not shipped and (why := stamp.problem(p)):
        key = (str(f), why)
        if key not in _REFUSED:
            _REFUSED.add(key)
            LOG(f"REFUSED pack {f}: {why}; packs load only from the generator (POST /prep/generate)")
        return None
    return p


def load_pack(venue: str) -> dict | None:
    for f in pack_files(prep_dirs()).get(venue_of(venue), []):
        p = read_pack(f)
        if p and isinstance(p.get("questions"), list):
            return p
    return None


# ---------- policy: never capture during an "AI interview" event ----------

_CAL: dict = {"t": 0.0, "events": None, "err": "", "ok_t": 0.0}


def _cal_cmd() -> list[str] | None:
    """The calendar command, when the calendar is one (EAGLE_LIVE_CAL_CMD or EAGLE_LIVE_CALENDAR=cmd:...)."""
    s = _cal_spec()
    return shlex.split(s[1]) if s and s[0] == "cmd" else None


def _cal_spec() -> tuple[str, str] | None:
    try:
        return providers.calendar_spec()
    except ValueError as e:
        LOG(str(e))
        return ("invalid", str(e))


def _cal_on() -> bool:
    """A calendar source is configured (none by default: a standalone Eagle Live has no calendar until the user adds one)."""
    return _cal_spec() is not None


async def _read_events(before_h: int = 12, after_h: int = 12) -> list[dict]:
    s = _cal_spec()
    if s and s[0] == "invalid":
        raise RuntimeError(s[1])
    now = dt.datetime.now(dt.timezone.utc)
    return await providers.read_calendar(now - dt.timedelta(hours=before_h), now + dt.timedelta(hours=after_h), wrap=_full_speed)


def _parse(s) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def bars_ai_event(e: dict) -> bool:
    """An "AI interview..." title, or an event whose own title or description bars AI ("no AI", "AI tools are not allowed",
    ask 9452: "when there's like an interview that says like no AI, then like Eagle Live acts in a different way")."""
    import callpolicy
    summ = str(e.get("summary") or "")
    return bool(EVENT_RE.match(summ) or callpolicy.NO_AI_RE.search(f"{summ}\n{e.get('description') or ''}"))


def match_interview(events: list[dict], now: dt.datetime) -> dict | None:
    for e in events or []:
        if e.get("all_day") or e.get("status") == "cancelled" or not bars_ai_event(e):
            continue
        s, en = _parse(e.get("start")), _parse(e.get("end"))
        if s and en and s <= now < en:
            return e
    return None


def next_interview(events: list[dict], now: dt.datetime, venues: dict[str, str]) -> dict | None:
    """The soonest interview or phone-screen event that has not ended; venue = the pack for the company the summary names (pack id or title, longest match; else None)."""
    best = None
    for e in events or []:
        if e.get("all_day") or e.get("status") == "cancelled" or not NEXT_RE.search(str(e.get("summary") or "")):
            continue
        s, en = _parse(e.get("start")), _parse(e.get("end"))
        if not s or not en or en <= now or (best and s >= best[0]):
            continue
        best = (s, en, e)
    if not best:
        return None
    s, en, e = best
    summ = str(e.get("summary") or "")
    norm = lambda t: " " + re.sub(r"[^a-z0-9]+", " ", t.lower()).strip() + " "
    low = norm(summ)
    hits = [(len(k), v) for v, title in venues.items() for k in (norm(v), norm(title), norm(title.split()[0])) if k.strip() and k in low]
    venue = max(hits)[1] if hits else None
    return {"summary": summ, "start": s.isoformat(), "end": en.isoformat(), "venue": venue,
            "minutes_until": max(0, int((s - now).total_seconds() // 60)), "live": s <= now}


def _requests_file() -> Path:
    return DATA / "prep-requests.jsonl"


def _requested(summary: str, start: str) -> bool:
    try:
        return any(json.loads(l).get("key") == f"{summary}|{start}" for l in _requests_file().read_text().splitlines() if l.strip())
    except (OSError, ValueError):
        return False


async def prep_request(req):
    """POST /prep/request {summary,start}: the phone's "no pack for this event" card files the request (one line per event in DATA/prep-requests.jsonl,
    printed to the Eagle Live log) so the pack builder (EAGLE_LIVE_PREP_BUILDER, default Agent Eagle) builds it. Idempotent per event."""
    try:
        b = await req.json()
    except Exception:   # noqa: BLE001
        b = {}
    summary, start = str(b.get("summary") or "").strip()[:200], str(b.get("start") or "").strip()[:40]
    if not summary or not _parse(start):
        return _j({"ok": False, "error": "summary and a start time are required"}, 400)
    if _requested(summary, start):
        return _j({"ok": True, "filed": False, "requested": True})
    row = {"key": f"{summary}|{start}", "summary": summary, "start": start, "end": str(b.get("end") or "")[:40],
           "filed_at": dt.datetime.now(dt.timezone.utc).isoformat(), "for": os.environ.get("EAGLE_LIVE_PREP_BUILDER") or "eagle"}
    f = _requests_file(); f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a") as fh:
        fh.write(json.dumps(row) + "\n")
    print(f"eagle-live: prep pack requested for {summary!r} at {start} (queue: {f})", flush=True)
    return _j({"ok": True, "filed": True, "requested": True})


async def prep_next(_req):
    """GET /prep/next: {next: {summary,start,end,venue,minutes_until,live}|null, calendar: ok|unreadable, error?}. Never a guess: an unreadable
    calendar says so, and no event on it is next=null (the app shows an honest empty state)."""
    why = await capture_block("prep") if _cal_on() else None
    if why:
        return _j({"ok": False, "error": why, "refused": True}, 409)
    venues = {}
    for v in pack_files(prep_dirs()):
        pk = load_pack(v)
        if pk:
            venues[v] = str(pk.get("title") or v)
    try:
        ev = await _read_events(1, 24 * 7) if _cal_on() else None
    except Exception as e:   # noqa: BLE001
        return _j({"ok": True, "next": None, "calendar": "unreadable", "error": f"{type(e).__name__}: {e}"[:200]})
    if ev is None:
        return _j({"ok": True, "next": None, "calendar": "unreadable", "error": "no calendar source on this Eagle Live"})
    n = next_interview(ev, dt.datetime.now(dt.timezone.utc), venues)
    if n and not n["venue"]:
        n["requested"] = _requested(n["summary"], n["start"])
    return _j({"ok": True, "next": n, "calendar": "ok"})


_BG: set = set()


async def _refresh_cal() -> None:
    _CAL["busy"] = True
    now = time.time()
    try:
        _CAL.update(events=await _read_events(), err="", ok_t=now)
    except Exception as e:   # noqa: BLE001
        _CAL["err"] = f"{type(e).__name__}: {e}"[:200]
        if now - _CAL.get("ok_t", 0) > 900:   # no good read in 15 min: unknown calendar = no capture
            _CAL["events"] = None
    finally:
        _CAL["t"] = time.time()
        _CAL["busy"] = False


async def capture_block(what: str = "capture") -> str | None:
    """None = allowed. Else the reason; a log line is written. Calendar unreadable = refused (never capture on a guess)."""
    if not _cal_on():
        return None
    now = time.time()
    if _CAL["events"] is None and not _CAL.get("ok_t"):   # nothing read yet (the startup preload normally has): wait for the first read
        await _refresh_cal()
    elif now - _CAL["t"] > 60:   # stale-while-revalidate: the answer path never waits on a slow calendar call
        if not _CAL.get("busy"):
            t = asyncio.get_event_loop().create_task(_refresh_cal())
            _BG.add(t)
            t.add_done_callback(_BG.discard)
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


# STT / TTS: STT is a provider (providers.py); TTS runs as a subprocess in a venv that has Kokoro (module-level so tests swap them)
def _full_speed(*cmd: str, wait: bool = False) -> list[str]:
    """Run at Nice=0 in its own transient unit: the display service is Nice=10, and on this loaded box a niced Kokoro/whisper takes
    minutes (a 5 s clip was 20 s+). FLEET_NOTIFY=off: a worker dying is not a board issue."""
    if not Path("/usr/bin/systemd-run").exists() or os.environ.get("EAGLE_LIVE_NO_SYSTEMD_RUN"):
        return list(cmd)
    return ["systemd-run", "--user", "--quiet", "--collect", "--wait" if wait else "--pipe", "-p", "Nice=0", "-E", "FLEET_NOTIFY=off", *cmd]


def _py(env: str, *cands: str) -> str | None:
    for c in (os.environ.get(env), *cands):
        if c and Path(c).expanduser().exists():
            return str(Path(c).expanduser())
    return None


_STT: dict = {}


def stt_provider():
    """The configured speech-to-text provider (EAGLE_LIVE_STT), one per kind so a local worker stays loaded."""
    k = providers.stt_kind()
    if k not in _STT:
        _STT[k] = providers.make_stt(lambda: DATA, _full_speed)
    return _STT[k]


async def stt(audio: Path) -> dict:
    return await stt_provider().run(audio, audio.suffix == ".pcm")


async def providers_get(_req):
    """GET /practice/providers: {calendar, stt, stt_ready}; no secret, no path."""
    p = stt_provider()
    return _j({"ok": True, "calendar": providers.calendar_kind(), "stt": p.name, "stt_ready": p.ready()})


def all_pack_questions() -> list[str]:
    out = []
    for v in pack_files(prep_dirs()):
        p = load_pack(v)
        out += [q["q"] for q in (p or {}).get("questions", []) if q.get("q")]
    return list(dict.fromkeys(out))


def tts_path(text: str) -> Path:
    return runs_dir() / "tts" / (hashlib.sha256(text.encode()).hexdigest()[:20] + ".wav")


async def warm_tts() -> int:
    """Generate every pack question's audio that is not cached yet, in one Kokoro process. Nothing is generated while he practices."""
    py = _py("EAGLE_LIVE_TTS_PY", "/opt/voice-v3/venv/bin/python")
    todo = [q for q in all_pack_questions() if not tts_path(q).exists()]
    if not py or not todo:
        return 0
    (runs_dir() / "tts").mkdir(parents=True, exist_ok=True)
    jf = runs_dir() / "tts" / "warm-jobs.json"
    jf.write_text(json.dumps([[str(tts_path(q)), q] for q in todo]))
    p = await asyncio.create_subprocess_exec(*_full_speed(py, str(HERE / "practice_tts.py"), "--batch", str(jf), wait=True),
                                             stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    await p.wait()
    LOG(f"tts warmed: {sum(1 for q in todo if tts_path(q).exists())}/{len(todo)} clips")
    return len(todo)


# ---------- handlers ----------

MOCK_QUESTIONS = {5: 3, 10: 5, 20: 8}   # session length (min) -> questions: 30-90 s answers plus up to two follow-ups each
MAX_FOLLOWUPS = 2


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
    mock = bool(b.get("mock"))
    if mock:   # the mock room: chosen length (5/10/20 min), optional themes (a re-drill), a mode label
        themes = {str(t) for t in (b.get("themes") or [])}
        if themes:
            qs = [q for q in qs if q.get("theme") in themes] or qs
        n = b.get("n") or MOCK_QUESTIONS.get(int(b.get("minutes") or 10) if str(b.get("minutes") or 10).isdigit() else 10, 5)
        if themes and not b.get("n"):
            n = 3
    else:
        n = b.get("n")
    if isinstance(n, int) and not isinstance(n, bool) and 0 < n < len(qs):
        qs = qs[:n]
    stories = {s["id"]: s for s in pack.get("stories", []) if isinstance(s, dict) and s.get("id")}
    r = {"id": time.strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:4], "venue": venue, "started_at": time.time(), "questions": qs,
         "stories": stories, "answers": [], "status": "running", "summary": {}}
    if mock:
        r.update(mock=True, mode=str(b.get("mode") or "behavioral")[:30], minutes=b.get("minutes"), themes=sorted({str(t) for t in (b.get("themes") or [])}),
                 turns=[], followups={}, cur=0, asked={"qid": qs[0]["id"], "kind": "question", "text": qs[0]["q"]})
    save_run(r)
    if set_mode:
        set_mode("practice")
    LOG(f"run {r['id']} started: {venue}, {len(qs)} questions")
    return _j({"ok": True, "id": r["id"], "venue": venue, "questions": [{k: q.get(k) for k in ("id", "q", "story", "source", "theme") if k != "theme" or mock}
                                                                       for q in qs], **({"mock": True, "asked": r["asked"]} if mock else {})})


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
    if r.get("mock"):
        return await _mock_answer(r, q, req)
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


async def _mock_answer(r: dict, q: dict, req) -> web.Response:
    """The mock room's turn: transcribe, record the turn, then ask for a follow-up (max 2 per question) or move on. No score is returned
    (the interviewer never reveals standing); scoring happens once, after the last question."""
    rid = r["id"]
    asked = r.get("asked") or {}
    if r.get("status") != "running" or asked.get("qid") != q["id"]:
        return _j({"ok": False, "error": "that question is not the one being asked"}, 409)
    ctype = req.headers.get("Content-Type", "")
    raw = await req.read()
    if ctype.startswith("application/json"):
        try:
            b = json.loads(raw or b"{}")
        except ValueError:
            b = {}
        res = {"text": str(b.get("text") or ""), "duration": float(b.get("duration_s") or 0)}
    else:
        if not raw:
            return _j({"ok": False, "error": "empty audio"}, 400)
        ad = runs_dir() / rid
        ad.mkdir(parents=True, exist_ok=True)
        pcm = "pcm" in ctype   # raw 16 kHz s16le mono (the mock room's recorder)
        audio = ad / f"{q['id']}.{len(r.get('turns', []))}{'.pcm' if pcm else '.wav' if 'wav' in ctype else '.webm'}"
        audio.write_bytes(raw[: len(raw) // 2 * 2] if pcm else raw)
        try:
            res = await stt(audio)
            if pcm:   # the recorder's own count of speech seconds (trailing silence trimmed); else the byte length
                try:
                    res["duration"] = float(req.headers.get("X-Duration") or 0) or len(raw) / 2 / 16000
                except ValueError:
                    res["duration"] = len(raw) / 2 / 16000
        except Exception as e:   # noqa: BLE001
            LOG(f"stt error: {e}")
            return _j({"ok": False, "error": str(e)[:300]}, 502)
    lock = _RUN_LOCK.setdefault(rid, asyncio.Lock())
    async with lock:
        r = load_run(rid)
        story = r["stories"].get(q.get("story"))
        text = res["text"].strip()
        delivery = score_answer(q, story, text, res["duration"])
        r["turns"].append({"qid": q["id"], "kind": asked["kind"], "asked": asked["text"], "answer": text, "seconds": round(float(res["duration"]), 1),
                           "t": round(time.time() - r["started_at"], 1), "delivery": {k: delivery[k] for k in ("words", "wpm", "fillers", "length_s")}})
        nfu = r["followups"].get(q["id"], 0)
        move, via = {"action": "MOVE_ON", "text": ""}, "limit"
        if text and nfu < MAX_FOLLOWUPS:
            thread = []
            for t in r["turns"]:
                if t["qid"] == q["id"]:
                    thread += [{"role": "interviewer", "text": t["asked"]}, {"role": "candidate", "text": t["answer"]}]
            try:
                move, via = await mock_llm.decide_followup(q, story, thread), "model"
                r.pop("llm_error", None)
            except mock_llm.LLMUnavailable as e:
                LOG(f"follow-up model unavailable: {e}")
                r["llm_error"] = str(e)[:200]
                move, via = mock_llm.rules_followup(text), "rules"
        r["turns"][-1].update(next=move["action"], via=via)
        out: dict = {"ok": True, "transcript": text, "via": via}
        if move["action"] != "MOVE_ON":
            r["followups"][q["id"]] = nfu + 1
            r["asked"] = {"qid": q["id"], "kind": "followup", "text": move["text"]}
            out.update(next="followup", followup_text=move["text"])
        else:
            out.update(_advance(r))
        save_run(r)
    if r.get("status") == "done":
        _kick_report(rid)
    return _j(out)


def _advance(r: dict) -> dict:
    """Move to the next question (or finish). Returns the response fields."""
    r["cur"] = r.get("cur", 0) + 1
    if r["cur"] < len(r["questions"]):
        nq = r["questions"][r["cur"]]
        r["asked"] = {"qid": nq["id"], "kind": "question", "text": nq["q"]}
        return {"next": "question", "question": {"id": nq["id"], "q": nq["q"], "theme": nq.get("theme")}}
    r.update(status="done", finished_at=time.time(), asked=None)
    return {"next": "done"}


async def mock_skip(req):
    lock = _RUN_LOCK.setdefault(req.match_info["id"], asyncio.Lock())
    async with lock:
        r = load_run(req.match_info["id"])
        if not r or not r.get("mock") or r.get("status") != "running":
            return _j({"ok": False, "error": "no running mock"}, 404)
        qid = (r.get("asked") or {}).get("qid")
        r.setdefault("skipped", []).append(qid)
        out = _advance(r)
        save_run(r)
    if r.get("status") == "done":
        _kick_report(r["id"])
    return _j({"ok": True, **out})


async def mock_end(req):
    lock = _RUN_LOCK.setdefault(req.match_info["id"], asyncio.Lock())
    async with lock:
        r = load_run(req.match_info["id"])
        if not r or not r.get("mock"):
            return _j({"ok": False, "error": "no such mock"}, 404)
        if r["status"] == "running":
            r.update(status="done", finished_at=time.time(), asked=None, ended_early=True)
            save_run(r)
            _kick_report(r["id"])
    return _j({"ok": True, "next": "done"})


_REPORTING: set = set()


def _kick_report(rid: str, force: bool = False) -> None:
    """Score the finished mock ONCE, in the background (a model call takes a while); GET /practice/<id>/report reads it."""
    if rid in _REPORTING:
        return
    r = load_run(rid)
    if not r or not r.get("mock") or (r.get("report") and not force):
        return
    _REPORTING.add(rid)

    async def go():
        try:
            rep = await mock_report.build(load_run(rid))
            async with _RUN_LOCK.setdefault(rid, asyncio.Lock()):
                r2 = load_run(rid)
                r2["report"] = rep
                save_run(r2)
            LOG(f"report {rid}: {'scored ' + rep['verdict'] if rep.get('scored') else rep.get('error')}")
        finally:
            _REPORTING.discard(rid)
    t = asyncio.get_event_loop().create_task(go())
    _TASKS.add(t)
    t.add_done_callback(_TASKS.discard)


async def mock_report_get(req):
    """GET /practice/<id>/report[?retry=1]: the debrief: {ready, report}. Pending while the model works; an unreachable model is a ready report
    that says so (delivery numbers still there, no scores)."""
    r = load_run(req.match_info["id"])
    if not r or not r.get("mock"):
        return _j({"ok": False, "error": "no such mock"}, 404)
    if r.get("status") != "done":
        return _j({"ok": True, "ready": False, "running": True})
    if req.query.get("retry") == "1" and r.get("report", {}).get("error"):
        _kick_report(r["id"], True)
        return _j({"ok": True, "ready": False}, 202)
    if not r.get("report"):
        _kick_report(r["id"])
        return _j({"ok": True, "ready": False}, 202)
    rep = r["report"]
    turns = [{"qid": t["qid"], "kind": t["kind"], "asked": t["asked"], "answer": t["answer"], "seconds": t["seconds"], "t": t.get("t")} for t in r.get("turns", [])]
    return _j({"ok": True, "ready": True, "report": rep, "id": r["id"], "venue": r["venue"], "turns": turns,
               "questions": [{"id": q["id"], "q": q["q"], "theme": q.get("theme")} for q in r["questions"]], "audio": False})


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


_CHUNKS: dict = {}


async def practice_chunk(req):
    """POST /practice/<id>/chunk?q=&n=&last=0|1: raw s16le 16 kHz mono PCM of the answer so far (the page sends ~5 s at a time while
    he talks). Each chunk is transcribed as it lands, so after he stops only the last piece is left (a few seconds)."""
    rid = req.match_info["id"]
    r = load_run(rid)
    q = next((x for x in (r or {}).get("questions", []) if x.get("id") == req.query.get("q")), None)
    if not q:
        return _j({"ok": False, "error": "unknown run or question"}, 404)
    try:
        n = int(req.query.get("n", "0"))
    except ValueError:
        return _j({"ok": False, "error": "n"}, 400)
    if n == 0:
        why = await capture_block("practice answer")
        if why:
            return _j({"ok": False, "error": why, "refused": True}, 409)
    raw = await req.read()
    ad = runs_dir() / rid
    ad.mkdir(parents=True, exist_ok=True)
    f = ad / f"{q['id']}.{n}.pcm"
    f.write_bytes(raw[: len(raw) // 2 * 2])
    st = _CHUNKS.setdefault((rid, q["id"]), {"text": {}, "samples": {}, "last": None})
    if req.query.get("last") == "1":
        st["last"] = n
    t = asyncio.get_event_loop().create_task(_chunk_done(rid, q, n, f, st))
    _TASKS.add(t)
    t.add_done_callback(_TASKS.discard)
    return _j({"ok": True, "pending": True, "n": n}, 202)


async def _chunk_done(rid, q, n, f, st):
    try:
        res = await stt(f)
    except Exception as e:   # noqa: BLE001
        LOG(f"stt error: {e}")
        r = load_run(rid)
        r.setdefault("errors", {})[q["id"]] = str(e)[:300]
        save_run(r)
        return
    st["text"][n], st["samples"][n] = res["text"], res["duration"]
    if st["last"] is not None and all(i in st["text"] for i in range(st["last"] + 1)):
        _CHUNKS.pop((rid, q["id"]), None)
        await _finish(rid, q, None, {"text": " ".join(st["text"][i] for i in range(st["last"] + 1) if st["text"][i]).strip(),
                                      "duration": round(sum(st["samples"].values()), 2)}, quiet=True)


async def practice_tts(req):
    text = (req.query.get("text") or "").strip()[:600]
    f = tts_path(text)
    if not text or not f.exists():   # never generated live: the page speaks it with the browser's voice
        return _j({"ok": False, "error": "not pre-generated"}, 404)
    return web.FileResponse(f, headers={"Cache-Control": "max-age=86400"})


async def runs_list(_):
    d = runs_dir()
    out = []
    for f in sorted(d.glob("*.json"), reverse=True)[:50] if d.is_dir() else []:
        r = load_run(f.stem)
        if r:
            row = {"id": r["id"], "venue": r["venue"], "status": r["status"], "summary": r.get("summary", {})}
            if r.get("mock"):
                rep = r.get("report") or {}
                row.update(mock=True, started_at=r.get("started_at"), verdict=rep.get("verdict"), scored=bool(rep.get("scored")),
                           scores={k: c["score"] for k, c in (rep.get("criteria") or {}).items()})
            out.append(row)
    return _j({"ok": True, "runs": out})


async def run_get(req):
    r = load_run(req.match_info["id"])
    return _j({"ok": True, **r}) if r else _j({"ok": False, "error": "no such run"}, 404)


def register(r: web.UrlDispatcher, set_mode=None, app: web.Application | None = None) -> None:
    async def start(req):
        return await practice_start(req, set_mode)
    for pre in ("", "/api/eagle-live"):   # the phone reaches Eagle Live under /api/eagle-live
        r.add_post(pre + "/prep/request", prep_request)
        r.add_post(pre + "/practice/start", start)
        r.add_post(pre + "/practice/{id}/answer", practice_answer)
        r.add_post(pre + "/practice/{id}/chunk", practice_chunk)
        r.add_post(pre + "/practice/{id}/skip", mock_skip)
        r.add_post(pre + "/practice/{id}/end", mock_end)
        r.add_get(pre + "/practice/{id}/report", mock_report_get)
        r.add_get(pre + "/practice/tts", practice_tts)
        r.add_get(pre + "/calls/practice", runs_list)
        r.add_get(pre + "/practice/providers", providers_get)
    if app is not None and not os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("EAGLE_LIVE_PRACTICE_PRELOAD", "1") == "1":
        async def preload(_app):
            async def go():
                try:
                    await _refresh_cal()   # prime the calendar read so no answer waits on it
                    await warm_tts()
                    await stt_provider().warm()
                except Exception as e:   # noqa: BLE001
                    LOG(f"preload: {e}")
            asyncio.get_event_loop().create_task(go())
        app.on_startup.append(preload)
