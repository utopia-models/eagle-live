#!/usr/bin/env python3
"""callbriefs.py: the pre-call brief for EVERY call on Eagle Live's Calls tab (fleet#4662, Tyler 12-05: "Brief now").

Every call from now-12h to now+14d (Google Calendar on tyler@ and dev@, plus Cal.com bookings from fleet.events) gets one brief:
who they are, our history (texts, email, Twenty CRM, account record), the last call's notes, the goal of the call, likely
questions with answers, questions to ask. The brief is built from what the fleet already holds and posted as the whole list
to Eagle Live `POST /calls/briefs`; the Calls tab shows it while no call is live. No card, no click: a timer runs this.

Reused, not rewritten: inbound/calls/call_dryrun (calendar read, what is a call), inbound/calls/meeting_brief (Gmail threads,
past events with the same people), eagle/copilot/precall (account profile, research doc, ledger brief, outreach mail),
eagle/ui/upcoming_calls (Cal.com bookings), lib/_infra/scripts/texts (every phone's texts), Twenty (people + companies).

  callbriefs.py            one pass: build what is missing or stale, post the list (what the timer runs)
  callbriefs.py --list     the calls it would brief, nothing built
  callbriefs.py --event ID force a rebuild of one call
  callbriefs.py --no-post  build and print, do not post
Cache: ~/.local/state/calls/briefs/<id>.json (the brief plus a fingerprint of its inputs: rebuilt only when an input changed
or it is older than 3 h and the call is within 3 h). Never sends anything to anyone.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = Path(os.environ.get("FLEET_REPO", "/srv/utopia-fleet"))   # the data connectors stay in the fleet repo (calendar, Gmail, texts, Twenty CRM)
sys.path.insert(0, str(REPO / "inbound/calls"))
sys.path.insert(0, str(REPO / "eagle/copilot"))
sys.path.insert(0, str(REPO / "eagle/ui"))
sys.path.insert(0, str(HERE))   # this directory first: pack, postcall (spec 003)
import call_dryrun as cd  # noqa: E402
import meeting_brief as mb  # noqa: E402
import precall as pc  # noqa: E402
import application_record as ar  # noqa: E402

OUT = Path(os.environ.get("CALLBRIEFS_DIR", Path.home() / ".local/state/calls/briefs"))
EAGLE_LIVE = os.environ.get("EAGLE_LIVE_URL", "http://127.0.0.1:18787")
TWENTY = os.environ.get("TWENTY_URL", "https://novaserver.tail4016d7.ts.net:8443")
PHONE_GATEWAY = os.environ.get("PHONE_GATEWAY", "http://100.71.25.43:8790")
TEXTS = REPO / "lib/_infra/scripts/texts"
BACK, AHEAD = dt.timedelta(hours=12), dt.timedelta(days=14)
MAX_BUILDS = int(os.environ.get("CALLBRIEFS_MAX_BUILDS", "3"))      # claude turns per pass: a pass stays short
CLAUDE_TIMEOUT = 420


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


SELF_CALL = re.compile(r"(?i)\b(interview|screen(ing)?|call)\b")   # spec 004: a call Tyler put on his calendar himself (no other attendee)
NOT_A_CALL = re.compile(r"(?i)\b(flight|flying|lands|picks? up|pick up|airport|dulles|visa|dentist|doctor)\b")   # a trip or an errand with family on it


def slug(s):
    return re.sub(r"[^A-Za-z0-9_-]", "_", str(s))


# ------------------------------------------------------------------------------------------------ which calls
def calendar_calls(now, call=cd.http):
    """Calls with another party on either calendar in the window, de-duplicated by iCalUID -> (events, errors)."""
    seen, out, errors = set(), [], []
    for cal in cd.CALENDARS:
        st, got = call("GET", f"/calendars/{urllib.parse.quote(cal, safe='')}/events",
                       query={"timeMin": cd.iso(now - BACK), "timeMax": cd.iso(now + AHEAD), "singleEvents": "true",
                              "orderBy": "startTime", "maxResults": "100", "conferenceDataVersion": "1"}, subject=cal)
        if st != 200:
            errors.append(f"{cal}: HTTP {st}")
            continue
        for ev in got.get("items", []):
            key = ev.get("iCalUID") or ev.get("id")
            if key in seen or not cd.is_call(ev) or NOT_A_CALL.search(ev.get("summary") or "") or not (
                    cd.others(ev) or SELF_CALL.search(ev.get("summary") or "")):
                continue
            seen.add(key)
            ev["_cal"] = cal
            out.append(ev)
    return out, errors


def booking_calls(now):
    """Cal.com bookings (fleet.events booking_event) -> the same shape as a call; the name, email and phone come from the booking."""
    try:
        import upcoming_calls as uc
        rows = uc.read(now)
    except Exception as e:  # noqa: BLE001 - no DB reach on this box: the calendar still briefs
        print(f"bookings not read: {type(e).__name__}", file=sys.stderr)
        return []
    out = []
    for b in rows:
        st = cd.parse(b["start"])
        out.append({"id": "calcom-" + slug(b["chain"]), "start": st, "end": cd.parse(b["end"]) if b.get("end") else st + dt.timedelta(minutes=30),
                    "title": (b.get("topic") or b.get("event") or "Booked call")[:140], "where": b.get("meet") or "", "kind": "booking",
                    "people": [{"name": b.get("name") or "", "email": (b.get("email") or "").lower(), "phone": b.get("phone") or "",
                                "company": b.get("company") or ""}],
                    "notes": " ".join(str(x) for x in (b.get("topic"), b.get("who"), b.get("roleUrl")) if x)})
    return out


def normalize(ev):
    people = []
    for a in ev.get("attendees", []):
        e = (a.get("email") or "").lower()
        if e and not a.get("self") and not a.get("resource") and e not in cd.SELF:
            people.append({"name": a.get("displayName") or "", "email": e, "phone": "", "company": ""})
    return {"id": ev["id"], "start": cd.parse(ev["start"]["dateTime"]), "end": cd.parse(ev["end"]["dateTime"]), "title": ev.get("summary", ""),
            "where": cd.link_of(ev), "kind": "calendar", "people": people, "notes": (ev.get("description") or "")[:1500], "_ev": ev}


def all_calls(now, call=cd.http):
    evs, errors = calendar_calls(now, call)
    calls = [normalize(e) for e in evs]
    have = {p["email"] for c in calls for p in c["people"]}
    for b in booking_calls(now):
        if b["people"][0]["email"] in have:        # the booking already shows as a calendar event
            continue
        calls.append(b)
    calls.sort(key=lambda c: c["start"])
    return calls, errors


# ------------------------------------------------------------------------------------------------ context
def http_json(url, token=None, timeout=30):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token} if token else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


_twenty_token = []


def twenty_token():
    if not _twenty_token:
        try:
            t = subprocess.run(["bash", str(Path.home() / ".claude/scripts/infisical-get.sh"), "utopia", "TWENTY_API_KEY"],
                               capture_output=True, text=True, timeout=60).stdout.strip().splitlines()
            _twenty_token.append(t[-1] if t else "")
        except (OSError, subprocess.SubprocessError):
            _twenty_token.append("")
    return _twenty_token[0]


def twenty_person(p):
    """Twenty person by email, else by full name -> a dict of what Twenty holds, or None. Never raises."""
    tok = twenty_token()
    if not tok:
        return None
    nm = (p.get("name") or "").split()
    flts = ([f'emails.primaryEmail[eq]:"{p["email"]}"'] if p.get("email") else []) + (
        [f'name.firstName[ilike]:"{nm[0]}",name.lastName[ilike]:"{nm[-1]}"'] if len(nm) >= 2 else [])
    try:
        for flt in flts:
            got = http_json(f"{TWENTY}/rest/people?limit=1&filter=" + urllib.parse.quote(flt, safe='[]:",%'), tok)
            rows = (got.get("data") or {}).get("people") or []
            if not rows:
                continue
            r, co = rows[0], ""
            if r.get("companyId"):
                c = http_json(f"{TWENTY}/rest/companies/{r['companyId']}", tok).get("data") or {}
                co = (c.get("company") or c).get("name") or ""
            n = r.get("name") or {}
            return {"id": r["id"], "name": f"{n.get('firstName', '')} {n.get('lastName', '')}".strip(), "title": r.get("jobTitle") or "",
                    "company": co, "relationship": r.get("relationship") or "", "city": r.get("city") or "",
                    "linkedin": (r.get("linkedinLink") or {}).get("primaryLinkUrl") or "",
                    "phone": (r.get("phones") or {}).get("primaryPhoneNumber") or "", "email": (r.get("emails") or {}).get("primaryEmail") or ""}
    except Exception as e:  # noqa: BLE001
        print(f"twenty: {type(e).__name__}", file=sys.stderr)
    return None


def texts_with(p, tw):
    """Texts on every phone with this person, last 120 days, newest 8 -> [{at, dir, text}]."""
    keys = [k for k in (p.get("phone") or (tw or {}).get("phone"), p.get("name") or (tw or {}).get("name")) if k and len(str(k)) > 4]
    rows = []
    for k in keys:
        try:
            r = subprocess.run([sys.executable, str(TEXTS), "--person", str(k), "--since", "120d", "--limit", "8", "--json"],
                               capture_output=True, text=True, timeout=60, env={**os.environ, "PHONE_GATEWAY": PHONE_GATEWAY})
            rows = json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else []
        except (OSError, subprocess.SubprocessError, ValueError):
            rows = []
        if rows:
            break
    out = []
    for m in rows[-8:]:
        ts = m.get("ts") or m.get("t") or m.get("time") or m.get("at") or m.get("date") or ""
        if isinstance(ts, (int, float)):
            ts = dt.datetime.fromtimestamp(ts / 1000 if ts > 1e11 else ts, dt.timezone.utc).strftime("%Y-%m-%d %H:%M")
        d = str(m.get("dir") or m.get("direction") or ("out" if m.get("out") or m.get("from_me") else "in")).lower()
        out.append({"at": str(ts)[:16], "dir": "in" if d.startswith(("in", "rec")) else "out",
                    "text": str(m.get("text") or m.get("body") or "")[:240]})
    return out


def last_call_notes(p):
    """Notes of the last call with them: the newest call_postcall event (fleet.events) that names them."""
    try:
        import psycopg
        with psycopg.connect(os.environ.get("ACCOUNTS_DSN", "dbname=fleet host=/var/run/postgresql"), autocommit=True) as db:
            for k in (p.get("email"), p.get("name")):
                if not k or len(k) < 5:
                    continue
                row = db.execute("select payload from fleet.events where kind = 'call_postcall' and payload::text ilike %s "
                                 "order by id desc limit 1", (f"%{k}%",)).fetchone()
                if row:
                    pl = row[0]
                    s = pl.get("summary") or pl.get("bullets") or pl.get("text") or ""
                    notes = [str(x) for x in (s if isinstance(s, list) else str(s).splitlines()) if str(x).strip()][:6]
                    notes += ["next: " + (x if isinstance(x, str) else " | ".join(str(v) for v in x.values())) for x in (pl.get("next_steps") or [])][:4]
                    return notes
    except Exception:  # noqa: BLE001
        pass
    return []


def crm_brief(person_id):
    """inbound/crm/brief.py for one Twenty person, or None when it cannot be read (a gap, never a failure)."""
    try:
        sys.path.insert(0, str(REPO / "inbound/crm"))
        import brief  # noqa: PLC0415
        return brief.read(person_id)
    except Exception as e:  # noqa: BLE001
        print(f"crm brief: {type(e).__name__}", file=sys.stderr)
        return None


def person_context(p, c, now, call):
    """Everything the fleet holds on one attendee. Each source is tagged; a missing source is a gap, never an invention."""
    ctx, src, gaps = {}, [], []
    tw = twenty_person(p)
    if tw:
        ctx["twenty"] = tw
        src.append({"tag": "twenty", "ref": tw["id"][:8]})
        b = crm_brief(tw["id"])   # read-before-draft: opportunity, last notes, settled decisions, open tasks
        if b:
            ctx["crm_brief"] = b
            src.append({"tag": "crm-brief", "ref": tw["id"][:8]})
    else:
        gaps.append("not in Twenty")
    att = {"email": p.get("email", ""), "name": p.get("name") or (tw or {}).get("name") or (pc._name_from_email(p["email"]) if p.get("email") else "")}
    rid, prof = pc.find_account(att, os.environ.get("CONTACTS_PROFILES_DIR", "/var/lib/fleet-contacts/profiles"), REPO / "docs/features/accounts/research")
    if rid:
        ctx["account"] = {"id": rid, "label": prof.get("label", ""), "relationship": prof.get("relationship", ""),
                        "research": pc.research_lines(rid, REPO / "docs/features/accounts/research", 6), "ledger": pc.ledger_brief(rid)}
        src.append({"tag": "account", "ref": rid[:12]})
    else:
        gaps.append("no account record")
    t = texts_with(p, tw)
    if t:
        ctx["texts"] = t
        src.append({"tag": "texts", "ref": f"{len(t)} msgs {t[0]['at'][:10]}..{t[-1]['at'][:10]}"})
    else:
        gaps.append("no texts")
    mails = pc.last_emails(p["email"], os.environ.get("NET_MAIL_LEDGER", str(Path.home() / ".claude/state/sf/outreach/replies.jsonl"))) if p.get("email") else []
    threads, ev = [], c.get("_ev")
    if p.get("email"):
        try:
            threads = mb.gmail_threads({"attendees": [{"email": p["email"]}]})[:6]
        except Exception:  # noqa: BLE001
            threads = []
    if mails or threads:
        ctx["emails"] = mails
        ctx["gmail"] = [{"box": g["box"], "subject": g["subject"], "date": g["date"], "snippet": g["snippet"]} for g in threads]
        src += [{"tag": "mail", "ref": (m["ref"] or m["at"])[:20]} for m in mails] + [{"tag": "gmail", "ref": g["subject"][:40]} for g in threads[:3]]
    else:
        gaps.append("no emails")
    if ev and p.get("email"):
        try:
            h = mb.history({**ev, "attendees": [{"email": p["email"]}]}, now, call)
        except Exception:  # noqa: BLE001
            h = []
        if h:
            ctx["past_events"] = h
            src.append({"tag": "calendar", "ref": f"{len(h)} past events"})
    app = ar.lookup(p["email"]) if p.get("email") else None
    if app:
        ctx["application"] = app   # the job Tyler applied for, from the sent application email
        src.append({"tag": "application", "ref": app["source"][:40]})
    notes = last_call_notes(p)
    if notes:
        ctx["last_call"] = notes
        src.append({"tag": "postcall", "ref": p.get("email") or p.get("name", "")})
    return att, ctx, src, gaps


# ------------------------------------------------------------------------------------------------ the brief
PROMPT = """You prepare Tyler Youk for a call. Everything the fleet holds is in the JSON below: the call, each person's record in
Twenty (CRM, with `crm_brief`: its opportunities, last notes, settled `decisions` and open tasks; never contradict a settled decision), the account record, texts, emails, past calendar events and the notes of the last call. Use ONLY that data, plus
public facts you can find with your web tools about each person and their company (LinkedIn, company site); never invent a
fact about a person, write "unknown" where nothing is known. Tyler's own background is in `facts`; never contradict it.
If a person has `application`, that is the job Tyler applied for (read from the sent application email): state that role and company as fact. Never write that the title is unknown or inferred when `application` is present; when it is absent say "no application on record".
Short plain sentences. First person where it is Tyler's answer. If there is no data at all on a person, say so in `profile`.
SALARY (D-117): if they ask Tyler's salary expectation, the answer is "$150K+ base salary"; when the posted range starts at $150K or more, "open, within the posted range". Never a lower number, never current pay.

