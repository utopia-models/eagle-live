"""The Calendar tab (UTO-13896): the user's own calendar inside Eagle Live, so he never opens a separate calendar app.

GET /calendar (and /api/vizier/calendar, the phone's prefix) reads the calendar Eagle Live already knows (VIZIER_CALENDAR, or
VIZIER_CAL_CMD / VIZIER_CAL_EVENTS_FILE; see providers.py) and answers the days ahead, grouped by day in the asker's zone:

  ?days=7          how many days from the start (1..31, default 7)
  ?from=YYYY-MM-DD the first day (default today in the zone)
  ?tz=<IANA zone>  the zone the days and times are in (default VIZIER_TZ, else this machine's zone)

  {ok, calendar: "ok"|"none"|"unreadable", source: ics|json|cmd|module|none, tz, from, to,
   days: [{date: "YYYY-MM-DD", label: "Thu 11 Dec", today: bool, events: [{summary, start, end, all_day, status, time,
           location?, url?, now: bool}]}], error?}

Read only: nothing here writes an event (one writer owns the calendar). Cancelled events are left out. Never a guess: no source
says calendar "none", a source that fails says "unreadable" with the reason, and both still answer 200 with the empty days so the
tab can say so plainly.
"""
from __future__ import annotations

import datetime as dt
import os
import re
from typing import Callable

from aiohttp import web

import providers

PASS = ("location", "url", "link", "hangoutLink", "htmlLink", "description")


def _zone(name: str | None) -> dt.tzinfo:
    name = (name or os.environ.get("VIZIER_TZ") or "").strip()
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
            if str(e.get("status") or "").lower() == "cancelled":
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
            for k in PASS:
                v = e.get(k)
                if isinstance(v, str) and v.strip():
                    ev["url" if k in ("link", "hangoutLink", "htmlLink") else k] = v.strip()[:500]
            row.append(ev)
        row.sort(key=lambda x: (not x["all_day"], x["start"], x["summary"]))
        out.append({"date": d.isoformat(), "label": d.strftime("%a %d %b"), "today": d == today, "events": row})
    return out


def make_handler(wrap: Callable[..., list[str]] = lambda *c: list(c)):
    async def calendar_get(req: web.Request) -> web.Response:
        q = req.query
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
            body.update(calendar="none", error="no calendar source on this Eagle Live (set VIZIER_CALENDAR)")
        elif kind == "invalid":
            body.update(calendar="unreadable", error="VIZIER_CALENDAR is not ics:, json:, cmd: or module:")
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
        return web.json_response(body, headers={"Cache-Control": "no-store"})
    return calendar_get


def register(r: web.UrlDispatcher, wrap: Callable[..., list[str]] = lambda *c: list(c)) -> None:
    h = make_handler(wrap)
    for pre in ("", "/api/vizier"):
        r.add_get(pre + "/calendar", h)
