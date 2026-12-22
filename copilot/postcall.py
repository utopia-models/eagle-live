#!/usr/bin/env python3
"""postcall.py: the post-call summary and next steps, attached to the client's row (fleet#4662 acceptance 3, UTO-6478).

When `calls stop` runs, this reads the call's transcript lines (the `ev: line` rows of the calls producer log,
inbound/calls/producer/calls_producer.py) plus the pre-call brief (eagle/copilot/precall.py), asks one `claude -p --model sonnet`
turn on a seatd seat (same spawn as answer.py) for at most 5 summary bullets and next steps with an owner and a date each, and
attaches them to the company's Eagle Eye row: a `call_postcall` row in fleet.events carrying the same row keys
(account:/item:/deal:/person:/name:) that eagle/ui/upcoming_calls.py gives the upcoming-call card, so the row that showed the
call coming now shows what came of it. Text only; nothing is sent to anyone.

  postcall.py [--log F] [--brief F] [--since TS] [--dry-run] [--json]
    --log    calls log (default $CALLS_LOG or ~/.local/state/calls/calls.jsonl)
    --brief  pre-call brief JSON (precall.py --json); without it the summary is built from the transcript alone and says so
    --since  only log rows at or after this epoch (calls stop passes the call's start); default: the last call, i.e. the rows
             after the last gap of 6 hours
    --dry-run  print the result, write nothing
Exit 0 with {"skipped": "..."} when the log holds no transcript lines: no call, no summary, no invented one.
"""
import re
import hashlib
import argparse, datetime as dt, json, os, sys
from pathlib import Path

