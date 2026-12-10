"""Providers: where practice reads the calendar and how it turns speech into text. Nothing here names a host, a user or a fleet.

Calendar (VIZIER_CALENDAR), used by the capture policy ("never capture during an 'AI interview' event") and GET /prep/next:
  (unset) | none | off     no calendar: the policy has nothing to refuse on, /prep/next says "no calendar source"
  ics:<path or https URL>   an iCalendar feed (Google Calendar's "secret address in iCal format", Outlook's published ICS, a file)
  json:<path>               a JSON list of events [{summary, start, end, all_day?, status?}]
  cmd:<command>             a command that prints that JSON list; {start} and {end} are replaced with ISO times
  module:<file.py>          a connector pack: a Python file with events(start, end) -> list[dict] (sync or async)
A bare value is read by its shape: http(s)://... or *.ics = ics, *.json = json, *.py = module.
VIZIER_CAL_EVENTS_FILE (json) and VIZIER_CAL_CMD (cmd; "off" = none) still work and win over VIZIER_CALENDAR.

Speech to text (VIZIER_STT):
  local (default)   faster-whisper on this machine, bundled: `scripts/setup-stt.sh` installs server/requirements-stt.txt into
                    $VIZIER_DATA/stt-venv. The interpreter is VIZIER_STT_PY, else this server's own Python when it has
                    faster_whisper, else $VIZIER_DATA/stt-venv. VIZIER_STT_MODEL (default base.en), VIZIER_STT_THREADS (4).
  openai            bring your own key: any OpenAI-compatible /audio/transcriptions endpoint (OpenAI, Groq, a local server).
                    VIZIER_STT_API_KEY (else OPENAI_API_KEY), VIZIER_STT_URL, VIZIER_STT_MODEL (default whisper-1).
  off               no transcription: typed answers still score, audio answers get a clear error.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import importlib.util
import inspect
import io
import json
import os
import re
import shlex
import sys
import wave
from pathlib import Path
from typing import Callable

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- calendar


def calendar_spec() -> tuple[str, str] | None:
    """(kind, target) for the configured calendar, or None when there is none."""
    f = os.environ.get("VIZIER_CAL_EVENTS_FILE")
    if f:
        return ("json", f)
    c = os.environ.get("VIZIER_CAL_CMD")
    if c is not None:
        return ("cmd", c.strip()) if c.strip() and c.strip() != "off" else None
    v = (os.environ.get("VIZIER_CALENDAR") or "").strip()
    if not v or v.lower() in ("none", "off"):
        return None
    m = re.match(r"^(ics|json|cmd|module):(.*)$", v, re.S)
    if m:
        kind, target = m.group(1), m.group(2).strip()
        if kind == "ics" and target.startswith("//"):   # "ics://..." is not a scheme; never guess
            target = "https:" + target
        return (kind, target) if target else None
    low = v.lower().split("?")[0]
    if re.match(r"^(https?|webcal)://", v, re.I) or low.endswith(".ics"):
        return ("ics", v)
    if low.endswith(".json"):
        return ("json", v)
    if low.endswith(".py"):
        return ("module", v)
    raise ValueError(f"VIZIER_CALENDAR={v!r}: use ics:, json:, cmd: or module:")


def calendar_kind() -> str:
    try:
        s = calendar_spec()
    except ValueError:
        return "invalid"
    return s[0] if s else "none"


def _fmt(cmd: list[str], start: dt.datetime, end: dt.datetime) -> list[str]:
    return [a.replace("{start}", start.isoformat()).replace("{end}", end.isoformat()) for a in cmd]


async def read_calendar(start: dt.datetime, end: dt.datetime, wrap: Callable[..., list[str]] = lambda *c: list(c)) -> list[dict]:
    """The events between start and end from the configured calendar ([] when none). Raises when the source cannot be read."""
    s = calendar_spec()
    if not s:
        return []
    kind, target = s
    if kind == "json":
        return json.loads(Path(target).expanduser().read_text())
    if kind == "cmd":
        p = await asyncio.create_subprocess_exec(*wrap(*_fmt(shlex.split(target), start, end)), stdout=asyncio.subprocess.PIPE,
                                                 stderr=asyncio.subprocess.DEVNULL)
        out, _ = await asyncio.wait_for(p.communicate(), 60)
        if p.returncode != 0:
            raise RuntimeError(f"calendar command exit {p.returncode}")
        return json.loads(out)
    if kind == "module":
        fn = _load_pack(target)
        r = fn(start, end)
        if inspect.isawaitable(r):
            r = await r
        return list(r or [])
    # ics
    if re.match(r"^(https?|webcal)://", target, re.I):
        import aiohttp
        url = re.sub(r"^webcal://", "https://", target, flags=re.I)
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as ses:
            async with ses.get(url) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"calendar feed HTTP {resp.status}")
                text = await resp.text()
    else:
        text = Path(target).expanduser().read_text()
    return [e for e in parse_ics(text) if _overlaps(e, start, end)]


_PACKS: dict = {}


def _load_pack(path: str) -> Callable:
    p = Path(path).expanduser().resolve()
    key = (str(p), p.stat().st_mtime)
    if key not in _PACKS:
        spec = importlib.util.spec_from_file_location(f"vizier_pack_{abs(hash(str(p)))}", p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if not callable(getattr(mod, "events", None)):
            raise RuntimeError(f"connector pack {p.name} has no events(start, end)")
        _PACKS[key] = mod.events
    return _PACKS[key]


def _overlaps(e: dict, start: dt.datetime, end: dt.datetime) -> bool:
    try:
        s, en = _aware(e["start"]), _aware(e["end"])
    except (KeyError, ValueError):
        return False
    return s < end and en > start


def _aware(s: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return t if t.tzinfo else t.astimezone()


def _ics_unescape(s: str) -> str:
    return re.sub(r"\\([\\;,nN])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), s)


def _ics_time(params: dict, value: str) -> tuple[dt.datetime, bool]:
    """(time, all_day). UTC ('Z'), TZID=<IANA zone>, a DATE (all day) or a floating time (this machine's zone)."""
    value = value.strip()
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        d = dt.datetime.strptime(value[:8], "%Y%m%d")
        return d.astimezone(), True
    t = dt.datetime.strptime(value.rstrip("Z")[:15], "%Y%m%dT%H%M%S")
    if value.endswith("Z"):
        return t.replace(tzinfo=dt.timezone.utc), False
    tz = params.get("TZID")
    if tz:
        try:
            from zoneinfo import ZoneInfo
            return t.replace(tzinfo=ZoneInfo(tz.strip('"'))), False
        except Exception:   # noqa: BLE001  (a Windows zone name or an unknown one: read it as local time)
            pass
    return t.astimezone(), False


def parse_ics(text: str) -> list[dict]:
    """VEVENTs as {summary, start, end, all_day, status}. Recurring rules (RRULE) are not expanded: each event counts once."""
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    out, cur, depth = [], None, 0
    for ln in lines:
        if ln == "BEGIN:VEVENT":
            cur, depth = {}, 0
            continue
        if cur is None:
            continue
        if ln.startswith("BEGIN:"):   # a VALARM inside the event
            depth += 1
            continue
        if ln.startswith("END:") and ln != "END:VEVENT":
            depth -= 1
            continue
        if ln == "END:VEVENT":
            ev = _ics_event(cur)
            if ev:
                out.append(ev)
            cur = None
            continue
        if depth or ":" not in ln:
            continue
        head, value = ln.split(":", 1)
        name, *ps = head.split(";")
        params = dict(p.split("=", 1) for p in ps if "=" in p)
        cur.setdefault(name.upper(), (params, value))
    return out


def _ics_event(c: dict) -> dict | None:
    if "DTSTART" not in c:
        return None
    s, all_day = _ics_time(*c["DTSTART"])
    if "DTEND" in c:
        en, _ = _ics_time(*c["DTEND"])
    elif "DURATION" in c:
        en = s + _ics_duration(c["DURATION"][1])
    else:
        en = s + (dt.timedelta(days=1) if all_day else dt.timedelta(0))
    status = c.get("STATUS", ({}, ""))[1].strip().lower()
    return {"summary": _ics_unescape(c.get("SUMMARY", ({}, ""))[1]).strip(), "start": s.isoformat(), "end": en.isoformat(),
            "all_day": all_day, "status": status or "confirmed"}


def _ics_duration(v: str) -> dt.timedelta:
    m = re.fullmatch(r"([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", v.strip())
    if not m:
        return dt.timedelta(0)
    w, d, h, mi, s = (int(x or 0) for x in m.groups()[1:])
    td = dt.timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)
    return -td if m.group(1) == "-" else td


