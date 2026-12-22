"""producer.py: the parts of the fleet's inbound/calls/producer/calls_producer.py that the Kimi copilot uses (state polling and posting to Eagle Live,
the question gate wrappers, card prompt and parser, BM25 pack notes, Tyler's profile). Copied unchanged from calls_producer.py (the retired Claude
producer is not copied: nothing here starts `claude`); only the paths changed: FLEET_REPO (default /srv/utopia-fleet) holds resume/tyler and
docs/pricing, and the context packs stay under ~/.local/state/calls/packs."""
import asyncio, datetime as dt, json, os, re, sys, time, urllib.request, zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import core  # noqa: E402  gate, BM25 retriever, pack reader (UTO-14019)
import callstate  # noqa: E402  the call-state layer L3 (UTO-17290)

CALL_STATE = os.environ.get("CALLS_STATE", "1") != "0"   # CALLS_STATE=0 turns the call-state section off


VIZ = os.environ.get("EAGLE_LIVE_URL", "http://127.0.0.1:18787")


SECRET_FILE = os.environ.get("EAGLE_LIVE_SECRET_FILE", "/etc/eagle-live/write-secret")


LOG = os.environ.get("CALLS_LOG", os.path.expanduser("~/.local/state/calls/calls.jsonl"))


def log(**kw):
    kw["ts"] = round(time.time(), 3)
    line = json.dumps(kw)
    print(line, flush=True)
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _secret():
    with open(SECRET_FILE) as f:
        return f.read().strip()


