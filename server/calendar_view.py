"""The Calendar tab (UTO-13896): the user's own calendar inside Eagle Live, so he never opens a separate calendar app.

GET /calendar (and /api/eagle-live/calendar, the phone's prefix) reads the calendar Eagle Live already knows (EAGLE_LIVE_CALENDAR, or
EAGLE_LIVE_CAL_CMD / EAGLE_LIVE_CAL_EVENTS_FILE; see providers.py) and answers the days ahead, grouped by day in the asker's zone:

  ?days=7          how many days from the start (1..31, default 7)
  ?from=YYYY-MM-DD the first day (default today in the zone)
  ?tz=<IANA zone>  the zone the days and times are in (default EAGLE_LIVE_TZ, else Africa/Cairo)

  {ok, calendar: "ok"|"none"|"unreadable", source: ics|json|cmd|module|none, tz, from, to,
   days: [{date: "YYYY-MM-DD", label: "Thu 11 Dec", today: bool, events: [{summary, start, end, all_day, status, time,
           location?, url?, now: bool}]}], error?}

Read only: nothing here writes an event (one writer owns the calendar). Cancelled events are left out. Never a guess: no source
says calendar "none", a source that fails says "unreadable" with the reason, and both still answer 200 with the empty days so the
tab can say so plainly.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
from typing import Callable

from aiohttp import web

import providers

PASS = ("location", "url", "link", "hangoutLink", "htmlLink", "description")

# UTO-13840 (copied from Granola's "Coming up" rules): focus time, out of office, working location and birthdays are not meetings, and an
# event the user declined is hidden. A join link only counts when it is a video-call address, never the calendar's own page.
NOT_MEETINGS = {"focustime", "outofoffice", "workinglocation", "birthday"}
VIDEO_RE = re.compile(
    r"https?://(?:[\w-]+\.)?(?:meet\.google\.com|zoom\.us|zoomgov\.com|teams\.microsoft\.com|teams\.live\.com|webex\.com|"
    r"whereby\.com|gotomeeting\.com|bluejeans\.com|around\.co|chime\.aws)/[^\s<>\"')\]]+", re.I)


def is_hidden(e: dict) -> bool:
    """A focus-time / out-of-office / working-location / birthday event, or one the user declined (the source may say it as
    eventType, response, self_response or an attendees list with self=true)."""
    if str(e.get("eventType") or e.get("event_type") or "").replace("_", "").lower() in NOT_MEETINGS:
        return True
    mine = [str(e.get(k) or "").lower() for k in ("response", "self_response", "responseStatus")]
    for a in e.get("attendees") or []:
        if isinstance(a, dict) and (a.get("self") or a.get("me")):
            mine.append(str(a.get("responseStatus") or a.get("response") or "").lower())
    return "declined" in mine


def join_url(e: dict) -> str:
    """The video address of an event: join_url, conferenceData video entry point, hangoutLink, a video address in url/link, location or
    description. "" when none resolves (the Join button then does not show)."""
    cands = [e.get("join_url"), e.get("hangoutLink")]
    for p in (e.get("conferenceData") or {}).get("entryPoints") or []:
        if isinstance(p, dict) and p.get("entryPointType") == "video":
            cands.append(p.get("uri"))
    cands += [e.get("url"), e.get("link")]
    for c in cands:
        if isinstance(c, str) and VIDEO_RE.match(c.strip()):
            return c.strip()[:500]
    for k in ("location", "description"):
        m = VIDEO_RE.search(str(e.get(k) or ""))
        if m:
            return m.group(0).rstrip(".,;")[:500]
    return ""


def event_id(e: dict, start_iso: str) -> str:
    """The source's own id, else a stable one from the start and the title (so a Join click finds the same event on the next read)."""
    i = str(e.get("id") or e.get("event_id") or "").strip()
    return i[:200] if i else "ev-" + hashlib.sha1(f"{start_iso}|{e.get('summary') or ''}".encode()).hexdigest()[:16]


