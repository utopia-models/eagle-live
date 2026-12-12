"""T8 call policy: the mode a call gets, the ask detector, and the build-job spec an ask becomes (UTO-11766).

Modes: full (cards + build lane), listen+build, notes-only, off. Pure functions; vizier.py wires them to /calls/policy and /calls/ask.
Every call carries an assistance setting (cards / listen / off, UTO-15596): its default is `off` when the call bars AI (bars_ai, an
interview venue) and `cards` (full) otherwise, so a started call is full. The user lowers it freely and raises it only after a
logged one-line notice (decide(requested=..., notice_ack=True)). Before a call starts, client/prospect contacts plan `full` and others
`notes-only`.

Tenant settings (UTO-12635): nothing here names one company's domain, contacts or build lane. Read at call time from the
environment (or `vizier.env` through `vizier.py --config`):
  VIZIER_BUILD_DOMAIN   the domain a build preview's sandbox subdomain sits under. Unset: `localhost`, so the default preview
                        is `<slug>.localhost` on the user's own machine (browsers resolve *.localhost to loopback).
  VIZIER_BUILD_CAP_USD  the spend cap a build job carries (default 25).
  VIZIER_BUILD_LANE     who runs a build job. Unset or `none`: nobody; the job is only read back on the Calls panel.
                        `module:/path/pack.py` (or a bare .py path): a connector pack with build_job(job) -> job, called with
                        the scoped job and returning it (it may set `lane`, `sandbox`, `dispatched`, ...). A tenant keeps its
                        pack in its own repo; see examples/connector-pack/build_lane.py.
  VIZIER_CLIENT_NAMES   extra comma-separated contact names that make a call `full` (on top of client/prospect/design partner).
  VIZIER_INTERVIEW_VENUES  extra comma-separated venue names whose calls are always `off`.
"""
import importlib.util
import os
import re
from pathlib import Path

MODES = ("full", "listen+build", "notes-only", "off")
INTERVIEW_RE = re.compile(r"\bAI[\s_-]*interview\b|\b(alignerr|micro1|mercor|braintrust|terac)\b|\bno[\s-]+AI\b|\bassessment\b", re.I)
# Tyler 12-10 (ask 9452): "when there's like an interview that says like no AI, then like Vizier acts in a different way, that
# is good." The invite's own words bar AI: the title, the brief or the calendar description says so. Any of these turns the call
# `off` exactly like an AI-interview venue (no capture, no cards). Narrower than INTERVIEW_RE: a bare "assessment" is not a rule.
NO_AI_RE = re.compile(
    r"\bAI[\s_-]*interview\b"
    r"|\bno[\s-]+(use\s+of\s+)?(AI|LLMs?|ChatGPT|copilots?)\b"
    r"|\b(AI|LLMs?|ChatGPT|copilots?)(\s+(tools?|assistance|assistants?|use|usage))?\s+(is\s+|are\s+)?"
    r"(not\s+(allowed|permitted)|prohibited|forbidden|banned|disallowed)\b"
    r"|\b(without|do\s+not\s+use|don'?t\s+use|must\s+not\s+use|may\s+not\s+use|cannot\s+use|can'?t\s+use)\s+"
    r"(the\s+use\s+of\s+|any\s+)?(AI|LLMs?|ChatGPT|copilots?)\b"
    r"|\bAI[\s-]+free\b", re.I)
CLIENT_RE = re.compile(r"\b(client|prospect|design[\s-]*partner)\b", re.I)
# All-party-consent jurisdictions (R2): the invite gets an "AI notes on" line and capture start posts one chat line.
ALL_PARTY = {"CA", "FL", "IL", "MD", "MA", "MT", "NV", "PA", "WA", "NH", "EG", "EU"}
CONSENT_LINE = "AI notes are on for this call (transcript and summary). Say so if you would rather not."

ASK_RE = re.compile(
    r"\b(could|can|would|will)\s+(it|you|we|the\s+\w+)\s+(also\s+)?(\w+\s+){0,6}?"
    r"(build|make|show|add|support|do|handle|track|generate|send|create|pull|connect)\b[^?.]*\?"
    r"|\b(i\s+(want|need|wish)|we\s+(want|need)|is\s+there\s+a\s+way)\b[^.?]*", re.I)