REPO = Path(os.environ.get("FLEET_REPO", "/srv/utopia-fleet"))   # connectors (answer, call_log, crm, upcoming_calls) stay in the fleet repo
sys.path.insert(0, str(REPO / "eagle" / "copilot"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
MODEL = "sonnet"
LOG = os.environ.get("CALLS_LOG", os.path.expanduser("~/.local/state/calls/calls.jsonl"))
GAP = 6 * 3600
MAX_BULLETS = 5
MAX_TRANSCRIPT_CHARS = 60000

SYSTEM = """You write the after-call note for Tyler. Use only the transcript and the pre-call brief below; do not guess.
Reply with exactly this and nothing else:
SUMMARY:
- at most 5 bullets, each one line of what was said or decided
NEXT STEPS:
- <owner> | <date YYYY-MM-DD, or "none stated"> | <what>
The owner is "Tyler" or the other person's name. Take dates only from the transcript (resolve "Friday" against the call date
given); if none was said write "none stated". If nothing was agreed, write "- none agreed" under NEXT STEPS.

"""


def read_lines(path, since=None):
    """Transcript lines of the last call: final `line` rows, THEM/ME, after `since` or after the last gap of GAP seconds."""
    rows = []
    for l in Path(path).read_text(errors="replace").splitlines() if Path(path).exists() else []:
        try:
            r = json.loads(l)
        except ValueError:
            continue
        if r.get("ev") == "line" and r.get("text"):
            rows.append(r)
    if since is not None:
        return [r for r in rows if r.get("ts", 0) >= since]
    out = []
    for r in rows:
        if out and r.get("ts", 0) - out[-1].get("ts", 0) > GAP:
            out = []
        out.append(r)
    return out


def transcript_text(lines):
    t = "\n".join(f"{r.get('speaker', '?')}: {r['text']}" for r in lines)
    return t[-MAX_TRANSCRIPT_CHARS:]


def call_date(lines):
    return dt.datetime.fromtimestamp(lines[0].get("ts", 0), dt.timezone.utc).strftime("%Y-%m-%d")


def prompt(lines, brief):
    b = json.dumps(brief, indent=1) if brief else "(no pre-call brief for this call)"
    return f"{SYSTEM}CALL DATE: {call_date(lines)}\n\nPRE-CALL BRIEF:\n{b}\n\nTRANSCRIPT:\n{transcript_text(lines)}\n"


def parse(text):
    """The model's reply to {summary: [<=5 bullets], next_steps: [{owner, date, what}]}. Tolerates stray text."""
    summary, steps, sec = [], [], None
    for line in text.splitlines():
        s = line.strip()
        low = s.lower().rstrip(":").replace("_", " ")
        if low.startswith("summary"):
            sec = "s"; continue
        if low.startswith("next step"):
            sec = "n"; continue
        if not s.startswith(("-", "*", "•")) or sec is None:
            continue
        item = s.lstrip("-*• ").strip()
        if sec == "s":
            summary.append(item)
        elif item.lower().startswith("none"):
            continue
        else:
            parts = [p.strip() for p in item.split("|", 2)]
            if len(parts) == 3:
                steps.append({"owner": parts[0], "date": parts[1], "what": parts[2]})
            else:
                steps.append({"owner": "", "date": "none stated", "what": item})
    return {"summary": summary[:MAX_BULLETS], "next_steps": steps}


def run_claude(text, spawn=None):
    """One sonnet turn on a seatd seat (answer.seat_spawn), no tools, no session. Returns the reply text."""
    import answer
    cmd = ["claude", "-p", "--model", MODEL, "--setting-sources", "", "--tools", "", "--no-session-persistence",
           "--output-format", "text"]
    p, seat = (spawn or answer.seat_spawn)(cmd)
    out, _ = p.communicate(text, timeout=180)
    if p.returncode:
        raise RuntimeError(f"claude exited {p.returncode} on seat {seat}")
    return out


def summarize(lines, brief, runner=run_claude):
    res = parse(runner(prompt(lines, brief)))
    if not res["summary"]:
        raise RuntimeError("model returned no summary bullets")
    res.update(lines=len(lines), call_date=call_date(lines), model=MODEL, brief_used=bool(brief))
    return res


def row_keys(brief, fleet_dsn=None, eagle_dsn=None):
    """The Eagle Eye row keys of the call's company: the booking for the attendee's email, linked as the upcoming-call card is."""
    import psycopg
    sys.path.insert(0, str(REPO / "eagle" / "ui"))
    import upcoming_calls as U
    person = (brief or {}).get("person") or {}
    email = (person.get("email") or "").lower()
    call = {"chain": "", "email": email or None, "name": person.get("name") or None, "company": (brief or {}).get("company") or None, "phone": None}
    if email:
        with psycopg.connect(fleet_dsn or U.FLEET_DSN, autocommit=True) as fc:
            r = fc.execute("select payload from fleet.events where kind = 'booking_event' and lower(payload->'state'->>'email') = %s"
                           " order by id desc limit 1", (email,)).fetchone()
        if r:
            call["chain"] = r[0].get("chain") or ""
            call["phone"] = (r[0].get("state") or {}).get("phone")
            call["company"] = call["company"] or (r[0].get("state") or {}).get("company")
    with psycopg.connect(eagle_dsn or U.EAGLE_DSN, autocommit=True) as ec:
        U.link([call], ec)
    return {"chain": call["chain"], "view": call.get("view"), "keys": call.get("keys", []), "row": call.get("row")}


def attach(result, brief, fleet_dsn=None, link=None):
    """Append the summary to fleet.events as `call_postcall` with the row keys. Idempotent per (company, call_date, lines)."""
    import psycopg
    link = link or row_keys(brief, fleet_dsn)
    payload = {"by": "postcall", "company": (brief or {}).get("company"), "person": ((brief or {}).get("person") or {}).get("name"),
               **link, "summary": result["summary"], "next_steps": result["next_steps"], "call_date": result["call_date"],
               "lines": result["lines"]}
    import upcoming_calls as U  # row_keys put eagle/ui on the path; `link` injected in tests never reaches here
    with psycopg.connect(fleet_dsn or U.FLEET_DSN, autocommit=True) as fc:
        if fc.execute("select 1 from fleet.events where kind = 'call_postcall' and payload->>'call_date' = %s and payload->>'lines' = %s"
                      " and payload->>'company' is not distinct from %s limit 1", (payload["call_date"], str(payload["lines"]), payload["company"])).fetchone():
            return {"ok": True, "unchanged": True, **payload}
        fc.execute("insert into fleet.events(kind, payload) values ('call_postcall', %s::jsonb)", (json.dumps(payload),))
    return {"ok": True, **payload}


def eagle_eye(lines, res, brief, attached=None):
    """Tyler 12-11: the live call lands on the person's Eagle Eye account as a `call` touch (inbound/calls/call_log.py), idempotent
    on the call's first line. The account is the row key `account:<id>` the summary was attached with, else the brief's email / name."""
    sys.path.insert(0, str(REPO / "inbound" / "calls"))
    import call_log
    person = (brief or {}).get("person") or {}
    acct = next((k.split(":", 1)[1] for k in (attached or {}).get("keys", []) if str(k).startswith("account:")), None)
    t0, t1 = lines[0].get("ts", 0), lines[-1].get("ts", 0)
    who = person.get("name") or (brief or {}).get("company") or "a call"
    steps = [f"Next: {x['owner']} ({x['date']}): {x['what']}" for x in res.get("next_steps", [])]
    return call_log.record({"id": f"live-{int(t0)}", "title": "Call with " + who, "start": dt.datetime.fromtimestamp(t0, dt.timezone.utc),
                            "end": dt.datetime.fromtimestamp(max(t1, t0), dt.timezone.utc), "account": acct,
                            "emails": [person["email"]] if person.get("email") else [], "names": [who],
                            "lines": (res["summary"] + steps)[:5], "transcript": transcript_text(lines), "source": "postcall"})


def _key(res, brief, lines):
    first = (lines[0].get("ts") if lines else 0) or 0
    return hashlib.sha1(f"{(brief or {}).get('id', '')}|{res.get('call_date')}|{int(first)}".encode()).hexdigest()[:10]


def _due(date):
    """A step's date -> Twenty's dueAt, or None when it is not an ISO date ('none stated', 'next week')."""
    m = re.match(r"^\s*(\d{4}-\d{2}-\d{2})", str(date or ""))
    return m.group(1) + "T17:00:00.000Z" if m else None


def twenty_note_and_tasks(res, brief, lines, crm=None):
    """C8 (UTO-14019): the call's note on the person's Twenty record, plus one task per next step Tyler owns (the others go in the note).
    Idempotent on a key derived from the call (re-running postcall adds nothing). The person is found by the brief's email; no
    person or no Twenty -> {"ok": False, "skipped": why}: the summary and the Eagle Eye touch never wait on it."""
    person = (brief or {}).get("person") or {}
    email = (person.get("email") or "").strip()
    if not email:
        return {"ok": False, "skipped": "no attendee email in the brief"}
    if crm is None:
        sys.path.insert(0, str(REPO / "inbound" / "crm"))
        import crm  # noqa: PLC0415
    p = crm.find_person(email)
    if not p:
        return {"ok": False, "skipped": f"{email} is not in Twenty"}
    pid, key = p["id"], _key(res, brief, lines)
    day = (res.get("call_date") or "")[:10]
    steps = res.get("next_steps") or []
    body = ["Call " + day + (f" with {person.get('name')}" if person.get("name") else "") + " (live copilot, auto-written from the transcript)", ""]
    body += [f"- {b}" for b in res.get("summary") or []]
    if steps:
        body += ["", "Next steps:"] + [f"- {x['owner'] or '?'} ({x['date']}): {x['what']}" for x in steps]
    title = f"[postcall] Call {day} · {key}"
    out = {"ok": True, "person": pid, "key": key, "note": None, "tasks": []}
    if not crm._list("notes", f'title[like]:{crm._q("%" + key + "%")}', 5):
        n = crm._create("notes", "note", {"title": title, "bodyV2": {"markdown": "\n".join(body)}})
        crm._create("noteTargets", "noteTarget", {"noteId": n["id"], "targetPersonId": pid})
        out["note"] = n["id"]
    for i, x in enumerate(steps):
        if (x.get("owner") or "").strip().lower() not in ("tyler", "me", "tyler youk", ""):
            continue
        ttl = f"[postcall] {x['what'][:90]} · {key}-{i}"
        if crm._list("tasks", f'title[like]:{crm._q("%" + key + "-" + str(i) + "%")}', 5):
            continue
        rec = {"title": ttl, "bodyV2": {"markdown": f"From the call on {day}. Due: {x['date']}."}, "status": "TODO"}
        if _due(x["date"]):
            rec["dueAt"] = _due(x["date"])
        t = crm._create("tasks", "task", rec)
        crm._create("taskTargets", "taskTarget", {"taskId": t["id"], "targetPersonId": pid})
        out["tasks"].append(t["id"])
    return out


def into_pack(res, brief, lines, packs_dir=None):
    """C8: the finished call goes back into the pack (summary, next steps, THEM lines), so the next call's 'prior calls' chunks have it."""
    import pack  # noqa: PLC0415
    eid = (brief or {}).get("id") or ""
    if not eid:
        return {"ok": False, "skipped": "no event id in the brief"}
    p = pack.record_call(eid, lines, res.get("summary") or [], res.get("next_steps") or [], (res.get("call_date") or "")[:10], packs_dir)
    return {"ok": True, "pack": str(p)}


def gap_list(lines, cards, path=None):
    """C8: the questions THEM asked whose card Tyler did not use (or that got none) -> one JSON line each in the stories-bank gap list
    (resume/tyler/prep/gaps.jsonl), so the next prep pack gets a story for them. `cards`: calls.jsonl rows ev=card (+ ev=used)."""
    used = {c.get("asked") for c in cards if c.get("ev") == "used"}
    asked = [c for c in cards if c.get("ev") == "card" and c.get("kind") != "objection"]
    gaps = [c for c in asked if c.get("asked") not in used and (c.get("confidence") == "low" or not c.get("source"))]
    if not gaps:
        return {"ok": True, "gaps": 0}
    path = Path(path or os.environ.get("CALLS_GAPS", REPO / "resume/tyler/prep/gaps.jsonl"))
    day = dt.datetime.fromtimestamp(lines[0].get("ts", 0), dt.timezone.utc).strftime("%Y-%m-%d") if lines else ""
    seen = set()
    try:
        seen = {json.loads(l).get("q") for l in path.read_text().splitlines() if l.strip()}
    except (OSError, ValueError):
        pass
    new = [{"date": day, "q": c["asked"], "confidence": c.get("confidence"), "source": c.get("source", "none")} for c in gaps if c.get("asked") not in seen]
    if new:
        with open(path, "a") as f:
            f.write("".join(json.dumps(r) + "\n" for r in new))
    return {"ok": True, "gaps": len(new), "path": str(path)}


def read_rows(path, since=None):
    out = []
    try:
        for l in open(path):
            try:
                d = json.loads(l)
            except ValueError:
                continue
            if d.get("ev") in ("card", "used") and (since is None or d.get("ts", 0) >= since):
                out.append(d)
    except OSError:
        pass
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--log", default=LOG)
    ap.add_argument("--brief")
    ap.add_argument("--since", type=float)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    lines = read_lines(a.log, a.since)
    if not lines:
        print(json.dumps({"skipped": "no transcript lines in " + a.log}))
        return 0
    brief = json.load(open(a.brief)) if a.brief and os.path.exists(a.brief) else None
    res = summarize(lines, brief)
    if not a.dry_run:
        try:
            res["attached"] = attach(res, brief)
        except Exception as e:  # the summary still prints: a row we cannot reach must not lose the note
            res["attached"] = {"ok": False, "error": str(e)[:200]}
        try:
            res["eagle_eye"] = eagle_eye(lines, res, brief, res["attached"])
        except Exception as e:  # noqa: BLE001 — the account page is a copy of the note, never the reason it is lost
            res["eagle_eye"] = {"ok": False, "error": str(e)[:200]}
        for name, fn in (("twenty", lambda: twenty_note_and_tasks(res, brief, lines)), ("pack", lambda: into_pack(res, brief, lines)),
                         ("gaps", lambda: gap_list(lines, read_rows(a.log, lines[0].get("ts"))))):
            try:   # each write-back is a copy of the note: one failing never loses the others or the summary
                res[name] = fn()
            except Exception as e:  # noqa: BLE001
                res[name] = {"ok": False, "error": str(e)[:200]}
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
