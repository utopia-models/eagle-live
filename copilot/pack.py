#!/usr/bin/env python3
"""pack.py: the context pack of one call (Calls Copilot design C2, UTO-14019): typed, source-tagged chunks + a ~1.5k-token header.

  packs/<event>.json = {id, event_id, built, kind, header, chunks:[{id, type, tag, text}], sources, calls:[...]}
Chunk types: who (the person, the account), what (the job description of an interview, the plan of a client, the site of a prospect),
history (texts, mail, past events), prior (earlier calls with them: summary, next steps, transcript lines), qa (likely questions with
answers), ask (what to ask), tyler (facts, rates, red lines, bank bullets), story (the STAR stories bank, resume/tyler/prep/*.json).
The copilot loads the pack by the call's event id, puts `header` in the warm system prompt (stable, so it stays cached) and
retrieves the top chunks per question with BM25 (inbound/calls/producer/copilot_core.py).

Built by callbriefs.py on its 10-minute timer: the first time the call is within 60 minutes (T-60), rebuilt at T-10 (after the
brief was rebuilt), armed at T-10..T+end with the pack id. Nothing here sends anything to anyone; a missing source is a gap.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path

REPO = Path(os.environ.get("FLEET_REPO", "/srv/utopia-fleet"))   # Tyler's notes, pricing and bank stay in the fleet repo
# One or more directories (':' separated). callbriefs (architect) writes to the first; the copilot (eagle) and postcall read all of them
# (the architect's state dir is world-readable); record_call writes to the first one it can.
DIRS = [Path(d).expanduser() for d in os.environ.get("CALLS_PACKS_DIR", str(Path.home() / ".local/state/calls/packs")).split(":") if d]
PACKS = DIRS[0]
NOTES = REPO / "resume/tyler/call_notes.yaml"
PRICING = REPO / "docs/pricing/pricing.yaml"
BANK = REPO / "resume/tyler/bank.yaml"
PREP = REPO / "resume/tyler/prep"
HEADER_CHARS = 5000
CHUNK_CHARS = 700
LEAD_FIRST = dt.timedelta(minutes=60)   # T-60: first build
LEAD_FINAL = dt.timedelta(minutes=10)   # T-10: rebuild and arm


def _slug(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(s))[:120]


def _yaml(path):
    try:
        import yaml
        return yaml.safe_load(Path(path).read_text()) or {}
    except Exception:  # noqa: BLE001 - a missing file or yaml is a gap, not a failure
        return {}


def tyler_chunks():
    """Tyler facts (one facts file, the rate from the pricing schema), red lines, bank bullets and the stories bank."""
    f, out = _yaml(NOTES), []
    rate = (_yaml(PRICING).get("hourly") or {}).get("rate_usd")
    if f:
        out.append(("tyler", "facts", f"{f.get('name', 'Tyler Youk')}: {f.get('summary', '')} {f.get('location', '')}; "
                    f"{f.get('work_authorization', '')}. Current job: {f.get('current_job', '')}."))
        out.append(("tyler", "rates", f"Rates: employment (a recruiter or an employer, W-2 or contract) rate floor "
                    f"{f.get('job_rate_floor_usd_hour', 'not set')} USD/h; AI consulting (a client or a prospect) {rate if rate is not None else 'not set'} USD/h."))
        out += [("tyler", "red-line", r) for r in f.get("red_lines") or []]
    for b in (_yaml(BANK).get("bullets") or []):
        if b.get("text"):
            out.append(("tyler", f"bank:{b.get('id', '')}", b["text"]))
    seen = set()
    for pf in sorted(PREP.glob("*.json")):
        try:
            d = json.loads(pf.read_text())
        except (OSError, ValueError):
            continue
        for q in d.get("questions") or []:
            key = q.get("story")
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(("story", f"story:{key}", f"Story: {key}. Typical questions: {q.get('question', '')} Answer (STAR): {q.get('answer_star_60_90s', '')}"))
    return out


def prior_chunks(email, name, calls_log=None, packs_dir=None, exclude=None):
    """Earlier calls with this person: the transcript reference each pack saved after its call (C8), or the postcall summary."""
    out = []
    for p in sorted(q for d in ([packs_dir] if packs_dir else DIRS) for q in d.glob("*.json")):
        try:
            d = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if d.get("event_id") == exclude or not d.get("calls"):
            continue
        if (email and email.lower() in json.dumps(d.get("person") or {}).lower()) or (name and name and name.lower() == str((d.get("person") or {}).get("name", "")).lower()):
            for c in d["calls"][-2:]:
                txt = "; ".join(c.get("summary") or [])
                steps = "; ".join(f"{s.get('owner', '')} {s.get('date', '')} {s.get('what', '')}".strip() for s in c.get("next_steps") or [])
                out.append(("prior", f"call {c.get('date', '')}", f"Call on {c.get('date', '')}: {txt} Next steps: {steps}".strip()))
                for ln in (c.get("lines") or [])[:12]:
                    out.append(("prior", f"call {c.get('date', '')} line", f"{ln.get('speaker', '')}: {ln.get('text', '')}"))
    return out


def _split(text, limit=CHUNK_CHARS):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return [text[i:i + limit] for i in range(0, len(text), limit)] or []


def job_description(app, fetch=None):
    """The JD text of the job Tyler applied for. `fetch(url) -> text` is injected (apply/tools/resume-fetch.sh is the fetch prior art);
    None or a failure -> '' and the pack lists the gap. Only the role and company from the application record are facts."""
    if not app or not fetch:
        return ""
    url = app.get("url") or app.get("job_url") or ""
    if not url:
        return ""
    try:
        return fetch(url) or ""
    except Exception:  # noqa: BLE001
        return ""


def build_pack(brief, now=None, jd_fetch=None, prior=None, tyler=None):
    """The pack of one call from its callbrief (callbriefs.build output) -> dict. `prior`/`tyler` are injectable chunk lists for tests."""
    now = now or dt.datetime.now(dt.timezone.utc)
    p = brief.get("person") or {}
    ch, gaps = [], list(brief.get("gaps") or [])

    def add(typ, tag, text):
        for part in _split(text):
            ch.append({"id": len(ch), "type": typ, "tag": tag, "text": part})

    who = ", ".join(x for x in (p.get("name"), p.get("role"), brief.get("company")) if x)
    if who:
        add("who", "person", f"Call: {brief.get('title', '')}. With {who}. {p.get('email', '')}")
    for x in brief.get("profile") or []:
        add("who", "profile", x)
    app = (brief.get("application") or {})
    if app:
        add("what", "application", f"Tyler applied for {app.get('role', '')} at {app.get('company', '')} ({app.get('applied_at', '')[:10]}).")
    jd = job_description(app, jd_fetch)
    if jd:
        add("what", "job-description", jd)
    elif app:
        gaps.append("no job description text")
    if brief.get("goal"):
        add("what", "goal", "Goal of the call: " + brief["goal"])
    for h in brief.get("history") or []:
        add("history", "history", h)
    for h in brief.get("last_call") or []:
        add("prior", "last-call", h)
    for m in brief.get("texts") or []:
        add("history", "text", f"{m.get('at', '')} {m.get('dir', '')}: {m.get('text', '')}")
    for m in brief.get("emails") or []:
        add("history", "mail", f"{m.get('at', '')} {m.get('dir', '')}: {m.get('subject', '')} {m.get('snippet', '')}")
    for q in brief.get("questions") or []:
        add("qa", "likely-question", f"Q: {q.get('q', '')} A: {q.get('a', '')}")
    for a in brief.get("ask") or []:
        add("ask", "ask", a)
    pr = prior if prior is not None else prior_chunks(p.get("email", ""), p.get("name", ""), exclude=brief.get("id"))
    for typ, tag, text in pr:
        add(typ, tag, text)
    for typ, tag, text in (tyler if tyler is not None else tyler_chunks()):
        add(typ, tag, text)
    header = make_header(brief, who)
    fp = hashlib.sha256(json.dumps([header, [c["text"] for c in ch]], ensure_ascii=False).encode()).hexdigest()[:16]
    return {"id": _slug(brief.get("id", "")), "event_id": brief.get("id", ""), "title": brief.get("title", ""), "start": brief.get("start", ""),
            "kind": brief.get("kind", ""), "person": {"name": p.get("name", ""), "email": p.get("email", "")}, "company": brief.get("company", ""),
            "built": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "header": header, "chunks": ch, "gaps": gaps, "sources": brief.get("sources") or [],
            "calls": [], "fp": fp, "brief_fp": brief.get("fp")}


def make_header(brief, who=""):
    """~1.5k tokens: who, goal, six likely Q&As, three asks. Stable for the whole call (the warm system prompt holds it)."""
    out = [f"CALL: {brief.get('title', '')} at {brief.get('start', '')}", f"WHO: {who}" if who else ""]
    if brief.get("goal"):
        out.append("GOAL: " + brief["goal"])
    out += ["PROFILE: " + x for x in (brief.get("profile") or [])[:3]]
    out += [f"LIKELY Q: {q.get('q', '')} -> {q.get('a', '')}" for q in (brief.get("questions") or [])[:6]]
    out += ["ASK: " + a for a in (brief.get("ask") or [])[:3]]
    return "\n".join(x for x in out if x)[:HEADER_CHARS]


def path(event_id, packs_dir=None):
    return (packs_dir or PACKS) / (_slug(str(event_id).split(":", 1)[-1]) + ".json")


def load(event_id, packs_dir=None):
    for d in ([packs_dir] if packs_dir else DIRS):
        try:
            return json.loads(path(event_id, d).read_text())
        except (OSError, ValueError):
            continue
    return None


def save(pk, packs_dir=None):
    d = packs_dir or PACKS
    d.mkdir(parents=True, exist_ok=True)
    p = path(pk["event_id"], d)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(pk, ensure_ascii=False))
    tmp.replace(p)
    return p


def due(brief, prior_pack, now):
    """True when this call's pack should be (re)built now: first time within T-60, again at T-10 (the pack is older than the
    T-10 mark), or when the brief's inputs changed. A call that already started keeps its pack (the copilot may be reading it)."""
    try:
        start = dt.datetime.fromisoformat(str(brief["start"]).replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return False
    left = start - now
    if left > LEAD_FIRST or now > start + dt.timedelta(minutes=5):
        return False
    if not prior_pack:
        return True
    built = dt.datetime.fromisoformat(prior_pack["built"].replace("Z", "+00:00"))
    return (left <= LEAD_FINAL and built < start - LEAD_FINAL) or prior_pack.get("brief_fp") not in (None, brief.get("fp"))


def record_call(event_id, lines, summary, next_steps, call_date, packs_dir=None):
    """C8: save the finished call into the pack (transcript reference + summary + next steps), so the next call's 'prior calls' chunks have it.
    Creates a minimal pack when none exists. Returns the pack path."""
    pk = load(event_id, packs_dir) or {"id": _slug(event_id), "event_id": event_id, "header": "", "chunks": [], "calls": [], "person": {}}
    keep = [{"speaker": l.get("speaker"), "text": l.get("text")} for l in lines if l.get("speaker") == "THEM" and (l.get("text") or "").strip()][:40]
    pk.setdefault("calls", [])
    pk["calls"] = [c for c in pk["calls"] if c.get("date") != call_date] + [{"date": call_date, "summary": summary, "next_steps": next_steps, "lines": keep,
                                                                                 "line_count": len(lines)}]
    return save(pk, packs_dir)


if __name__ == "__main__":   # pack.py <callbrief.json> -> the pack as JSON (no write); a smoke test of a cached brief
    b = json.load(open(sys.argv[1]))
    print(json.dumps(build_pack(b), indent=1, ensure_ascii=False)[:4000])
