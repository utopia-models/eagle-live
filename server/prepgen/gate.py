"""The copy gate for one generated answer (UTO-11765). Pure functions: gate(answer, kind, ctx) -> [Finding]; empty = pass.

Checks, each from a kit entry (prepgen/kit.json) or the user's profile:
  fragment     a clipped non-sentence, a label ("Result:"), a bullet            (interview-recruiter-screen rule 4)
  concession   volunteered flexibility/availability/travel/pay where not asked  (interview-recruiter-screen rule 2, interview-salary-deflect)
  salary       a number named first, or current pay                             (interview-salary-deflect)
  blame        bad words about a past employer                                  (interview-story-answers)
  length       outside the kind's spoken band (a story is 60-90 s of speech, 140-225 words: Tyler 12-14 "the exact words I should use")
  grounding    a number or proper noun that is in none of: profile, job post, research, question  (profile is the only source)
  hard         the profile's own hard checks: must_state per kind, never_mention words, a location that is not the profile's
Hard checks run only where the profile sets one; an unset field is never checked.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .profile import Profile

KIT = json.loads((Path(__file__).with_name("kit.json")).read_text())


@dataclass(frozen=True)
class Finding:
    rule: str
    why: str


@dataclass
class Context:
    profile: Profile
    corpus_extra: str = ""      # job post + company research + the question text: grounding sources besides the profile
    asked: set[str] = field(default_factory=set)   # question kinds that WERE asked (not used: the kind of this answer is passed)


_UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
          "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_SCALE = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9}
_DIGIT = re.compile(r"\$?\s?(\d[\d,]*(?:\.\d+)?)\s?(k|m|b|million|billion|thousand|%|percent)?\b", re.I)
_MULT = {"k": 1000, "thousand": 1000, "m": 10**6, "million": 10**6, "b": 10**9, "billion": 10**9}


def numbers(text: str) -> set[float]:
    """Numeric values in text, digit or spelled ('50K', '$50,000', 'fifty thousand', 'forty' all give a value). Percent keeps its number."""
    out: set[float] = set()
    t = (text or "").replace("\u2019", "'")
    for m in _DIGIT.finditer(t):
        v = float(m.group(1).replace(",", ""))
        out.add(v * _MULT.get((m.group(2) or "").lower(), 1))
        out.add(v)   # '50 percent' and the bare 50 are both fine
    words = re.findall(r"[a-z]+", t.lower())
    i = 0
    while i < len(words):
        w = words[i]
        if w in _UNITS or w in _TENS:
            v = _TENS.get(w, _UNITS.get(w, 0))
            j = i + 1
            if w in _TENS and j < len(words) and words[j] in _UNITS and 0 < _UNITS[words[j]] < 10:
                v += _UNITS[words[j]]
                j += 1
            while j < len(words) and words[j] in _SCALE:
                v *= _SCALE[words[j]]
                j += 1
            out.add(float(v))
            i = j
        else:
            i += 1
    return out


_SENT = re.compile(r"(?<=[.!?])\s+(?=[\"'A-Z0-9])")
_SHORT_OK = {"yes", "no", "sure", "absolutely", "definitely", "right", "correct", "exactly", "thanks", "thank you", "of course", "yep", "nope", "certainly"}
_LABEL = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)])\s+|^\s*(?:situation|task|action|result|answer|say|note|story|star)\s*[:\-]", re.I)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.split((text or "").strip()) if s.strip()]


def words(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9$%][\w'$%.,-]*", text or ""))


def check_fragments(text: str) -> list[Finding]:
    out = []
    for line in (text or "").splitlines():
        if _LABEL.match(line):
            out.append(Finding("fragment", f"label or bullet: {line.strip()[:40]!r}"))
    for s in sentences(text):
        bare = re.sub(r"[^\w' ]", "", s).strip().lower()
        n = words(s)
        if n < 4 and bare not in _SHORT_OK:
            out.append(Finding("fragment", f"clipped sentence: {s!r} (say it as a full sentence)"))
        elif not re.search(r"[.!?\"']$", s):
            out.append(Finding("fragment", f"sentence without an ending: {s[-40:]!r}"))
        elif s[0].islower():
            out.append(Finding("fragment", f"starts mid-thought: {s[:40]!r}"))
    if "..." in (text or "") or "\u2026" in (text or ""):
        out.append(Finding("fragment", "trailing ellipsis"))
    return out


# a concession is flexibility, availability or a favour offered; each pattern is allowed only in the kind that was asked about it
_CONCESSIONS = [
    ("start", re.compile(r"\b(?:start|begin|join)\b[^.?!]{0,30}\b(?:right away|immediately|asap|tomorrow|today|this week|whenever)\b|\bavailable (?:immediately|right away|now)\b", re.I)),
    ("travel", re.compile(r"\b(?:happy|glad|willing|fine|okay|ok|open|able)\s+to\s+(?:travel|relocate|be on[- ]?site|come in)\b|\b(?:travel|relocation|on-?site)\b[^.?!]{0,20}\b(?:is|are)\s+(?:fine|no problem|not an issue)\b", re.I)),
    ("flex", re.compile(r"\b(?:i'?m|i am)\s+(?:very |totally |completely )?(?:flexible|open to anything)|\bwhatever (?:works|you need|you prefer)\b|\bany(?:thing)? (?:you|works)\b[^.?!]{0,15}\b(?:need|want|prefer|for me)\b|\bno problem at all\b|\bi can be flexible\b|\bnegotiable\b|\bnot picky\b", re.I)),
    ("floor", re.compile(r"\bi'?d (?:take|accept|settle for)\b|\bat (?:least|minimum)\b[^.?!]{0,20}\$|\blowest\b|\bfloor\b|\bupper end\b|\bno less than\b", re.I)),
]
_ALLOWED_IN = {"start": {"start"}, "travel": {"travel"}, "flex": set(), "floor": set()}
_CURRENT_PAY = re.compile(r"\b(?:i (?:currently )?(?:make|earn|made|earned)|currently (?:making|earning)|i'?m (?:making|earning)|my (?:current|last|previous) (?:salary|pay|rate|comp\w*) (?:is|was))\s+(?:about |around |roughly )?\$?\s?\d|\bpaid \$|my (?:current|last|previous) (?:salary|pay|compensation|rate)\s+(?:is|was|are|were)\b", re.I)
_BLAME = re.compile(r"\b(?:toxic|terrible|awful|horrible|incompetent|my (?:old|former|last|previous) (?:boss|manager|company|employer) (?:was|were|is)|hated|sucked|clueless)\b", re.I)


def check_concession(text: str, kind: str) -> list[Finding]:
    out = []
    for name, rx in _CONCESSIONS:
        m = rx.search(text)
        if m and kind not in _ALLOWED_IN[name]:
            out.append(Finding("concession", f"volunteers {m.group(0)!r} without being asked (kit interview-recruiter-screen: no unprompted concession)"))
    if _BLAME.search(text):
        out.append(Finding("blame", f"bad words about a past employer: {_BLAME.search(text).group(0)!r} (kit interview-story-answers)"))
    return out


def check_salary(text: str, kind: str, allowed_numbers: set[float]) -> list[Finding]:
    out = []
    if _CURRENT_PAY.search(text):
        out.append(Finding("salary", "states current pay (kit interview-salary-deflect: never give current pay)"))
    if kind == "salary":
        stray = {n for n in numbers(text) if n >= 1000} - allowed_numbers
        if stray:
            out.append(Finding("salary", "names a figure the posting does not show (kit interview-salary-deflect: never name a number first)"))
    return out


def check_length(text: str, kind: str) -> list[Finding]:
    lo, hi = KIT["kinds"][kind]["words"]
    n = words(text)
    if n < lo:
        return [Finding("length", f"{n} words; a {kind} answer is {lo}-{hi} words spoken")]
    if n > hi:
        return [Finding("length", f"{n} words; a {kind} answer is {lo}-{hi} words spoken")]
    if KIT["kinds"][kind]["logistics"] and len(sentences(text)) > (4 if kind == "salary" else 3):
        return [Finding("length", "logistics answer runs past three sentences (kit interview-recruiter-screen: one or two sentences, then stop)")]
    return []


_STOP_CAPS = {"i", "i'm", "i've", "i'll", "i'd", "yes", "no", "sure", "so", "and", "but", "the", "a", "an", "my", "it", "it's", "that", "that's", "there", "this", "we", "they",
              "one", "when", "what", "how", "why", "if", "in", "on", "at", "to", "for", "with", "as", "before", "after", "then", "now", "also", "honestly", "happy", "thanks",
              "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "eastern", "central", "pacific", "us", "u.s.", "ai", "api", "ok", "okay", "of", "about"}


def proper_nouns(text: str) -> set[str]:
    """Capitalised words that are not the first word of a sentence. Two-word names count as their words."""
    out = set()
    for s in sentences(text):
        toks = re.findall(r"[A-Za-z][\w'.&+#-]*", s)
        for t in toks[1:]:
            w = t.strip(".'").rstrip("'s") if t.endswith("'s") else t.strip(".'")
            if re.fullmatch(r"[A-Z0-9]{2,}(?:-[A-Za-z0-9]+)*|[A-Z]{2,}[a-z]?", w):
                continue   # an acronym (LLM, AWS, LLM-based) is a technical term, not a name to ground
            if w and w[0].isupper() and w.lower() not in _STOP_CAPS and len(w) > 1:
                out.add(w.lower())
    return out


def check_grounding(text: str, corpus: str) -> list[Finding]:
    out = []
    have = numbers(corpus)
    for n in sorted(numbers(text)):
        if n >= 4 and n not in have:   # one, two and three are said in passing; anything bigger must come from the sources
            shown = int(n) if n == int(n) else n
            out.append(Finding("grounding", f"number {shown} is not in the profile, the post or the question"))
    low = (corpus or "").lower()
    for w in sorted(proper_nouns(text)):
        if not re.search(rf"\b{re.escape(w)}", low):
            out.append(Finding("grounding", f"name {w!r} is not in the profile, the post or the question"))
    return out


_LOC_CUE = re.compile(r"(?i:\b(?:i(?:'m| am)|i live|i reside|based|located|living|residing)\s+(?:currently\s+|now\s+)?(?:in|at|near|out of)\s+)((?:[A-Z][\w.'-]*)(?:[ ,]+(?:[A-Z][\w.'-]*))?)")


_FILLER_OPEN = re.compile(r"^\s*(?:sure|so|well|yeah|yes sure|um+|uh+|okay|ok|honestly|absolutely|great question|good question|basically|actually|like)\b[,.!]?\s", re.I)


def check_register(text: str, kind: str) -> list[Finding]:
    """Professional register: no filler opener. (A plain 'Yes,' answering a yes/no logistics question is not filler.)"""
    m = _FILLER_OPEN.match(text)
    return [Finding("register", f"opens with the filler {m.group(0).strip()!r}; start with the point")] if m else []


def check_tense(text: str, p: Profile) -> list[Finding]:
    """A past employer is never said as the present. Dates decide: a role with an end date is past."""
    out = []
    for r in p.roles:
        if r.current or not r.org:
            continue
        o = re.escape(r.org)
        pres = (rf"\b(?:currently|right now|these days|at the moment|most recently|today)\b[^.?!]{{0,80}}\b{o}"
                rf"|\bi(?:'m| am)\s+(?:a|an|the|currently|now)\b[^.?!]{{0,60}}\b(?:at|with|for)\s+{o}"
                rf"|\bi (?:work|serve|lead|manage)\b[^.?!]{{0,40}}\b(?:at|for|with)\s+{o}")
        m = re.search(pres, text, re.I)
        if m:
            out.append(Finding("grounding", f"says {r.org} as the present; the profile ended it {r.end}. The current role is "
                               + (next((f"{c.title} at {c.org}" for c in p.roles if c.current), "not set")) + " (use the past tense for earlier roles)"))
    return out


def check_hard(text: str, kind: str, p: Profile) -> list[Finding]:
    out = []
    for w in p.never_mention:
        if re.search(rf"\b{re.escape(w)}(?:ian|ians)?\b", text, re.I):
            out.append(Finding("hard", f"mentions {w!r} (the profile marks it never to be mentioned)"))
    for need in p.hard_checks().get(kind, []):
        if need.lower() not in text.lower():
            out.append(Finding("hard", f"a {kind} answer must state {need!r} (the profile requires it)"))
    city = p.city().lower()
    if city:
        for m in _LOC_CUE.finditer(text):
            place = m.group(1).strip(" ,").lower()
            if not (place.startswith(city) or re.match(r"^(?:the|a|an|my|our|your|this|that|work|home|office|i|we|it|remote|a)\b", place)):
                if place.split()[0] not in (p.location or "").lower():
                    out.append(Finding("hard", f"places the speaker in {m.group(1).strip()!r}; the profile says {p.location!r}"))
    return out


def gate(text: str, kind: str, ctx: Context) -> list[Finding]:
    if kind not in KIT["kinds"]:
        return [Finding("kind", f"unknown question kind {kind!r}")]
    p = ctx.profile
    corpus = p.corpus() + "\n" + ctx.corpus_extra
    return (check_fragments(text) + check_concession(text, kind) + check_salary(text, kind, numbers(ctx.corpus_extra))
            + check_length(text, kind) + check_grounding(text, corpus) + check_hard(text, kind, p) + check_register(text, kind) + check_tense(text, p))


# ---- exact-words lint (UTO-19392): a pack is a script to practice aloud, never an outline ----
_OUTLINE = re.compile(r"^\s*(?:[-*\u2022\u25cf]|\d+[.)]|#{1,6})\s|\b(?:situation|task|action|result)\s*:", re.I | re.M)


# ---- full-sentence rule (Tyler 12-18, UTO-23043): per question a realistic interviewer question and a first-person spoken answer of 2-5 sentences ----
_FIRST_PERSON = re.compile(r"\b(?:I|I'm|I've|I'd|I'll|my|me|we|we're|we've|our)\b", re.I)
_LABEL_OPENER = re.compile(r"^\s*(?:hardest|biggest|answer|example|summary|short answer|bottom line|key|result|situation|task|action|story|lesson|fix)\b[^.:]{0,20}:\s", re.I)
_BARE_OPENER = re.compile(r"^(?:ask|define|built|moved|traced|rebuilt|spotted|track|score|report|read|check|name|honest status|better|cheaper|result|learned|and agents)\b", re.I)
_WEAK_Q = re.compile(r"^(?:software engineer|pick|your|honest|band)\b", re.I)


def full_sentence_problem(question: str, answer: str, script_band: bool = False) -> str:
    """'' when `answer` is a full first-person spoken answer (2-5 sentences, each a sentence, no label opener) to a question phrased as an
    interviewer would ask it; else the reason. Fragments and outline-style lines ('Hardest: signals that looked healthy') fail."""
    qn = (question or "").strip()
    if words(qn) < 5 or not re.search(r"[?.]$", qn) or _WEAK_Q.match(qn):
        return f"question is not a realistic interviewer question: {qn[:50]!r}"
    a = (answer or "").strip()
    ss = sentences(a)
    if not 2 <= len(ss) <= (12 if script_band else 5):
        return f"{len(ss)} sentences; a spoken answer is 2-5"
    if words(a) < 25:
        return f"{words(a)} words; too short to be a spoken answer"
    if _LABEL_OPENER.match(a):
        return f"opens with a label, not a sentence: {a[:30]!r}"
    if not _FIRST_PERSON.search(" ".join(ss[:3])):
        return "not first person in its first three sentences (say 'I ...')"
    if (fr := check_fragments(a)):
        return fr[0].why
    for s_ in ss:
        if _BARE_OPENER.match(s_):
            return f"fragment, starts with a bare verb or label: {s_[:40]!r}"
        if re.match(r"^(?:[A-Z][\w-]*(?: and [A-Z][\w-]*)? (?:for|on|via|with|behind) )", s_) and not _FIRST_PERSON.search(s_) and words(s_) < 8:
            return f"noun-phrase fragment: {s_!r}"
    return ""


def lint_pack(pack: dict) -> list[str]:
    """-> one problem per question whose answer is not the exact words: empty, bullets, STAR labels or a line break; and, for a pack the
    generator wrote (`script_band`), a story or technical answer outside its spoken band. Prior art: Final Round AI writes full spoken answers
    (https://www.finalroundai.com/interview-copilot), Hello Interview keeps a model answer per question (https://www.hellointerview.com/learn)."""
    bad = []
    for q in pack.get("questions") or []:
        a, name = (q.get("a") or "").strip(), f"{q.get('id', '?')}: {str(q.get('q', ''))[:50]}"
        if not a:
            bad.append(f"{name}: no answer written")
        elif _OUTLINE.search(a) or "\n" in a:
            bad.append(f"{name}: bullets, labels or line breaks; write the exact words as one spoken paragraph")
        elif pack.get("script_band") and q.get("kind") in ("story", "technical"):
            lo, hi = KIT["kinds"][q["kind"]]["words"]
            if not lo <= words(a) <= hi:
                bad.append(f"{name}: {words(a)} words; {q['kind']} script is {lo}-{hi}")
        if (not bad or not bad[-1].startswith(name)) and (why := full_sentence_problem(q.get("q") or "", a, bool(pack.get("script_band")))):
            bad.append(f"{name}: {why}")
    return bad


# ---- company-first gate (UTO-23053, Tyler 12-18): refuse ONLY a specific false fact about the candidate ----
# Tailoring, framing, hypotheticals ("if I joined your team I would ...") and statements about the company pass. What is refused is a claim
# about the candidate's own history, in a sentence that says it happened: an employer, a title, years of experience, a team size or a number
# that the record (profile roles, location, authorization) does not hold.
_HYPO = re.compile(r"\b(?:if|would|could|should|might|imagine|suppose|hypothetically|will|going to|plan to|want to|hope to|look forward|excited|'d|'ll)\b|'d\b|'ll\b", re.I)
_SELF = re.compile(r"\b(?:I|I'm|I've|my|me|we|we've|our)\b", re.I)
_EMP = re.compile(r"\b(?:at|for|with|joined|left|from)\s+((?:[A-Z][\w&.'-]*)(?:\s+(?:[A-Z][\w&.'-]*|&))*)")
_TITLE = re.compile(r"\bas (?:an?|the)\s+((?:[A-Z][\w-]*\s+){0,2}(?:Engineer|Developer|Manager|Director|Architect|Lead|Analyst|Consultant|Designer|Scientist|Intern|VP|Founder|Officer|Administrator|Specialist))\b")
_YEARS = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty)\+?\s*(?:or more\s+)?years?\b", re.I)
_TEAM = re.compile(r"\b(?:team|group|org|squad) of\s+(\w+)|\b(\w+)\s+(?:engineers|developers|reports|people|direct reports|analysts)\b", re.I)