def post(path, body):
    req = urllib.request.Request(VIZ + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Eagle-Live-Write": _secret()})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read() or b"{}")


def get_state():
    with urllib.request.urlopen(VIZ + "/calls/state", timeout=5) as r:
        return json.loads(r.read())


def wait_state(since, timeout=1.0):
    """GET /calls/wait: the state, returned the moment the call changes after `since` (a push), or after `timeout` s."""
    with urllib.request.urlopen(f"{VIZ}/calls/wait?since={since}&timeout={timeout}", timeout=timeout + 5) as r:
        return json.loads(r.read())


async def apost(path, body):
    try:
        return await asyncio.to_thread(post, path, body)
    except Exception as e:  # never die on one failed post
        log(ev="post_error", path=path, err=str(e)[:200])


WORD = re.compile(r"[a-z0-9']+")


REPO = os.environ.get("FLEET_REPO", "/srv/utopia-fleet")   # the fleet checkout: Tyler's notes (resume/tyler), pricing, and the connectors


INTERVIEW_BRIEF = os.environ.get("CALLS_INTERVIEW_BRIEF", os.path.expanduser("~/.local/state/calls/interview_brief.md"))


def interview_text():
    """The interview brief `calls start` wrote for an AI-eval interview (eagle/copilot/interview_brief.py, UTO-13968), or ''."""
    try:
        return open(INTERVIEW_BRIEF).read().strip()
    except OSError:
        return booked_interview_text()


def booked_interview_text(now=None):
    """UTO-23251: the brief interview_prep.sync wrote for a booked interview/call whose start is within the next 30 min or began up to 20 min ago, or ''."""
    import datetime as _dt, glob
    now = now or _dt.datetime.now(_dt.timezone.utc)
    d = os.environ.get("EAGLE_INTERVIEW_BRIEFS", os.path.expanduser("~/.local/state/calls/interview_briefs"))
    for f in sorted(glob.glob(os.path.join(d, "*.json"))):
        try:
            st = _dt.datetime.fromisoformat(json.load(open(f))["start"].replace("Z", "+00:00"))
            if _dt.timedelta(minutes=-20) <= st - now <= _dt.timedelta(minutes=30):
                return open(f[:-5] + ".md").read().strip()
        except (OSError, ValueError, KeyError):
            continue
    return ""


NOTES_FILE = os.environ.get("CALLS_NOTES", os.path.join(REPO, "resume/tyler/call_notes.yaml"))


PRICING_FILE = os.path.join(REPO, "docs/pricing/pricing.yaml")


def facts():
    """Tyler's notes from the one notes file (resume/tyler/call_notes.yaml), the AI consulting rate from the pricing schema."""
    import yaml
    f = yaml.safe_load(open(NOTES_FILE)) or {}
    try:
        h = (yaml.safe_load(open(PRICING_FILE)) or {}).get("hourly") or {}
        f["consulting_rate_usd_hour"] = h.get("rate_usd")
    except OSError as e:
        log(ev="profile_error", err=f"pricing: {e}"[:200])
    return f


def _usd(n):
    return f"${n:g}/h" if isinstance(n, (int, float)) else "not set"


def profile_fixed():
    f = facts()
    lines = [f"TYLER PROFILE (TYLER'S FACTS): {f.get('summary', '')} {f.get('location', '')}; {f.get('work_authorization', '')}.",
             f"Current job: {f.get('current_job', '')}.",
             f"Rates: employment (recruiter or employer, W-2 or contract) rate floor {_usd(f.get('job_rate_floor_usd_hour'))}; "
             f"AI consulting (a client or a prospect) {_usd(f.get('consulting_rate_usd_hour'))}."]
    lines += [f"Red line: {r}" for r in f.get("red_lines") or []]
    return "\n".join(lines)


def profile_text():
    """Tyler's profile: the facts file plus the current role's bullets from resume/tyler/bank.yaml."""
    try:
        out = [profile_fixed()]
    except Exception as e:  # no yaml or no facts file: say so in the log, keep the minimum red lines
        log(ev="profile_error", err=str(e)[:200])
        out = ["TYLER PROFILE: US-based remote engineer, Fairfax VA, authorized to work in the US. Current job: Kratos. "
               "Never name Utopia as an employer; never mention Egypt or Cairo."]
    try:
        import yaml
        bank = yaml.safe_load(open(os.path.join(REPO, "resume/tyler/bank.yaml")))
        n = 0
        for b in bank.get("bullets") or []:
            if b.get("role") == "master-kratos-defense-security" and b.get("text") and n < 6:
                out.append("- " + b["text"][:240]); n += 1
    except Exception as e:  # no yaml or no bank: the fixed facts still work
        log(ev="profile_error", err=str(e)[:200])
    return "\n".join(out)


def context_text(st):
    """Per-card context: the call's own brief (MCP set_brief) first, then the calendar callbrief, then Tyler's profile."""
    parts = []
    if (st.get("brief") or "").strip():   # /calls/state returns the open call's own brief (UTO-13978: never another call's, no fixed files)
        parts.append("LIVE CALL BRIEF (set for this call):\n" + st["brief"].strip()[:3000])
    else:
        return ""
    parts.append(profile_text())
    return "\n\n".join(parts)


NOT_IN_BRIEF = re.compile(r"^\s*not in the brief", re.I)


def fix_say(card):
    """Never ship 'Not in the brief' as the say line: a concrete first-person fallback keeps the panel useful."""
    if NOT_IN_BRIEF.match(card["say"]):
        card["say"] = "Happy to get into that. In short, I'm a US-based backend and infrastructure engineer, at Kratos now, and I'd be glad to go deeper on whichever part matters most."
    return card


def trigger_kind(text, final=True):
    """'question' or 'objection' for a THEM line that deserves its own card, else None (copilot_core: lines under 4 words,
    backchannel and statements get none; a question wins over an objection)."""
    return core.trigger_kind(text, final)


STOP = set("a an the and or but so to of in on at for with about is are was were be been it its this that you your i we our "
           "me my do does did can could would will should have has had just like um uh okay ok yeah well really".split())


def content_words(text):
    """Content words, lightly stemmed (works -> work), for comparing two questions."""
    out = set()
    for w in WORD.findall((text or "").lower()):
        if w in STOP:
            continue
        out.add(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def is_repeat(text, recent, now=None, window=90.0, min_overlap=0.8):
    """True when `text` asks what a card already answered in the last `window` s: at least 3 content words and >= 80% of
    the shorter question's words in the other one. STT often re-hears a question, or the other side repeats it shorter;
    one card is enough."""
    now = now or time.time()
    w = content_words(text)
    if len(w) < 3:
        return False
    for t, other in recent:
        if now - t <= window and len(other) >= 3 and len(w & other) / min(len(w), len(other)) >= min_overlap:
            return True
    return False


OWN_VOICE_NEIGHBOURS = 8   # ME lines within this many lines either side of a THEM line can be the same words scored as THEM


def own_voice(line, transcript):
    """True when this THEM line is, nearly word for word, a ME line within a few lines either way: Tyler's own voice
    mis-scored as THEM (12-11; symmetric 12-19 because the THEM decode worker can finish before the ME worker)."""
    w = set(core.words(line.get("text")))
    if len(w) < 3:
        return False
    idx = next((i for i, l in enumerate(transcript) if l is line or (l.get("id") is not None and l.get("id") == line.get("id")
                                                                      and l.get("speaker") == line.get("speaker"))), None)
    if idx is None:
        return False
    t0 = float(line.get("t") or 0)
    near = transcript[max(0, idx - OWN_VOICE_NEIGHBOURS): idx] + transcript[idx + 1: idx + 1 + OWN_VOICE_NEIGHBOURS]
    for l in near:
        if l.get("speaker") != "ME":
            continue
        if t0 and l.get("t") and abs(float(l["t"]) - t0) > 25.0:
            continue
        o = set(core.words(l.get("text")))
        if o and len(w & o) / min(len(w), len(o)) >= 0.6:
            return True
    return False


def pending_questions(transcript, answered, limit=3):
    """The THEM questions and objections with no card yet, oldest first; only the newest `limit` (a backlog after an outage is not
    replayed line by line). A final line counts; an interim counts early once it already holds a complete question (copilot_core:
    >= 8 words or a '?'), and the repeat check drops the final that confirms it. Tyler's own voice scored as THEM gets none."""
    out = [l for l in transcript if l.get("speaker") == "THEM" and (l.get("text") or "").strip()
           and (l.get("id"), l.get("text")) not in answered and trigger_kind(l["text"], bool(l.get("final")))
           and not own_voice(l, transcript)]
    return out[-limit:]


def parse_card(raw):
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    if not all(isinstance(d.get(k), str) and d[k].strip() for k in ("asked", "say", "next")):
        return None
    card = {k: d[k].strip() for k in ("asked", "say", "next")}
    if isinstance(d.get("source"), str) and d["source"].strip().lower() not in ("", "none"):
        card["source"] = d["source"].strip()[:300]
    c = str(d.get("confidence") or "").strip().lower()
    card["confidence"] = c if c in ("high", "medium", "low") else ("high" if card.get("source") else "low")
    return card


PRIMED_LINES = int(os.environ.get("CALLS_PRIMED_LINES", "6"))   # lean turns (UTO-14019): the question + the last 6 lines + the top-k chunks


def card_prompt(st, line, with_context=True, kind=None, notes=""):
    """The prompt for one card: the transcript up to and including the THEM line, and that line named. The call context
    (brief + profile) is included only when the warm model does not hold it yet (with_context): after that each card
    sends only the latest PRIMED_LINES lines, so the prompt stays small and the answer starts sooner."""
    tr = st.get("transcript") or []
    upto = [l for l in tr if l.get("id") is None or line.get("id") is None or l["id"] <= line["id"]] or tr
    convo = "\n".join(f"{l['speaker']}: {l['text']}" for l in upto[-(30 if with_context else PRIMED_LINES):] if l.get("text"))
    prev = "\n".join(f"- asked: {c.get('asked')} | say: {c.get('say')} | next: {c.get('next')}" for c in (st.get("cards") or [])[-2:])
    head = (f"CALL CONTEXT (keep it for this whole call; it replaces any earlier CALL CONTEXT):\n{context_text(st)}\n\n"
            if with_context else "")
    rel = f"RELEVANT NOTES FROM THIS CALL'S PACK (top matches for the question):\n{notes}\n\n" if notes else ""
    cs = state_text(st, upto) if CALL_STATE else ""
    rel += (f"CALL STATE SO FAR (derived from this call; do not repeat what Tyler already said, steer to the goals still to cover):"
            f"\n{cs}\n\n") if cs else ""
    what = "OBJECTION" if (kind or trigger_kind(line.get("text"))) == "objection" else "question/point"
    return (f"{head}CALL: {st.get('title','')}\nTRANSCRIPT (latest last):\n{convo}\n\nPREVIOUS CARDS:\n{prev or '(none)'}\n\n{rel}"
            f"Answer this THEM {what}: \"{line['text']}\". JSON only.")


def state_text(st, upto=None):
    """The call-state layer (callstate.py) for this card: what was said, asked, answered, objected and committed so far."""
    try:
        return callstate.text(callstate.reduce(upto if upto is not None else st.get("transcript") or [], st.get("cards"),
                                               st.get("brief") or ""))
    except Exception as e:   # the state is a help, never a reason to drop a card
        log(ev="state_error", err=str(e)[:200])
        return ""


TOP_K = int(os.environ.get("CALLS_TOP_K", "4"))


_PACKS = {}   # event id -> (pack, BM25 over its chunks)


def pack_for(st):
    """The context pack of the open call (packs/<event>.json from callbriefs, eagle/copilot/pack.py), cached with its BM25 index."""
    eid = st.get("event_id") or ""
    if not eid:
        return None, None
    hit = _PACKS.get(eid)
    if hit is None or time.time() - hit[2] > 60:   # re-read each minute: the T-10 rebuild lands while the copilot runs
        pk = core.load_pack(eid)
        hit = (pk, core.BM25([c.get("text", "") for c in pk.get("chunks") or []]) if pk else None, time.time())
        _PACKS[eid] = hit
    return hit[0], hit[1]


def pack_notes(st, line):
    """The top TOP_K pack chunks for the THEM line (BM25), as text for the turn -> (text, count). '' when the call has no pack."""
    pk, bm = pack_for(st)
    if not pk:
        return "", 0
    got = core.retrieve(pk.get("chunks") or [], line.get("text") or "", TOP_K, bm)
    return core.chunks_text(got), len(got)


