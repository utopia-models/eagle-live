"""T8 call policy: the mode a call gets, the ask detector, and the build-job spec an ask becomes (UTO-11766).

Modes: full (cards + build lane), listen+build, notes-only, off. Pure functions; vizier.py wires them to /calls/policy and /calls/ask.
Interviews and assessments that bar AI are always `off` (checked first, no override); client/prospect contacts default to `full`.
"""
import re

MODES = ("full", "listen+build", "notes-only", "off")
INTERVIEW_RE = re.compile(r"\bAI[\s_-]*interview\b|\b(alignerr|micro1|mercor|braintrust|terac)\b|\bno[\s-]+AI\b|\bassessment\b", re.I)
CLIENT_RE = re.compile(r"\b(client|prospect|design[\s-]*partner|yusuf|usman|corey)\b", re.I)
# All-party-consent jurisdictions (R2): the invite gets an "AI notes on" line and capture start posts one chat line.
ALL_PARTY = {"CA", "FL", "IL", "MD", "MA", "MT", "NV", "PA", "WA", "NH", "EG", "EU"}
CONSENT_LINE = "AI notes are on for this call (transcript and summary). Say so if you would rather not."

ASK_RE = re.compile(
    r"\b(could|can|would|will)\s+(it|you|we|the\s+\w+)\s+(also\s+)?(\w+\s+){0,6}?"
    r"(build|make|show|add|support|do|handle|track|generate|send|create|pull|connect)\b[^?.]*\?"
    r"|\b(i\s+(want|need|wish)|we\s+(want|need)|is\s+there\s+a\s+way)\b[^.?]*", re.I)

BUILD_CAP_USD = 25


def decide(title="", contact="", regions=(), requested=None) -> dict:
    """The call's mode and why. `requested` (a person's choice) can only lower a client call, never raise an interview."""
    text = f"{title} {contact}"
    if INTERVIEW_RE.search(text):
        return {"mode": "off", "why": "interview or assessment venue: AI is barred", "consent_line": None}
    mode = "full" if CLIENT_RE.search(text) else "notes-only"
    if requested in MODES and MODES.index(requested) >= MODES.index(mode if mode in MODES else "full"):
        mode = requested
    elif requested == "off":
        mode = "off"
    allp = sorted({str(r).upper() for r in regions} & ALL_PARTY)
    return {"mode": mode, "why": "client/prospect contact" if mode == "full" else f"default for this contact ({mode})",
            "consent_line": CONSENT_LINE if allp and mode != "off" else None, "all_party": allp}


def detect_ask(text: str) -> bool:
    return bool(ASK_RE.search(str(text or "")))


def build_job(text: str, contact: str = "", call_id: str = "") -> dict:
    """The scoped job an ask becomes: acceptance, sandbox subdomain, $25 cap. The preview goes back to the Calls panel; a link
    leaves only through the contact's send door, never from here."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()[:400]
    slug = re.sub(r"[^a-z0-9]+", "-", f"{contact} {call_id}".lower()).strip("-")[:30] or "call"
    return {"kind": "build", "ask": t, "contact": contact, "call_id": call_id,
            "acceptance": [f"A working preview that does: {t}", "Deployed to the sandbox subdomain only", "Read back on screen before it starts"],
            "sandbox": f"{slug}.utopiamodels.ai", "cap_usd": BUILD_CAP_USD, "send": "contact send door only"}