# ---------------------------------------------------------------- speech to text


def stt_kind() -> str:
    return (os.environ.get("VIZIER_STT") or "local").strip().lower() or "local"


def _has_faster_whisper() -> bool:
    try:
        return importlib.util.find_spec("faster_whisper") is not None
    except (ImportError, ValueError):
        return False


def local_stt_python(data: Path) -> str | None:
    """The interpreter that runs practice_stt.py: VIZIER_STT_PY, else this one when it has faster-whisper, else the bundled venv."""
    env = os.environ.get("VIZIER_STT_PY")
    if env:
        p = Path(env).expanduser()
        return str(p) if p.exists() else None
    if _has_faster_whisper():
        return sys.executable
    for c in (data / "stt-venv" / "bin" / "python", data / "stt-venv" / "Scripts" / "python.exe"):
        if c.exists():
            return str(c)
    return None


class LocalWhisper:
    """One long-lived faster-whisper process (the model stays loaded: no per-answer load, and a busy box only costs inference)."""
    name = "local"

    def __init__(self, data: Callable[[], Path], wrap: Callable[..., list[str]]):
        self.data, self.wrap = data, wrap
        self.p = None
        self.lock = asyncio.Lock()

    def ready(self) -> bool:
        return local_stt_python(self.data()) is not None

    async def _spawn(self):
        py = local_stt_python(self.data())
        if not py:
            raise RuntimeError("no local speech-to-text: run scripts/setup-stt.sh, set VIZIER_STT_PY, or VIZIER_STT=openai with a key")
        cmd = [py, str(HERE / "practice_stt.py"), "--serve", "--model", os.environ.get("VIZIER_STT_MODEL") or "base.en",
               "--threads", os.environ.get("VIZIER_STT_THREADS") or "4"]
        self.p = await asyncio.create_subprocess_exec(*self.wrap(*cmd), stdin=asyncio.subprocess.PIPE,
                                                      stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        line = await asyncio.wait_for(self.p.stdout.readline(), 600)   # {"ready": true}; the first run downloads the model
        if not line:
            self.p = None
            raise RuntimeError("stt worker failed to start")

    async def warm(self):
        async with self.lock:
            if self.p is None:
                await self._spawn()

    async def run(self, path: Path, pcm: bool) -> dict:
        async with self.lock:
            if self.p is None or self.p.returncode is not None:
                await self._spawn()
            self.p.stdin.write((json.dumps({"path": str(path), "pcm": pcm}) + "\n").encode())
            await self.p.stdin.drain()
            line = await asyncio.wait_for(self.p.stdout.readline(), 300)
            if not line:
                self.p = None
                raise RuntimeError("stt worker died")
            out = json.loads(line)
            if "error" in out:
                raise RuntimeError("stt failed: " + out["error"])
            return out


def pcm_to_wav(raw: bytes, rate: int = 16000) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(raw)
    return b.getvalue()


class OpenAICompatible:
    """Bring your own key: POST the audio to an OpenAI-compatible /audio/transcriptions endpoint."""
    name = "openai"

    def __init__(self):
        self.lock = asyncio.Lock()

    @staticmethod
    def _key() -> str:
        return os.environ.get("VIZIER_STT_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""

    def ready(self) -> bool:
        return bool(self._key())

    async def warm(self):
        return None

    async def run(self, path: Path, pcm: bool) -> dict:
        import aiohttp
        key = self._key()
        if not key:
            raise RuntimeError("VIZIER_STT=openai needs VIZIER_STT_API_KEY (or OPENAI_API_KEY)")
        raw = path.read_bytes()
        dur = None
        if pcm:
            dur = round(len(raw) / 2 / 16000, 2)
            if len(raw) < 9600:   # under 0.3 s: nothing to hear
                return {"text": "", "duration": dur}
            raw, fname, ctype = pcm_to_wav(raw), path.stem + ".wav", "audio/wav"
        else:
            fname, ctype = path.name, "audio/wav" if path.suffix == ".wav" else "audio/webm"
        form = aiohttp.FormData()
        form.add_field("file", raw, filename=fname, content_type=ctype)
        form.add_field("model", os.environ.get("VIZIER_STT_MODEL") or "whisper-1")
        form.add_field("response_format", "verbose_json")
        url = os.environ.get("VIZIER_STT_URL") or "https://api.openai.com/v1/audio/transcriptions"
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120)) as ses:
            async with ses.post(url, data=form, headers={"Authorization": f"Bearer {key}"}) as resp:
                body = await resp.text()
                if resp.status != 200:
                    raise RuntimeError(f"stt HTTP {resp.status}: {body[:200]}")
        try:
            j = json.loads(body)
        except ValueError:
            j = {"text": body}
        return {"text": str(j.get("text") or "").strip(), "duration": dur if dur is not None else round(float(j.get("duration") or 0), 2)}