Reply with ONE JSON object and nothing else (no code fence), exactly these keys:
{"profile": [str],          // who they are: role, company, what the company does, anything public, 2-5 lines
 "history": [str],         // our history with them from texts / email / CRM / account, newest first, one dated line each
 "last_call": [str],       // what was said and promised on the last call with them, empty list if there was none
 "goal": str,              // what Tyler wants out of THIS call, 1-2 sentences
 "questions": [{"q": str, "a": str}],   // 4-6 questions they will likely ask, each with Tyler's answer from the facts
 "ask": [str],             // 3-5 questions Tyler should ask them
 "linkedin": str}          // their LinkedIn URL if you found it, else ""

DATA:
"""


def ask_claude(prompt):
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE_CODE") and k != "CLAUDECODE"}
    p = subprocess.run(["claude", "-p", "--model", "sonnet", "--setting-sources", "", "--output-format", "text",
                        "--allowedTools", "WebSearch,WebFetch"], input=prompt, capture_output=True, text=True,
                       timeout=CLAUDE_TIMEOUT, env=env)
    if p.returncode != 0:
        raise RuntimeError(f"claude -p rc={p.returncode}: {(p.stderr or p.stdout).strip()[-200:]}")
    t = p.stdout
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j < i:
        raise RuntimeError("claude returned no JSON object")
    try:
        b = json.loads(t[i:j + 1])
    except ValueError as e:
        raise RuntimeError(f"claude returned bad JSON: {e}") from e
    if "goal" not in b:
        raise RuntimeError("brief has no goal")
    return b


def gather(c, now, call=cd.http):
    people, ctxs, src, gaps = [], [], [{"tag": "cal" if c["kind"] == "calendar" else "booking", "ref": c["id"][:20]}], []
    for p in c["people"][:3]:
        att, ctx, s, g = person_context(p, c, now, call)
        people.append(att)
        ctxs.append({"person": att, **ctx})
        src += s
        gaps += [f"{att['name'] or att['email']}: {x}" for x in g]
    return people, ctxs, src, gaps


def fingerprint(c, ctxs):
    return hashlib.sha256(json.dumps([c["title"], c["notes"], c["where"], ctxs], sort_keys=True, default=str).encode()).hexdigest()[:16]


def build(c, now, call=cd.http, claude=ask_claude, prior=None):
    people, ctxs, src, gaps = gather(c, now, call)
    fp = fingerprint(c, ctxs)
    age_h = (now - cd.parse(prior["built"])).total_seconds() / 3600 if prior and prior.get("built") else 99
    soon = (c["start"] - now).total_seconds() < 3 * 3600
    if prior and prior.get("fp") == fp and not (soon and age_h > 3):
        return prior
    data = {"call": {"title": c["title"], "start": cd.iso(c["start"]), "end": cd.iso(c["end"]), "where": c["where"], "notes": c["notes"],
                     "kind": c["kind"]}, "people": ctxs, "facts": mb.facts_text()}
    b = claude(PROMPT + json.dumps(data, ensure_ascii=False, indent=1, default=str))
    p0 = people[0] if people else {"name": "", "email": ""}
    tw = (ctxs[0].get("twenty") if ctxs else None) or {}
    rel = (ctxs[0].get("account") or {}) if ctxs else {}
    emails = [{"at": m["at"], "dir": m["dir"], "subject": m["subject"], "snippet": m["snippet"]} for x in ctxs for m in x.get("emails", [])][:4]
    company = tw.get("company") or (c["people"][0].get("company") if c["people"] else "") or pc.company_from(p0.get("email") or "x@gmail.com")
    return {
        "id": c["id"], "start": cd.iso(c["start"]), "end": cd.iso(c["end"]), "title": c["title"], "where": c["where"], "kind": c["kind"],
        "person": {"name": p0.get("name") or tw.get("name", ""), "email": p0.get("email", ""), "role": tw.get("title") or rel.get("relationship", ""),
                   "linkedin": b.get("linkedin") or tw.get("linkedin", "")},
        "company": company, "who": [{"name": p["name"], "email": p["email"]} for p in people],
        "profile": [str(x) for x in b.get("profile") or []][:6], "history": [str(x) for x in b.get("history") or []][:10],
        "last_call": [str(x) for x in b.get("last_call") or []][:8], "goal": str(b.get("goal") or ""),
        "questions": [{"q": str(q.get("q")), "a": str(q.get("a"))} for q in b.get("questions") or [] if isinstance(q, dict)][:7],
        "ask": [str(x) for x in b.get("ask") or []][:6],
        "texts": [m for x in ctxs for m in x.get("texts", [])][-5:], "emails": emails,
        "application": (ctxs[0].get("application") if ctxs else None) or None,
        "sources": src[:24], "gaps": gaps, "built": cd.iso(now), "fp": fp}


def load(c):
    try:
        return json.loads((OUT / f"{slug(c['id'])}.json").read_text())
    except (OSError, ValueError):
        return None


def save(b):
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / f"{slug(b['id'])}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(b, ensure_ascii=False))
    tmp.replace(p)


def post(briefs):
    secret = os.environ.get("EAGLE_LIVE_WRITE_SECRET", "")
    if not secret:
        try:
            secret = Path(os.environ.get("EAGLE_LIVE_WRITE_SECRET_FILE", "/etc/eagle-live/write-secret")).read_text().strip()
        except OSError:
            secret = ""
    req = urllib.request.Request(EAGLE_LIVE.rstrip("/") + "/calls/briefs", json.dumps({"briefs": briefs}).encode(),
                                 {"Content-Type": "application/json", "X-Eagle-Live-Write": secret})
    try:
        return json.load(urllib.request.urlopen(req, timeout=15))
    except urllib.error.HTTPError as ex:
        if ex.code == 404:   # G1: this Eagle Live has no list endpoint; per-call briefs still reach it through /calls/arm (event_id)
            return {"ok": False, "skipped": "no /calls/briefs on this server (404); per-call arm still carries event_id"}
        raise


def brief_md(b):
    """The brief as the markdown Eagle Live's Brief panel shows (POST /calls/arm)."""
    p = b.get("person") or {}
    who = ", ".join(x for x in (p.get("name"), p.get("role"), b.get("company")) if x)
    out = [f"# {b.get('title', '')}", who] if who else [f"# {b.get('title', '')}"]
    for head, key in (("Goal", "goal"), ("Profile", "profile"), ("History", "history"), ("Last call", "last_call"), ("Ask", "ask")):
        v = b.get(key)
        if v:
            out += ["", f"## {head}"] + ([v] if isinstance(v, str) else [f"- {x}" for x in v])
    if b.get("questions"):
        out += ["", "## Likely questions"] + [f"- **{q['q']}** {q['a']}" for q in b["questions"]]
    return "\n".join(out)


