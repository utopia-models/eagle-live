#!/usr/bin/env python3
"""Build one prep folder per calendar interview/call: first at T-60, refreshed at T-10 (spec 004 FR-004/FR-005).

  python3 prep/build.py             one pass (what the timer eagle-live-prep.timer runs every 5 minutes)
  python3 prep/build.py --event ID  force one event now (dry run on a real event)
  python3 prep/build.py --list      the events it would prep
Calendar: the fleet calendar reader callbriefs uses (`callbriefs.py --list`, JSON lines; path $EAGLE_LIVE_CALLBRIEFS). Refresh at T-10 rebuilds
only when the event changed (time, title, invite notes); otherwise it stamps `refreshed`. A moved call keeps its folder (the event id)."""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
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


async def build_one(ev: dict, now: dt.datetime, why: str = "build", ask=rs.kimi_ask, corpus: str | None = None) -> dict:
    brief = brief_of(ev["id"])
    have = store.read(ev["id"])
    fp = fingerprint(ev, brief)
    if why == "refresh" and have and (have.get("generated") or {}).get("fingerprint") == fp:   # nothing changed since T-60: keep the research
        have["refreshed"] = now.isoformat()
        rd = lambda n: store.read_file(ev["id"], n)  # noqa: E731
        store.write(ev["id"], have, company=rd("company.md"), posting=rd("posting.md"), reported_qa=rd("reported-qa.md"), notes=rd("notes.md"))
        return have
    company = company_of(ev["title"], brief)
    if not company:
        raise rs.ResearchError(f"no company in the event title {ev['title']!r}")
    notes_src = str(brief.get("notes") or "")
    role = ""
    m = re.search(r"(?i)\brole:\s*([^\n]{3,80})", notes_src)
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
    store.write(ev["id"], pack, company=f"# {r['company']}\n\n{r['company_md']}", posting=f"# {r['role']}\n{r['posting_url']}\n\n{r['posting_md']}",
                reported_qa=r["reported_md"], notes=notes_md)
    return pack


async def run(now: dt.datetime | None = None, events=None, only: str = "", ask=rs.kimi_ask, corpus: str | None = None,
              failed: list | None = None) -> list[str]:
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
            await build_one(ev, now, "build" if only else why, ask, corpus)
            done.append(f"{why} {ev['id']} {ev['title']}")
        except Exception as e:  # noqa: BLE001 - one failed call must not stop the next
            print(f"prep FAILED for {ev.get('title')!r}: {str(e)[:300]}", file=sys.stderr)
            if failed is not None:
                failed.append(f"{ev.get('title')!r}: {str(e)[:300]}")
    return done


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--event")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    if a.list:
        for ev in calendar_events():
            if is_interview(ev.get("title", "")):
                print(json.dumps({**ev, "prepped": store.read(ev["id"]) is not None}))
        return 0
    failed: list[str] = []
    for ln in asyncio.run(run(only=a.event or "", failed=failed)):
        print(ln)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