class NoStt:
    name = "off"
    lock = asyncio.Lock()

    def ready(self) -> bool:
        return False

    async def warm(self):
        return None

    async def run(self, path: Path, pcm: bool) -> dict:
        raise RuntimeError("speech-to-text is off (VIZIER_STT=off): type the answer, or set VIZIER_STT=local|openai")


def make_stt(data: Callable[[], Path], wrap: Callable[..., list[str]]):
    k = stt_kind()
    if k == "openai":
        return OpenAICompatible()
    if k in ("off", "none"):
        return NoStt()
    return LocalWhisper(data, wrap)



# ---------------------------------------------------------------- users and roles
# Who may approve a speaker script (POST /approve, `X-Vizier-Who`). Vizier names no person and no agent: the approvers are the
# users of this Vizier, read from configuration, first match wins:
#   VIZIER_APPROVERS=<name,name>   an explicit list (a deployment that already sets it keeps working)
#   VIZIER_USERS_FILE=<users.json> the users file, default $VIZIER_DATA/users.json when it exists:
#                                  {"users": [{"name": "dana", "roles": ["owner"]}, {"name": "sam", "roles": ["approver"]}]}
#                                  (or the bare list). A user with role owner, admin or approver may approve.
#   (neither)                      local single-user mode: the one owner, VIZIER_OWNER, else the account running the server.
APPROVER_ROLES = ("owner", "admin", "approver")