def build_packs(briefs, now):
    """C2: the context pack of each call within T-60 (first build) and again at T-10, written to packs/<event>.json.
    -> {event id: pack id} for every call that has a pack, so the arm carries it. A failed pack never stops the brief."""
    import pack as pk  # noqa: PLC0415
    ids = {}
    for b in briefs:
        try:
            have = pk.load(b["id"])
            if pk.due(b, have, now):
                have = pk.build_pack(b, now)
                pk.save(have)
                print(f"pack built: {b['title']} ({b['id']}) {len(have['chunks'])} chunks")
            if have:
                ids[b["id"]] = have["id"]
        except Exception as ex:  # noqa: BLE001
            print(f"pack FAILED for {b.get('title')!r}: {str(ex)[:300]}", file=sys.stderr)
    return ids


ARM_LEAD = dt.timedelta(minutes=30)


def arm_eagle_live(briefs, now, send=None):
    """Calendar start -> ARMED + brief loaded, never capture (Tyler 12-10: listening starts only when he flips it).
    The call that is in progress or starts within 30 minutes is armed on Eagle Live (POST /calls/arm); nothing starts a call."""
    for b in briefs:
        try:
            start, end = cd.parse(b["start"]), cd.parse(b["end"])
        except (KeyError, ValueError):
            continue
        if start - ARM_LEAD <= now <= end:
            body = {"title": b.get("title", ""), "markdown": brief_md(b)}
            if b.get("pack_id"):   # the Brief tab shows the pack header; the copilot loads packs/<pack_id>.json by the event id
                body["pack_id"] = b["pack_id"]
            if b.get("notes"):   # the invite's own words: Eagle Live reads a no-AI rule there and arms the call off (ask 9452)
                body["notes"] = str(b["notes"])[:4000]
            # the default sender also carries the calendar event id: Eagle Live keys the brief by it and the opened call records it (UTO-13978)
            return (send or (lambda bd: _arm_post({**bd, "event_id": b.get("id", "")})))(body)
    return None


