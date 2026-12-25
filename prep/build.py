#!/usr/bin/env python3
"""Build one prep folder per calendar interview/call: first at T-60, refreshed at T-10 (spec 004 FR-004/FR-005).

  python3 prep/build.py             one pass (what the timer eagle-live-prep.timer runs every 5 minutes)
  python3 prep/build.py --event ID  force one event now (dry run on a real event)
  python3 prep/build.py --event ID --start ISO --company C [--role R] [--title T]
                                    force one event given here, not read from the calendar
  python3 prep/build.py --event ID --start ISO --company C --push http://127.0.0.1:18787/prep/event/ID
                                    Kimi (run as the kimi user) builds the pack and POSTs it to the Eagle Live server, which stamps and stores it
                                    (fleet#18890); no local store, no calendar read. Write secret: $EAGLE_LIVE_WRITE_SECRET_FILE, else
                                    /etc/eagle-live/write-secret. Only a loopback URL ending /prep/event/<ID> is accepted (else exit 2).
  python3 prep/build.py --list      the events it would prep
Calendar: the fleet calendar reader callbriefs uses (`callbriefs.py --list`, JSON lines; path $EAGLE_LIVE_CALLBRIEFS). Refresh at T-10 rebuilds
only when the event changed (time, title, invite notes); otherwise it stamps `refreshed`. A refresh where Kimi is not this user
(research.kimi_available) keeps the pack and stamps `refreshed` too. A moved call keeps its folder (the event id)."""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import glob
import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prep import research as rs, store  # noqa: E402

CALLBRIEFS = os.environ.get("EAGLE_LIVE_CALLBRIEFS", "/srv/utopia-fleet/eagle/copilot/callbriefs.py")
BRIEF_DIRS = [d for d in os.environ.get("EAGLE_LIVE_BRIEF_DIRS", "/home/architect/.local/state/calls/briefs:/home/eagle/.local/state/calls/briefs").split(":") if d]
LEAD_FIRST, LEAD_FINAL = dt.timedelta(minutes=60), dt.timedelta(minutes=10)
INTERVIEW = re.compile(r"(?i)\b(interview|screen(ing)?|call|onsite|technical|phone)\b")
NOT_INTERVIEW = re.compile(r"(?i)\b(tour|flight|flying|lands|airport|visa|dentist|doctor|standup|sync)\b")
TITLE_CO = [re.compile(p, re.I) for p in (r"interview\s+(?:with|at)\s+(?P<c>[A-Z0-9][\w .&'-]{1,40}?)(?:\s*[(:\-]|$)", r"^(?P<c>[A-Z0-9][\w .&'-]{1,40}?)\s+(?:technical |phone |onsite |recruiter )?(?:interview|screen|call)\b")]