def _clean_name(s) -> str:
    return re.sub(r"[^\w.@-]", "", str(s or ""))[:32]


def _names(csv: str) -> list[str]:
    return [n for n in (_clean_name(a.strip()) for a in csv.split(",")) if n]


def users_file(data: Path) -> Path | None:
    f = os.environ.get("VIZIER_USERS_FILE")
    if f:
        return Path(f).expanduser()
    p = Path(data) / "users.json"
    return p if p.exists() else None


def local_owner() -> str:
    o = _clean_name(os.environ.get("VIZIER_OWNER", "").strip())
    if o:
        return o
    try:
        import getpass
        return _clean_name(getpass.getuser()) or "owner"
    except Exception:  # no passwd entry (some containers)
        return "owner"


def users(data: Path) -> tuple[str, list[dict]]:
    """(source, [{name, roles}]): the users of this Vizier. source: env | file | local."""
    env = os.environ.get("VIZIER_APPROVERS")
    if env is not None and env.strip():
        return "env", [{"name": n, "roles": ["approver"]} for n in _names(env)]
    f = users_file(data)
    if f is not None:
        try:
            raw = json.loads(f.read_text())
        except (OSError, ValueError):
            raw = None   # a configured file that cannot be read approves nobody; never fall back to a guessed user
        rows = raw.get("users") if isinstance(raw, dict) else raw
        out = []
        for u in rows if isinstance(rows, list) else []:
            if isinstance(u, str):
                u = {"name": u, "roles": ["approver"]}
            if not isinstance(u, dict) or not _clean_name(u.get("name")):
                continue
            roles = u.get("roles", [u.get("role")] if u.get("role") else [])
            roles = [str(r).strip().lower() for r in (roles if isinstance(roles, list) else [roles]) if str(r).strip()]
            out.append({"name": _clean_name(u.get("name")), "roles": roles})
        return "file", out
    return "local", [{"name": local_owner(), "roles": ["owner"]}]


def approvers(data: Path) -> set[str]:
    """The user names allowed to approve, from users(): any user holding an approver role."""
    return {u["name"] for u in users(data)[1] if any(r in APPROVER_ROLES for r in u["roles"])}