LISTEN_LEAD = dt.timedelta(minutes=3)
_NO_AI = re.compile(r"(?i)\bno[\s-]*(ai|bots?|recording|note[\s-]?taker)s?\b")


def listen_when_call_starts(briefs, now, run=None):
    """Tyler 12-19 (card 2aab7c05): "Eagle refusing to listen in on calls". Listen-only was a switch only Tyler flipped
    (12-05/12-13) and he never did in time, so Eagle heard nothing. Now the call that starts within 3 minutes (or is in progress)
    gets `eagle-listen on <event id>` from this timer, once per call, unless the invite says no AI / no bots / no recording.
    Listen only: the channel stays silent and takes no action (eagle/listen/README.md)."""
    for b in briefs:
        try:
            start, end = cd.parse(b["start"]), cd.parse(b["end"])
        except (KeyError, ValueError):
            continue
        if not (start - LISTEN_LEAD <= now <= end):
            continue
        if _NO_AI.search(str(b.get("notes") or "")):
            return {"skipped": "invite says no AI", "call": b.get("id", "")}
        call = re.sub(r"[^A-Za-z0-9_-]", "", str(b.get("id") or ""))[:64] or "meet-" + start.strftime("%Y%m%dT%H%MZ")
        state = Path(os.environ.get("EAGLE_LISTEN_STATE", str(Path.home() / ".local/state/eagle-listen")))
        if (state / f"armed-{call}").exists():
            return {"already": call}   # armed once; if Tyler switched it off mid-call it stays off
        try:
            if (state / "switch").read_text().strip() == "on" and (state / "call").read_text().strip() == call:
                return {"already": call}
        except OSError:
            pass
        r = (run or (lambda a: subprocess.run(a, capture_output=True, text=True, timeout=60)))(
            [os.environ.get("EAGLE_LISTEN_BIN", "eagle-listen"), "on", call])
        if getattr(r, "returncode", 1) == 0:
            try:
                state.mkdir(parents=True, exist_ok=True)
                (state / f"armed-{call}").write_text(now.isoformat())
            except OSError:
                pass
        return {"listening": call, "rc": getattr(r, "returncode", None), "out": (getattr(r, "stdout", "") or "")[-200:]}
    return None