def _t(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def is_interview(title: str) -> bool:
    return bool(INTERVIEW.search(title or "")) and not NOT_INTERVIEW.search(title or "")


def company_of(title: str, brief: dict | None = None) -> str:
    c = str((brief or {}).get("company") or "").strip()
    if c:
        return c
    for rx in TITLE_CO:
        if (m := rx.search(title or "")):
            return m.group("c").strip(" -:")
    return ""


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "call"


def calendar_events() -> list[dict]:
    """[{id, start, title, people}] from callbriefs --list (JSON lines)."""
    r = subprocess.run([sys.executable, CALLBRIEFS, "--list"], capture_output=True, text=True, timeout=120)
    out = []
    for ln in r.stdout.splitlines():
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    if r.returncode not in (0,) and not out:
        raise RuntimeError("calendar not readable: " + r.stderr[-200:])
    return out


def brief_of(event_id: str) -> dict:
    for d in BRIEF_DIRS:
        try:
            return json.loads(Path(d, f"{event_id}.json").read_text())
        except (OSError, ValueError):
            continue
    return {}


def fingerprint(ev: dict, brief: dict) -> str:
    return hashlib.sha256(json.dumps([ev.get("start"), ev.get("title"), brief.get("notes"), brief.get("where")], sort_keys=True).encode()).hexdigest()[:16]


def due(ev: dict, now: dt.datetime, have: dict | None) -> str:
    """'build' (T-60, none yet), 'refresh' (T-10, not refreshed since), or '' (nothing to do). A call over for 30 minutes is left alone."""
    start = _t(ev["start"])
    if now > start + dt.timedelta(minutes=30) or now < start - LEAD_FIRST:
        return ""
    if not have:
        return "build"
    if now >= start - LEAD_FINAL and not (have.get("refreshed") and _t(have["refreshed"]) >= start - LEAD_FINAL):
        return "refresh"
    return ""


FOR_PAGES = Path(os.environ.get("EAGLE_LIVE_FOR_PAGES", "/var/tmp/fleet-for-site/content/for"))


def for_page_role(company: str) -> str:
    """The `role:` of the tyleryouk.com FOR page whose `company:` matches (content/for/<slug>.md front matter); "" when there is none."""
    if not company or not FOR_PAGES.is_dir():
        return ""
    want = re.sub(r"[^a-z0-9]", "", company.lower())
    for f in sorted(FOR_PAGES.glob("*.md")):
        head = f.read_text(errors="ignore").split("\n---", 1)[0]
        c = re.search(r"(?m)^company:\s*(.+)$", head)
        r = re.search(r"(?m)^role:\s*(.+)$", head)
        if c and r and re.sub(r"[^a-z0-9]", "", c.group(1).strip().strip("'\"").lower()) == want:
            return r.group(1).strip().strip("'\"")
    return ""


def when_text(ev: dict, brief: dict) -> str:
    end = brief.get("end") or ""
    return f"{ev['start']}" + (f" to {end}" if end else "")


def _keep(ev: dict, have: dict, now: dt.datetime) -> dict:
    """The pack as it is, with `refreshed` stamped now (its four files rewritten unchanged)."""
    have["refreshed"] = now.isoformat()
    rd = lambda n: store.read_file(ev["id"], n)  # noqa: E731
    store.write(ev["id"], have, company=rd("company.md"), posting=rd("posting.md"), reported_qa=rd("reported-qa.md"), notes=rd("notes.md"))
    return have


async def make_pack(ev: dict, now: dt.datetime, brief: dict, fp: str, ask=rs.kimi_ask, corpus: str | None = None) -> tuple[dict, dict]:
    """Research one event -> (prep pack, its four files {company, posting, reported_qa, notes}); writes nothing."""
    company = str(ev.get("company") or "").strip() or company_of(ev["title"], brief)
    if not company:
        raise rs.ResearchError(f"no company in the event title {ev['title']!r}")
    notes_src = str(brief.get("notes") or "")
    role = str(ev.get("role") or "").strip()
    m = None if role else re.search(r"(?i)\brole:\s*([^\n]{3,80})", notes_src)
    if m:
        role = m.group(1).strip()
    role = role or for_page_role(company)      # no "Role:" in the invite: the role on our FOR page for this company (the page we applied with)
    r = await rs.research(company, role, notes_src, "", when_text(ev, brief), ask=ask, corpus=corpus)
    people = ", ".join(ev.get("people") or []) or (brief.get("person") or {}).get("name", "")
    notes_md = "\n".join([f"# {ev['title']}", f"- Event id: {ev['id']}", f"- When: {when_text(ev, brief)}", f"- Where: {brief.get('where', '')}",
                          f"- People: {people}", f"- Role: {r['role'] or 'not on record'} ({r['role_source'] or 'no source'})",
                          *(["- Reports are for similar companies, not this one."] if r["similar"] else []),
                          "", "## Invite notes", notes_src or "(none)"])
    pack = {"venue": slug(company), "title": f"{company} {r['role'] or 'interview'}: prep", "built": now.isoformat(), "refreshed": now.isoformat(),
            "interview": {"when": when_text(ev, brief), "role": r["role"], "role_source": r["role_source"], "format": ev["title"], "rules": "Answer what is asked, then stop or ask a question back."},
            "questions": r["questions"], "ask_them": r["ask_them"], "sources": sorted({q["source"] for q in r["questions"]}),
            "generated": {"by": "kimi", "fingerprint": fp, "dropped": r["dropped"], "similar_company": r["similar"]}}
    files = {"company": f"# {r['company']}\n\n{r['company_md']}", "posting": f"# {r['role']}\n{r['posting_url']}\n\n{r['posting_md']}",
             "reported_qa": r["reported_md"], "notes": notes_md}
    return pack, files


def store_sink(event_id: str, pack: dict, files: dict) -> None:
    """Today's sink: the local prep store (prep/store.py stamps prep.json)."""
    store.write(event_id, pack, **files)


# ---------- --push (fleet#18890): Kimi builds as the kimi user, the Eagle Live server (user eagle) stamps and stores ----------
PUSH_HOSTS = ("127.0.0.1", "localhost", "::1")


class PushError(Exception):
    pass


def push_problem(url: str, event_id: str) -> str:
    """'' when url is a loopback http(s) URL whose path ends /prep/event/<event_id>; else why it is refused (checked before any research)."""
    try:
        store.safe_id(event_id)
    except ValueError as e:
        return str(e)
    try:
        u = urllib.parse.urlsplit(url)
        host = u.hostname or ""
    except ValueError as e:
        return f"not a URL: {e}"
    if u.scheme not in ("http", "https"):
        return f"scheme must be http or https, not {u.scheme or 'none'!r}"
    if host not in PUSH_HOSTS:
        return f"host must be one of {', '.join(PUSH_HOSTS)} (the write secret never leaves this machine), not {host or 'none'!r}"
    if not u.path.endswith(f"/prep/event/{event_id}"):
        return f"path must end with /prep/event/{event_id}"
    return ""


def write_secret() -> str:
    path = os.environ.get("EAGLE_LIVE_WRITE_SECRET_FILE") or "/etc/eagle-live/write-secret"
    try:
        s = Path(path).read_text().strip()
    except OSError as e:
        raise PushError(f"write secret {path} not readable: {type(e).__name__}") from None
    if not s or not s.isascii() or not s.isprintable():   # a header value is one printable line; never echo it
        raise PushError(f"write secret {path} is not one printable line")
    return s


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None   # a redirect is an error: the write secret never follows one


def _opener() -> urllib.request.OpenerDirector:
    """No proxy whatever the environment says (ProxyHandler({})) and no redirects: the secret goes only to the loopback URL.
    Built per call, so no proxy setting read at import time can slip in."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def urlopen(req, timeout: float):
    return _opener().open(req, timeout=timeout)


def push_sink(url: str):
    """A sink that POSTs {"prep": pack, company, posting, reported_qa, notes} to url with the write secret in X-Eagle-Live-Write."""
    def sink(event_id: str, pack: dict, files: dict) -> None:
        data = json.dumps({"prep": pack, **files}, ensure_ascii=False).encode()
        req = urllib.request.Request(url, data=data, method="POST",
                                     headers={"Content-Type": "application/json", "X-Eagle-Live-Write": write_secret()})
        try:
            with urlopen(req, timeout=60) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            try:
                d = json.loads(e.read() or b"{}")
            except ValueError:
                d = {}
            err = str(d.get("error") or "") if isinstance(d, dict) else ""
            raise PushError(f"push refused: HTTP {e.code}: {err[:300] or 'no error text'}") from None
        except (urllib.error.URLError, OSError) as e:
            raise PushError(f"push to {url} failed: {type(e).__name__}") from None
        except (ValueError, http.client.HTTPException) as e:   # e.g. "Invalid header value b'<secret>'": only the type, never the text
            raise PushError(f"push to {url} failed: {type(e).__name__}") from None
        try:
            d = json.loads(raw or b"{}")
        except ValueError:
            d = {}
        d = d if isinstance(d, dict) else {}
        print(f"pushed {event_id} {d.get('venue') or pack.get('venue')} {d.get('questions', len(pack.get('questions') or []))} questions")
    return sink


async def build_one(ev: dict, now: dt.datetime, why: str = "build", ask=rs.kimi_ask, corpus: str | None = None, sink=None) -> dict:
    """Build one event's pack and hand it to sink (default: the local store). With a sink (--push) the local store is never read or written."""
    brief = brief_of(ev["id"])
    fp = fingerprint(ev, brief)
    if sink is None:
        have = store.read(ev["id"])
        if why == "refresh" and have:
            if (have.get("generated") or {}).get("fingerprint") == fp:   # nothing changed since T-60: keep the research
                return _keep(ev, have, now)
            if not rs.kimi_available():   # changed, but Kimi cannot run here (fleet#18890): the pack stays, Kimi is never called
                print(f"kept {ev['id']}: Kimi is not this user, the pack stays")
                return _keep(ev, have, now)
    pack, files = await make_pack(ev, now, brief, fp, ask, corpus)
    (sink or store_sink)(ev["id"], pack, files)
    return pack


async def run(now: dt.datetime | None = None, events=None, only: str = "", ask=rs.kimi_ask, corpus: str | None = None,
              failed: list | None = None, sink=None) -> list[str]:
    now = now or dt.datetime.now(dt.timezone.utc)
    done = []
    for ev in (events if events is not None else calendar_events()):
        if only and ev["id"] != only:
            continue
        if not only and not is_interview(ev.get("title", "")):
            continue
        why = "build" if only else due(ev, now, store.read(ev["id"]))
        if not why:
            continue
        try:
            await build_one(ev, now, "build" if only else why, ask, corpus, sink=sink)
            done.append(f"{why} {ev['id']} {ev['title']}")
        except Exception as e:  # noqa: BLE001 - one failed call must not stop the next
            print(f"prep FAILED for {ev.get('title')!r}: {str(e)[:300]}", file=sys.stderr)
            if failed is not None:
                failed.append(f"{ev.get('title')!r}: {str(e)[:300]}")
    return done


def given_event(event_id: str, start: str, company: str = "", role: str = "", title: str = "") -> dict:
    """--event with --start: the event as given on the command line, no calendar read."""
    company = (company or "").strip() or company_of(title or "")
    return {"id": event_id, "start": start, "title": title or f"Interview with {company}", "people": [], "company": company, "role": (role or "").strip()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--event")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--company", default="", help="with --event --start: the company (else read from --title)")
    ap.add_argument("--role", default="", help="with --event --start: the role (else the invite's Role: line, then the FOR page)")
    ap.add_argument("--start", default="", help="with --event: the start time (ISO); the event is not read from the calendar")
    ap.add_argument("--title", default="", help="with --event --start: the event title (default 'Interview with <company>')")
    ap.add_argument("--push", default="", help="with --event --start: POST the pack to this Eagle Live URL (loopback, ending /prep/event/<event>)")
    a = ap.parse_args(argv)
    if a.list:
        for ev in calendar_events():
            if is_interview(ev.get("title", "")):
                print(json.dumps({**ev, "prepped": store.read(ev["id"]) is not None}))
        return 0
    if (a.start or a.push) and not a.event:
        print("prep: --start and --push need --event", file=sys.stderr)
        return 2
    if a.push and not a.start:
        print("prep: --push needs --start (push mode never reads the calendar)", file=sys.stderr)
        return 2
    if a.start:
        try:
            _t(a.start)
        except ValueError:
            print(f"prep: --start is not an ISO time: {a.start[:40]!r}", file=sys.stderr)
            return 2
    if a.push and (why := push_problem(a.push, a.event)):
        print(f"prep: --push refused: {why}", file=sys.stderr)
        return 2
    events = [given_event(a.event, a.start, a.company, a.role, a.title)] if a.start else None
    failed: list[str] = []
    for ln in asyncio.run(run(events=events, only=a.event or "", failed=failed, sink=push_sink(a.push) if a.push else None)):
        if not a.push:   # push mode prints its one `pushed ...` line
            print(ln)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