BUILD_CAP_USD = 25
DEFAULT_BUILD_DOMAIN = "localhost"
_DOMAIN_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$")


def _words(var: str) -> list[str]:
    return [w.strip() for w in os.environ.get(var, "").split(",") if w.strip()]


def _any_word(words: list[str], text: str) -> bool:
    return bool(words) and bool(re.search(r"\b(" + "|".join(re.escape(w) for w in words) + r")\b", text, re.I))


def build_domain() -> str:
    """The tenant's sandbox domain (VIZIER_BUILD_DOMAIN), else `localhost`. A bad value raises: a preview link must not be
    built on a typo."""
    v = os.environ.get("VIZIER_BUILD_DOMAIN", "").strip().lower().strip(".")
    if v.startswith(("http://", "https://")):
        v = v.split("://", 1)[1].split("/", 1)[0]
    if not v:
        return DEFAULT_BUILD_DOMAIN
    if not _DOMAIN_RE.match(v):
        raise ValueError(f"VIZIER_BUILD_DOMAIN={v!r} is not a domain name")
    return v


def build_cap_usd() -> float | int:
    v = os.environ.get("VIZIER_BUILD_CAP_USD", "").strip()
    if not v:
        return BUILD_CAP_USD
    n = float(v)
    if n < 0:
        raise ValueError("VIZIER_BUILD_CAP_USD must be >= 0")
    return int(n) if n == int(n) else n


def build_lane_spec() -> str | None:
    v = os.environ.get("VIZIER_BUILD_LANE", "").strip()
    if not v or v.lower() in ("none", "off"):
        return None
    path = v[len("module:"):] if v.startswith("module:") else v
    if not path.endswith(".py"):
        raise ValueError(f"VIZIER_BUILD_LANE={v!r}: use module:/path/to/pack.py or none")
    return str(Path(path).expanduser())