def _arm_post(body):
    secret = os.environ.get("EAGLE_LIVE_WRITE_SECRET", "")
    if not secret:
        try:
            secret = Path(os.environ.get("EAGLE_LIVE_WRITE_SECRET_FILE", "/etc/eagle-live/write-secret")).read_text().strip()
        except OSError:
            secret = ""
    req = urllib.request.Request(EAGLE_LIVE.rstrip("/") + "/calls/arm", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "X-Eagle-Live-Write": secret})
    return json.load(urllib.request.urlopen(req, timeout=15))


# ------------------------------------------------------------------------------------------------ countdown (UTO-22318)
# Eagle missed Tyler's Patronus interview 12-17 10:15 Cairo: the call sat in "Today's calls" all night and nothing reached him.
# Same loop as arming, no new service: T-60 and T-10 push to his phone (the Eagle Eye FCM path, update-server /notify), and the evening
# before (20:00 Cairo) one card via the cards CLI to Nile for an interview, an assessment, or anything carrying an expiry.
ALERT_STAGES = (("T-60", dt.timedelta(minutes=60)), ("T-10", dt.timedelta(minutes=10)))
CAIRO = "Africa/Cairo"
EVENING_HOUR = 20
NEEDS_EVE_CARD = re.compile(r"(?i)\b(interview|assessment|expires?|deadline|complete by)\b")
ALERT_STATE = Path(os.environ.get("CALLBRIEFS_ALERT_STATE", Path.home() / ".local/state/calls/alerts-sent.json"))
PUSH_URL = os.environ.get("EAGLE_MOBILE_NOTIFY_URL", "http://127.0.0.1:8452/notify")
CARDS_BIN = os.environ.get("CARDS_BIN", str(REPO / "bin/cards"))


