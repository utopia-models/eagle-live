"""The per-user profile every prep pack reads (UTO-11765). One JSON file per user under $EAGLE_LIVE_DATA/profiles/<user>.json.

The profile is the ONLY source an answer may draw from: career NOTES (what the user says about their own work; not
verified "facts"), roles, location and work authorization. Hard checks apply only where the profile sets one:
  location / work_authorization set -> an answer to that question kind must state them (derived, see hard_checks())
  never_mention                     -> words that may not appear in any answer, in any form
Nothing here is specific to one person: a new user brings their own profile.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

USER_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
STATES = dict(zip("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split(),
    ["Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware", "Florida", "Georgia", "Hawaii", "Idaho", "Illinois", "Indiana",
     "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota", "Mississippi", "Missouri", "Montana", "Nebraska",
     "Nevada", "New Hampshire", "New Jersey", "New Mexico", "New York", "North Carolina", "North Dakota", "Ohio", "Oklahoma", "Oregon", "Pennsylvania",
     "Rhode Island", "South Carolina", "South Dakota", "Tennessee", "Texas", "Utah", "Vermont", "Virginia", "Washington", "West Virginia", "Wisconsin", "Wyoming",
     "Washington DC"]))
NOTE_KINDS = ("achievement", "skill", "context", "preference")


class ProfileError(ValueError):
    pass


@dataclass
class Role:
    org: str
    title: str = ""
    start: str = ""
    end: str = ""
    summary: str = ""

    @property
    def current(self) -> bool:
        return self.end.strip().lower() in ("", "present", "current", "now")


@dataclass
class Note:
    id: str
    text: str
    kind: str = "achievement"
    org: str = ""     # the employer the note belongs to ("" = general)


@dataclass
class Profile:
    user: str
    name: str = ""
    title: str = ""
    location: str = ""
    work_authorization: str = ""
    roles: list[Role] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    never_mention: list[str] = field(default_factory=list)
    # explicit hard checks: {question kind: [substrings the answer must contain]}; merged over the derived ones
    must_state: dict[str, list[str]] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    def city(self) -> str:
        m = re.match(r"\s*([^,(]+)", self.location or "")
        return m.group(1).strip() if m else ""

    def hard_checks(self) -> dict[str, list[str]]:
        """Derived from what the profile sets, then the explicit must_state on top. An unset field is NOT checked."""
        out: dict[str, list[str]] = {}
        if self.city():
            out["location"] = [self.city()]
        if re.search(r"\bauthori[sz]ed\b", self.work_authorization or "", re.I):
            out["authorization"] = ["authorized"]
        cur = [r for r in self.roles if r.current]
        if cur:
            out["intro"] = [cur[0].org]    # "tell me about yourself" starts from the current employer (present, past, future)
        for k, v in self.must_state.items():
            out[k] = list(v)
        return out

    def corpus(self) -> str:
        """Everything an answer may be grounded in (a state abbreviation in the location also grounds the state's name)."""
        parts = [self.name, self.title, self.location, self.work_authorization]
        st = re.search(r",\s*([A-Z]{2})\b", self.location or "")
        if st and st.group(1) in STATES:
            parts.append(STATES[st.group(1)])
        parts += [f"{r.org} {r.title} {r.start} {r.end} {r.summary}" for r in self.roles]
        parts += [n.text for n in self.notes]
        return "\n".join(p for p in parts if p)

    def facts_lines(self) -> list[str]:
        """The history slots only (name, location, authorization, each role's employer, title and dates). No notes and no role summaries:
        the company-first generator reads these to fill factual slots, never as an answer source (Tyler 12-18)."""
        L = [f"Who: {self.name} {('- ' + self.title) if self.title else ''}".strip()] if self.name or self.title else []
        if self.location:
            L.append(f"Location: {self.location}")
        if self.work_authorization:
            L.append(f"Work authorization: {self.work_authorization}")
        for r in self.roles:
            tag = "CURRENT ROLE (present tense)" if r.current else f"PAST ROLE, ended {r.end} (past tense)"
            L.append(f"{tag}: {r.title} at {r.org} ({r.start}-{r.end or 'present'})")
        if self.never_mention:
            L.append("Never mention, in any form: " + ", ".join(self.never_mention))
        return L

    def facts_corpus(self) -> str:
        parts = [self.name, self.title, self.location, self.work_authorization] + [f"{r.org} {r.title} {r.start} {r.end}" for r in self.roles]
        return "\n".join(x for x in parts if x)

    def prompt_lines(self) -> list[str]:
        L = []
        if self.name or self.title:
            L.append(f"Who: {self.name} {('- ' + self.title) if self.title else ''}".strip())
        if self.location:
            L.append(f"Location: {self.location}")
        if self.work_authorization:
            L.append(f"Work authorization: {self.work_authorization}")
        for r in self.roles:
            tag = "CURRENT ROLE (say it in the present tense)" if r.current else f"PAST ROLE, ended {r.end} (say it in the past tense, never as current)"
            L.append(f"{tag}: {r.title} at {r.org} ({r.start}-{r.end or 'present'}). {r.summary}".strip())
        for n in self.notes:
            L.append(f"Note [{n.id}] ({n.kind}): {n.text}")
        if self.never_mention:
            L.append("Never mention, in any form: " + ", ".join(self.never_mention))
        return L


def _s(v, field_, limit=4000) -> str:
    if v is None:
        return ""
    if not isinstance(v, (str, int, float)):
        raise ProfileError(f"{field_} must be text")
    return str(v).strip()[:limit]


def sort_roles(roles: list[Role]) -> list[Role]:
    cur = sorted([r for r in roles if r.current], key=lambda r: r.start, reverse=True)
    past = sorted([r for r in roles if not r.current], key=lambda r: (r.end, r.start), reverse=True)
    return cur + past


def from_dict(d: dict, user: str | None = None) -> Profile:
    """Validate and normalise. Raises ProfileError naming the bad field; never fills a plausible default."""
    if not isinstance(d, dict):
        raise ProfileError("profile must be an object")
    u = _s(d.get("user") or user, "user").lower()
    if not USER_RE.fullmatch(u):
        raise ProfileError("user must be 1-32 chars of a-z 0-9 _ -")
    roles = []
    for i, r in enumerate(d.get("roles") or []):
        if not isinstance(r, dict) or not _s(r.get("org"), f"roles[{i}].org"):
            raise ProfileError(f"roles[{i}] needs an org")
        roles.append(Role(org=_s(r.get("org"), "org", 200), title=_s(r.get("title"), "title", 200), start=_s(r.get("start"), "start", 20),
                          end=_s(r.get("end"), "end", 20), summary=_s(r.get("summary"), "summary", 1200)))
    notes, seen = [], set()
    for i, n in enumerate(d.get("notes") or []):
        if isinstance(n, str):
            n = {"text": n}
        if not isinstance(n, dict) or not _s(n.get("text"), f"notes[{i}].text"):
            raise ProfileError(f"notes[{i}] needs text")
        nid = _s(n.get("id"), "id", 40) or f"n{i + 1}"
        if nid in seen:
            raise ProfileError(f"duplicate note id {nid}")
        seen.add(nid)
        kind = _s(n.get("kind"), "kind", 20) or "achievement"
        if kind not in NOTE_KINDS:
            raise ProfileError(f"notes[{i}].kind must be one of {', '.join(NOTE_KINDS)}")
        notes.append(Note(id=nid, text=_s(n.get("text"), "text", 1500), kind=kind, org=_s(n.get("org"), "org", 200)))
    nm = d.get("never_mention") or []
    if not isinstance(nm, list) or any(not isinstance(x, str) for x in nm):
        raise ProfileError("never_mention must be a list of words")
    ms = d.get("must_state") or {}
    if not isinstance(ms, dict) or any(not isinstance(v, list) for v in ms.values()):
        raise ProfileError("must_state must map a question kind to a list of required words")
    return Profile(user=u, name=_s(d.get("name"), "name", 120), title=_s(d.get("title"), "title", 200), location=_s(d.get("location"), "location", 200),
                   work_authorization=_s(d.get("work_authorization"), "work_authorization", 300), roles=sort_roles(roles), notes=notes,
                   never_mention=[x.strip() for x in nm if x.strip()], must_state={str(k): [str(x) for x in v] for k, v in ms.items()})


def profiles_dir(data: Path) -> Path:
    return Path(os.environ.get("EAGLE_LIVE_PROFILES_DIR") or data / "profiles")


def load(data: Path, user: str = "default") -> Profile | None:
    if not USER_RE.fullmatch(user):
        raise ProfileError("bad user")
    try:
        return from_dict(json.loads((profiles_dir(data) / f"{user}.json").read_text()), user)
    except OSError:
        return None


def save(data: Path, p: Profile) -> Path:
    d = profiles_dir(data)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{p.user}.json"
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    # personal data: owner-only, in the data dir (never the repo); the file is created 0600 before any byte is written
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(p.to_dict(), indent=1, ensure_ascii=False))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    os.chmod(d, 0o700)
    return path


def users(data: Path) -> list[str]:
    d = profiles_dir(data)
    return sorted(f.stem for f in d.glob("*.json")) if d.is_dir() else []