def _load_lane(path: str):
    spec = importlib.util.spec_from_file_location(f"vizier_build_lane_{abs(hash(path))}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    fn = getattr(mod, "build_job", None)
    if not callable(fn):
        raise ValueError(f"{path}: a build-lane pack needs build_job(job) -> job")
    return fn


def settings() -> dict:
    """What this server's call policy is configured with (GET /calls/policy)."""
    lane = build_lane_spec()
    return {"build_domain": build_domain(), "build_cap_usd": build_cap_usd(), "build_lane": "module" if lane else "none",
            "client_names": len(_words("VIZIER_CLIENT_NAMES")), "interview_venues": len(_words("VIZIER_INTERVIEW_VENUES"))}


def bars_ai(*texts) -> bool:
    """True when the call's own text bars AI: an AI-interview venue (VIZIER_INTERVIEW_VENUES) or a no-AI rule written in the title,
    brief or invite ("no AI", "AI tools are not allowed", "without the use of AI", ...). The server's enforcement (capture refused,
    no cards) and decide() both read this, so a call the policy names `off` is never captured or carded."""
    text = " ".join(str(t) for t in texts if t)
    return bool(text) and bool(NO_AI_RE.search(text) or _any_word(_words("VIZIER_INTERVIEW_VENUES"), text))


# The per-call assistance setting (UTO-15596): cards (full: cards + build lane), listen (listen only: transcript and notes, no
# card), off (nothing captured). A product setting of the call, nothing more. Its default comes from the call itself:
# `off` when the call's own words bar AI (bars_ai / an interview venue), else `cards`: a started call is full. The user may
# lower it freely; raising it above the default takes a one-line notice, logged, before it applies.
ASSIST = ("cards", "listen", "off")
ASSIST_MODE = {"cards": "full", "listen": "listen+build", "off": "off"}
MODE_ASSIST = {"full": "cards", "listen+build": "listen", "notes-only": "listen", "off": "off"}
ASSIST_ALIAS = {"full": "cards", "copilot": "cards", "listen+build": "listen", "listen-only": "listen", "listen_only": "listen",
                "notes-only": "listen", "notes": "listen"}
RAISE_NOTICE = "Raising assistance to {to} on {title!r} (default {frm}): the call's own text {why}; the raise is logged."


def _norm_assist(v):
    v = str(v or "").strip().lower()
    v = ASSIST_ALIAS.get(v, v)
    return v if v in ASSIST else None


def raise_notice(title, frm: str, to: str, barred: bool) -> str:
    """The one line a raise above the call's default shows and logs."""
    why = "bars AI" if barred else "sets a lower default"
    return RAISE_NOTICE.format(to=to, frm=frm, title=str(title or "untitled call")[:120], why=why)


def default_assist(title="", contact="") -> str:
    text = f"{title or ''} {contact or ''}"
    return "off" if INTERVIEW_RE.search(text) or bars_ai(text) else "cards"


def decide(title="", contact="", regions=(), requested=None, started=False, notice_ack=False, barred=False) -> dict:
    """The call's mode, its assistance setting and why. Three paths:
    - default: no (valid) request. A call whose text bars AI is `off`; a started call is `full` (cards); a call not yet started
      keeps the contact's planned mode (client/prospect `full`, else `notes-only`).
    - lower: `requested` (a mode or an assistance value) at or below the default applies freely.
    - raise: `requested` above the default applies only with `notice_ack` (the person saw the one-line notice); the notice is
      logged. Without it the default holds and the answer carries `needs_notice` and the notice to show.
    `barred=True`: the caller already knows the call bars AI from text it does not pass here (the invite notes)."""
    text = f"{title or ''} {contact or ''}"
    barred = bool(barred or INTERVIEW_RE.search(text) or bars_ai(text))
    if barred:
        mode, why = "off", "interview or assessment venue: AI is barred"
    elif CLIENT_RE.search(text) or _any_word(_words("VIZIER_CLIENT_NAMES"), text):
        mode, why = "full", "client/prospect contact"
    elif started:
        mode, why = "full", "started call: full by default"
    else:
        mode, why = "notes-only", "default for this contact (notes-only)"
    default = mode
    path, notice, needs = "default", None, False
    want = requested if requested in MODES else (ASSIST_MODE.get(_norm_assist(requested)) if _norm_assist(requested) else None)
    if want is not None and want != mode:
        if MODES.index(want) > MODES.index(mode):
            mode, why, path = want, f"lowered by the user ({want})", "lower"
        else:
            notice = raise_notice(title, MODE_ASSIST[mode], MODE_ASSIST[want], barred)
            if notice_ack:
                print(f"vizier: callpolicy: {notice}", flush=True)
                mode, why, path = want, f"raised by the user after the notice ({want})", "raise"
            else:
                needs, path = True, "held"
    allp = sorted({str(r).upper() for r in regions} & ALL_PARTY)
    return {"mode": mode, "assist": MODE_ASSIST[mode], "default": MODE_ASSIST[default], "path": path, "why": why,
            "notice": notice, "needs_notice": needs,
            "consent_line": CONSENT_LINE if allp and mode != "off" else None, "all_party": allp}


def detect_ask(text: str) -> bool:
    return bool(ASK_RE.search(str(text or "")))


def build_job(text: str, contact: str = "", call_id: str = "") -> dict:
    """The scoped job an ask becomes: acceptance, a sandbox subdomain of the tenant's build domain, a spend cap. The preview goes
    back to the Calls panel; a link leaves only through the contact's send door, never from here. With a build lane configured,
    its pack receives the job (and may dispatch it); without one the job is only read back."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()[:400]
    slug = re.sub(r"[^a-z0-9]+", "-", f"{contact} {call_id}".lower()).strip("-")[:30].strip("-") or "call"
    job = {"kind": "build", "ask": t, "contact": contact, "call_id": call_id,
            "acceptance": [f"A working preview that does: {t}", "Deployed to the sandbox subdomain only", "Read back on screen before it starts"],
            "sandbox": f"{slug}.{build_domain()}", "cap_usd": build_cap_usd(), "send": "contact send door only", "lane": "none"}
    lane = build_lane_spec()
    if lane:
        out = _load_lane(lane)(dict(job))
        if isinstance(out, dict):
            job = {**job, "lane": "module", **out}
    return job