def _record_years(p: Profile) -> set[float]:
    """Years a role spans (from its dates, to now for a current one) and every number in the record: the only year counts the candidate can say."""
    import datetime
    out = set(numbers(p.facts_corpus()))
    now = datetime.date.today().year
    ys = []
    for r in p.roles:
        a = re.search(r"(\d{4})", r.start or "")
        b = re.search(r"(\d{4})", r.end or "")
        if a:
            e = int(b.group(1)) if b else now
            out.update({float(e - int(a.group(1))), float(e - int(a.group(1)) + 1)})
            ys.append((int(a.group(1)), e))
    if ys:
        span = max(e for _, e in ys) - min(a for a, _ in ys)
        out.update({float(span), float(span + 1)})
    return out


def check_history(text: str, ctx: Context) -> list[Finding]:
    """The only content check of the company-first gate. Statements about the company, the role, the future or a hypothetical are never checked."""
    p = ctx.profile
    record = p.facts_corpus().lower()
    known_orgs = {r.org.lower() for r in p.roles}
    target = {w for w in re.findall(r"[a-z0-9]+", ctx.corpus_extra.split("\n", 1)[0].lower()) if len(w) > 1}   # first line of corpus_extra = "{company} {role}"
    have = _record_years(p)
    out: list[Finding] = []
    for s in sentences(text):
        if not _SELF.search(s) or _HYPO.search(s):
            continue
        for m in _EMP.finditer(s):
            name = m.group(1).strip(" .,'").rstrip("'s").lower()
            first = name.split()[0] if name else ""
            if not name or first in _STOP_CAPS or name in known_orgs or any(name in o or o in name for o in known_orgs):
                continue
            if set(re.findall(r"[a-z0-9]+", name)) <= target:
                continue   # the company being interviewed with
            if name.split()[-1] in {"home", "work", "scale", "night", "times", "once", "first", "last", "least", "most", "all"} or re.match(r"^(?:the|a|an)\b", name):
                continue
            if m.group(0).split()[0].lower() in ("at", "for", "with", "joined", "left", "from") and name not in record:
                out.append(Finding("history", f"names an employer or organisation {m.group(1)!r} that is not on the candidate's record; say what you would do, not a past you did not have"))
        for m in _TITLE.finditer(s):
            t = m.group(1).lower()
            if not any(t in (r.title or "").lower() or (r.title or "").lower() in t for r in p.roles if r.title) and t not in (p.title or "").lower():
                out.append(Finding("history", f"states the title {m.group(1)!r}, which is not on the candidate's record"))
        for m in _YEARS.finditer(s):
            v = m.group(1).lower()
            n = float(v) if v.isdigit() else float(_UNITS.get(v, _TENS.get(v, 0)))
            if n not in have:
                out.append(Finding("history", f"states {m.group(0)!r} of experience; the record's dates do not give that"))
        for m in _TEAM.finditer(s):
            v = (m.group(1) or m.group(2) or "").lower()
            n = float(v) if v.isdigit() else float(_UNITS.get(v, _TENS.get(v, 0)))
            if n >= 2 and n not in have:
                out.append(Finding("history", f"states a team size ({m.group(0)!r}) that is not on the candidate's record"))
        for n in sorted(numbers(s)):
            if n >= 4 and n not in have and not _YEARS.search(s) and not _TEAM.search(s):
                shown = int(n) if n == int(n) else n
                out.append(Finding("history", f"states the number {shown} about the candidate's own work; it is not on the record"))
    return out


def gate_company(text: str, kind: str, ctx: Context) -> list[Finding]:
    """Company-first gate: full spoken sentences + the record's own hard checks (location, authorization, never-mention, tense) + false history facts.
    No concession, salary-wording, register, length-band or proper-noun grounding rules: tailoring and framing are the point."""
    if kind not in KIT["kinds"]:
        return [Finding("kind", f"unknown question kind {kind!r}")]
    p = ctx.profile
    out = check_fragments(text) + check_hard(text, kind, p) + check_tense(text, p) + check_history(text, ctx)
    if not out and words(text) < 8:
        out.append(Finding("fragment", "too short to be a spoken answer"))
    return out