def _alert_state():
    try:
        return json.loads(ALERT_STATE.read_text())
    except (OSError, ValueError):
        return {}


def _alert_mark(key):
    st = _alert_state()
    st[key] = now_utc().isoformat()
    ALERT_STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = ALERT_STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1))
    tmp.replace(ALERT_STATE)


def _who(c):
    p = (c.get("people") or [{}])[0]
    return p.get("name") or p.get("email") or ""


def default_push(title, body, tag):
    req = urllib.request.Request(PUSH_URL, json.dumps({"title": title, "body": body, "tag": tag}).encode(), {"Content-Type": "application/json"})
    out = json.load(urllib.request.urlopen(req, timeout=20))
    if not any(r.get("status") == 200 for r in out):
        raise RuntimeError(f"no phone took the push: {out}")
    return out


def default_card(title, question, options):
    cmd = [CARDS_BIN, "post", "--owner", "nile", "--title", title, "--question", question, "--deadline", "12h"]
    for o in options:
        cmd += ["--option", o]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout)[:300])
    return r.stdout.strip()[:200]


def _hm(t):
    from zoneinfo import ZoneInfo
    return t.astimezone(ZoneInfo(CAIRO)).strftime("%a %H:%M Cairo")


def alert_countdown(calls, now, push=None, card=None):
    """calls: normalized calls ({id,start,end,title,where,people,notes}). Returns the list of stages fired; each (call id, stage) fires once."""
    from zoneinfo import ZoneInfo
    push, card, done, fired = push or default_push, card or default_card, _alert_state(), []
    for c in calls:
        start = cd.parse(c["start"]) if isinstance(c["start"], str) else c["start"]
        if now >= start:
            continue
        who, link = _who(c), c.get("where") or "no join link"
        for stage, lead in ALERT_STAGES:
            key = f"{c['id']}|{stage}"
            if key in done or now < start - lead:
                continue
            if stage == "T-60" and now >= start - ALERT_STAGES[1][1]:
                continue   # the pass came late: T-10 covers it, no stale "in 60 min"
            try:
                push(f"{stage}: {c['title']}"[:80], f"{who} at {_hm(start)}. Join: {link}"[:240], f"call-{slug(c['id'])}-{stage}")
                _alert_mark(key)
                done[key] = "1"
                fired.append(key)
                print(f"alerted: {stage} {c['title']} ({c['id']})")
            except Exception as ex:  # noqa: BLE001 - retried next pass
                print(f"alert FAILED {stage} {c['title']!r}: {str(ex)[:200]}", file=sys.stderr)
        key = f"{c['id']}|eve"
        eve = (start.astimezone(ZoneInfo(CAIRO)) - dt.timedelta(days=1)).replace(hour=EVENING_HOUR, minute=0, second=0, microsecond=0)
        if key not in done and now >= eve and NEEDS_EVE_CARD.search(f"{c['title']} {c.get('notes') or ''}"):
            try:
                card(f"Tomorrow: {c['title']}"[:100],
                     f"Recommendation: be ready for {c['title']} with {who or 'the other party'} at {_hm(start)}; phone alerts arrive 60 and 10 minutes before. Join: {link}. Notes: {str(c.get('notes') or '')[:300]}",
                     ["Ready=I will be there; the T-60 and T-10 alerts stay on", "Reschedule=find a new time for this call"])
                _alert_mark(key)
                done[key] = "1"
                fired.append(key)
                print(f"alerted: eve-card {c['title']} ({c['id']})")
            except Exception as ex:  # noqa: BLE001
                print(f"eve card FAILED {c['title']!r}: {str(ex)[:200]}", file=sys.stderr)
    return fired