def _people(e: dict) -> list[str]:
    out = []
    for a in e.get("attendees") or []:
        n = (a.get("displayName") or a.get("name") or a.get("email") or "") if isinstance(a, dict) else str(a)
        if n and not (isinstance(a, dict) and (a.get("self") or a.get("resource"))):
            out.append(str(n)[:80])
    return out[:20]


def _zone(name: str | None) -> dt.tzinfo:
    name = (name or os.environ.get("EAGLE_LIVE_TZ") or "Africa/Cairo").strip()   # Cairo unless told otherwise (fleet#17412)
    if name:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
        except Exception:   # noqa: BLE001  (an unknown zone: this machine's own)
            pass
    return dt.datetime.now().astimezone().tzinfo


def _zone_name(tz: dt.tzinfo) -> str:
    return getattr(tz, "key", None) or dt.datetime.now(tz).tzname() or "local"


def _when(s, tz: dt.tzinfo) -> dt.datetime | None:
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        try:
            t = dt.datetime.strptime(str(s)[:10], "%Y-%m-%d")
        except ValueError:
            return None
    return (t if t.tzinfo else t.replace(tzinfo=tz)).astimezone(tz)


def _hm(t: dt.datetime) -> str:
    return t.strftime("%H:%M")


def shape(events: list[dict], start_day: dt.date, days: int, tz: dt.tzinfo, now: dt.datetime) -> list[dict]:
    """The events laid out day by day (every day in the range is present, empty or not). An event that spans days shows on each."""
    out = []
    today = now.astimezone(tz).date()
    for i in range(days):
        d = start_day + dt.timedelta(days=i)
        lo = dt.datetime.combine(d, dt.time(0), tz)
        hi = lo + dt.timedelta(days=1)
        row = []
        for e in events or []:
            if str(e.get("status") or "").lower() == "cancelled" or is_hidden(e):
                continue
            s, en = _when(e.get("start"), tz), _when(e.get("end"), tz)
            if s is None:
                continue
            all_day = bool(e.get("all_day")) or (len(str(e.get("start"))) == 10)
            if en is None or en <= s:
                en = s + (dt.timedelta(days=1) if all_day else dt.timedelta(0))
            if all_day:
                s, en = dt.datetime.combine(s.date(), dt.time(0), tz), dt.datetime.combine(en.date(), dt.time(0), tz)
                if en <= s:
                    en = s + dt.timedelta(days=1)
            if not (s < hi and (en > lo or (en == s and lo <= s < hi))):
                continue
            if all_day:
                time = "all day"
            else:
                a = _hm(s) if s >= lo else "…"
                b = _hm(en) if en <= hi else "…"
                time = a if en == s else f"{a}–{b}"
            ev = {"summary": str(e.get("summary") or "(no title)").strip() or "(no title)", "start": s.isoformat(),
                  "end": en.isoformat(), "all_day": all_day, "status": str(e.get("status") or "confirmed"), "time": time,
                  "now": (not all_day) and s <= now < en}
            ev["id"] = event_id(e, ev["start"])
            ev["join_url"] = join_url(e)
            if _people(e):
                ev["attendees"] = _people(e)
            if e.get("calendar"):
                ev["calendar"] = str(e["calendar"])[:80]
            for k in PASS:
                v = e.get(k)
                if isinstance(v, str) and v.strip():
                    ev["url" if k in ("link", "hangoutLink", "htmlLink") else k] = v.strip()[:500]
            row.append(ev)
        row.sort(key=lambda x: (not x["all_day"], x["start"], x["summary"]))
        out.append({"date": d.isoformat(), "label": d.strftime("%a %d %b"), "today": d == today, "events": row})
    return out