def run(now=None, only=None, do_post=True, call=cd.http, claude=ask_claude):
    now = now or now_utc()
    calls, errors = all_calls(now, call)
    if errors and not calls:
        print("could not read the calendar: " + "; ".join(errors), file=sys.stderr)
        return 2
    out, built, rc = [], 0, 0
    for c in calls:
        prior = load(c)
        if (only and c["id"] != only) or (not only and prior and built >= MAX_BUILDS):
            if prior:
                out.append(prior)
            continue
        try:
            b = build(c, now, call, claude, None if only else prior)
            if b is not prior:
                built += 1
                save(b)
                print(f"brief built: {c['title']} ({c['id']})")
            out.append(b)
        except Exception as ex:  # noqa: BLE001 - one failed brief must not stop the next
            rc = 1
            print(f"brief FAILED for {c['title']!r}: {str(ex)[:300]}", file=sys.stderr)
            if prior:
                out.append(prior)
    if do_post:
        try:
            alert_countdown(calls, now)
        except Exception as ex:  # noqa: BLE001 - alerts never block briefs
            print(f"alerts FAILED: {str(ex)[:200]}", file=sys.stderr)

    if do_post:   # fleet-tcpbp2: one GitHub issue per call with a Due date, and the T-12h / T-60 / T-10 reminders, from this same timer
        try:
            import call_tracker as ct  # noqa: PLC0415
            print("tracked:", ct.track(calls, now, had_record=lambda c: bool(last_call_notes((c["people"] or [{}])[0]))))
        except Exception as ex:  # noqa: BLE001 - the briefs never depend on GitHub
            print(f"call tracker FAILED: {str(ex)[:200]}", file=sys.stderr)
    packs = build_packs(out, now) if do_post else {}
    notes = {c["id"]: c.get("notes") or "" for c in calls}   # the invite description, current even when the brief is cached
    out = [{**{k: v for k, v in b.items() if k != "fp"}, "notes": notes.get(b.get("id"), b.get("notes", "")),
            **({"pack_id": packs[b["id"]]} if b.get("id") in packs else {})} for b in out]
    if do_post:
        for what, fn in (("posted", lambda: post(out)), ("armed", lambda: arm_eagle_live(out, now)),
                          ("listening", lambda: listen_when_call_starts(out, now))):
            try:   # /calls/briefs may not exist on this Eagle Live; arming must not depend on it
                print(what + ":", fn())
            except Exception as ex:  # noqa: BLE001
                print(f"{what} FAILED: {str(ex)[:200]}", file=sys.stderr)
    else:
        print(json.dumps(out, indent=1, ensure_ascii=False))
    return rc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--event")
    ap.add_argument("--no-post", action="store_true")
    a = ap.parse_args(argv)
    if a.list:
        calls, errors = all_calls(now_utc())
        for c in calls:
            print(json.dumps({"id": c["id"], "start": cd.iso(c["start"]), "title": c["title"], "kind": c["kind"],
                              "people": [p["email"] or p["name"] for p in c["people"]], "cached": load(c) is not None}))
        return 2 if errors and not calls else 0
    return run(only=a.event, do_post=not a.no_post)


if __name__ == "__main__":
    sys.exit(main())