async def read_body(q, wrap: Callable[..., list[str]] = lambda *c: list(c)) -> dict:
    """The answer of GET /calendar for the query q (a mapping): the days laid out, or why the calendar is not readable."""
    tz = _zone(q.get("tz"))
    now = dt.datetime.now(dt.timezone.utc)
    try:
        days = max(1, min(31, int(q.get("days") or 7)))
    except ValueError:
        days = 7
    start_day = now.astimezone(tz).date()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", q.get("from") or ""):
        try:
            start_day = dt.date.fromisoformat(q["from"])
        except ValueError:
            pass
    lo = dt.datetime.combine(start_day, dt.time(0), tz)
    hi = lo + dt.timedelta(days=days)
    body = {"ok": True, "tz": _zone_name(tz), "from": start_day.isoformat(),
            "to": (start_day + dt.timedelta(days=days - 1)).isoformat()}
    kind = providers.calendar_kind()
    body["source"] = kind
    events: list[dict] = []
    if kind == "none":
        body.update(calendar="none", error="no calendar source on this Eagle Live (set EAGLE_LIVE_CALENDAR)")
    elif kind == "invalid":
        body.update(calendar="unreadable", error="EAGLE_LIVE_CALENDAR is not ics:, json:, cmd: or module:")
    else:
        try:
            events = await providers.read_calendar(lo, hi, wrap=wrap)
            if not isinstance(events, list):
                raise ValueError("the calendar source did not answer a list of events")
            body["calendar"] = "ok"
        except Exception as e:   # noqa: BLE001
            events = []
            body.update(calendar="unreadable", error=f"{type(e).__name__}: {e}"[:200])
    body["days"] = shape([e for e in events if isinstance(e, dict)], start_day, days, tz, now)
    return body


async def upcoming(q, wrap: Callable[..., list[str]] = lambda *c: list(c)) -> dict:
    """GET /calendar/upcoming (UTO-13840): Granola's "Coming up". The next days (default 7) as a flat list of events that have not ended,
    each with its group ("Today", "Tomorrow", "This week", "Later"), grouped again in `groups` in time order. Declined events and focus
    time are already gone; `join_url` is set only when a video address resolves."""
    q = dict(q)
    q.pop("from", None)
    body = await read_body(q, wrap)
    now = dt.datetime.now(dt.timezone.utc)
    flat = []
    for i, d in enumerate(body["days"]):
        g = "Today" if d["today"] else "Tomorrow" if i == 1 else "This week" if i < 7 else "Later"
        for e in d["events"]:
            if not e["all_day"] and dt.datetime.fromisoformat(e["end"]) <= now and e["end"] != e["start"]:
                continue
            flat.append({**e, "date": d["date"], "day_label": d["label"], "group": g})
    seen, uniq = set(), []
    for e in flat:   # a multi-day event shows once, on its first day
        if e["id"] in seen:
            continue
        seen.add(e["id"])
        uniq.append(e)
    groups: list[dict] = []
    for e in uniq:
        if not groups or groups[-1]["name"] != e["group"]:
            groups.append({"name": e["group"], "events": []})
        groups[-1]["events"].append(e)
    body.pop("days")
    body.update(events=uniq, groups=groups, now=now.isoformat())
    return body


async def find_event(event_id_: str, wrap: Callable[..., list[str]] = lambda *c: list(c)) -> dict | None:
    """The upcoming event with this id (looked up in a fresh read, never trusted from the page), or None."""
    for e in (await upcoming({"days": "8"}, wrap)).get("events", []):
        if e["id"] == event_id_:
            return e
    return None


def make_handler(wrap: Callable[..., list[str]] = lambda *c: list(c)):
    async def calendar_get(req: web.Request) -> web.Response:
        return web.json_response(await read_body(req.query, wrap), headers={"Cache-Control": "no-store"})
    return calendar_get


def make_upcoming(wrap: Callable[..., list[str]] = lambda *c: list(c)):
    async def upcoming_get(req: web.Request) -> web.Response:
        return web.json_response(await upcoming(req.query, wrap), headers={"Cache-Control": "no-store"})
    return upcoming_get


def register(r: web.UrlDispatcher, wrap: Callable[..., list[str]] = lambda *c: list(c)) -> None:
    h, u = make_handler(wrap), make_upcoming(wrap)
    for pre in ("", "/api/eagle-live"):
        r.add_get(pre + "/calendar", h)
        r.add_get(pre + "/calendar/upcoming", u)
