"""Prep pack generator (UTO-11765): profile + job post + research + kit rules -> a pack of real questions with full spoken answers.

  plan   one model call reads the post and picks the role-specific questions (technical, story) and what to ask them back
  answer one model call per question (at most 3 in flight, run at nice 10: a loaded box must keep its voice services),
         prompted with the profile, the post and the kit rules for that kind
  gate   prepgen.gate checks every answer; a failing answer is regenerated twice with the findings fed back, then DROPPED.
         A made-up number or name never ships (it is dropped, not softened).
The model call is injected (`ask`) so tests run without one. The output is the existing pack shape (interview, questions, cards, ask_them,
process, sources) so the Prep screen, the drill and the mock all read it unchanged."""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from typing import Awaitable, Callable

import mock_llm
from . import company as company_stage, kitclient, public_answers, retrieve
from .gate import KIT, Context, Finding, gate, gate_company, words
from .web import Web
from .profile import Profile

MAX_PARALLEL = 3
NICE = 10
RETRIES = 2
REVIEW = True   # every answer that passes the gate is also reviewed against its kit source
_last: dict[str, str] = {}   # the latest draft per question, kept on a dropped entry so a failure can be read
Ask = Callable[[str], Awaitable[str]]

# (kind, question) in the order a recruiter screen runs; {company}/{role} come from the job
BASE = [
    ("intro", "Tell me about yourself."),
    ("why_role", "Why are you interested in this role?"),
    ("leave", "Why are you looking to leave your current role?"),
    ("clients", "Have you worked directly with clients or stakeholders?"),
    ("location", "Where are you based?"),
    ("authorization", "Are you authorized to work in the US?"),
    ("salary", "What are your salary expectations?"),
    ("start", "When could you start?"),
]
PLANNED = {"technical": 3, "story": 2}


@dataclass
class Job:
    company: str
    role: str
    venue: str = ""
    post_text: str = ""
    research: str = ""
    when: str = ""
    format: str = "Recruiter phone screen, about 30 minutes."
    interviewer: str = ""
    mode: str = "profile"   # "company-first" (UTO-23053): research the company, build answers from public model answers, gate only false history
    role_source: str = ""   # where the role was read (the application record); a role is never guessed


GUESS = re.compile(r"infer|unknown|tbd|\bguess|confirm|\?", re.I)


def role_problem(role: str) -> str:
    """A role must be read from the application record. Anything that reads as a guess is refused, never shown on a pack."""
    if not role.strip():
        return "role is required: read it from the application record"
    if GUESS.search(role):
        return f"role {role!r} reads as a guess: read the real title from the application record"
    return ""


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "pack"


def _kit_block(kind: str, question: str = "") -> tuple[str, list[str]]:
    """The kit entry for this question type, rendered for the prompt: structure to follow, slots to fill, real examples to imitate, rules."""
    e = kitclient.entry_for(kind, question)
    L = [f"KIT ENTRY {e['id']} for a {kind.replace('_', ' ')} question. Follow this STRUCTURE, in order:"]
    L += [f"{i}. {x}" for i, x in enumerate(e.get("structure") or [], 1)]
    if e.get("scores"):
        L.append("What the interviewer scores: " + e["scores"][:500])
    if e.get("slots"):
        L.append("Fill ONLY these slots, from the candidate record or job post as marked:")
        L += [f"- {x['name']} (from {x['from']}): {x.get('hint', '')}" for x in e["slots"]]
    if e.get("examples"):
        L.append("REAL EXAMPLE ANSWERS from the kit (copy their shape and register; never their facts):")
        L += [f"- \"{x['text']}\" ({x['source']})" for x in e["examples"][:3]]
    if e.get("template"):
        L.append("SHAPE TO FOLLOW (the kit's template; fill every {slot} from the candidate record, never leave a placeholder, never copy its facts): " + e["template"])
    L.append("RULES:")
    L += [f"- {r}" for r in e.get("rules") or []]
    return "\n".join(L), list(e.get("sources") or [])


def plan_prompt(p: Profile, j: Job, company_first: bool = False) -> str:
    return (
        f"You prepare a candidate for a {j.format.lower()} for the {j.role} role at {j.company}.\n"
        "Use ONLY the job post and research below to choose questions this interviewer would really ask for THIS role, and " + ("prefer the questions interviewers at this company really ask for this role (the research names them); the candidate record is only role and dates.\n" if company_first else "prefer questions the CANDIDATE record below can answer with its own work (never a question that needs an experience the record lacks).\n") + ""
        f"JOB POST:\n{j.post_text[:6000] or '(none)'}\n\nCOMPANY RESEARCH:\n{j.research[:3000] or '(none)'}\n\nCANDIDATE:\n" + "\n".join(p.facts_lines() if company_first else p.prompt_lines()) + "\n\n"
        f'Reply with only JSON: {{"technical": [{PLANNED["technical"]} questions about skills the post names, each a full question],'
        f' "story": [{PLANNED["story"]} behavioral questions the role calls for, each ONE short sentence under 120 characters], "asks": [3 questions the candidate should ask the interviewer, specific to the role]}}')


def answer_prompt(p: Profile, j: Job, kind: str, question: str, feedback: list[Finding], hits: list | None = None) -> str:
    kit, _ = _kit_block(kind)
    ex = ''
    if hits:
        ex = ('RETRIEVED KIT EXAMPLES (real answers; follow their shape and register, never their facts). You must name the ones you followed:\n'
              + '\n'.join(f'[{h.id}] "{h.text}" ({h.source})' for h in hits) + '\n\n')
    lo, hi = KIT["kinds"][kind]["words"]
    fb = ("\nYOUR LAST DRAFT FAILED THESE CHECKS, fix every one:\n" + "\n".join(f"- {f.why}" for f in feedback)) if feedback else ""
    return (
        f"Write the EXACT WORDS the candidate says aloud, first person, a script to practice out loud word for word (never a summary, outline or bullets), to answer this question in a {j.format.lower()} for the {j.role} role at {j.company}.\n"
        f"QUESTION: {question}\n\nCANDIDATE (the ONLY source of facts; never invent a number, employer, tool, date or place):\n" + "\n".join(p.prompt_lines()) + "\n\n"
        f"JOB POST:\n{j.post_text[:4000] or '(none)'}\n\nCOMPANY RESEARCH:\n{j.research[:2000] or '(none)'}\n\n{kit}\n\n{ex}"
        f"FORM: {lo}-{hi} words of natural speech in complete sentences, contractions, no bullet points, no labels, no stage directions, no quotation marks. "
        "Every action, person, audience and result you state must be written in the candidate record; do not add story details (who was told what, what was sent, how it was explained) the record does not contain. Say a number as 'about'. If the candidate's record does not cover the question, answer honestly from what it does cover and pivot to the role; never make something up."
        f"{fb}\n" + ('Reply with only JSON: {"answer": "<the words>", "from": ["<ids of the retrieved examples you followed>"]}' if hits else "Reply with only the answer text."))


def clean(text: str) -> str:
    t = text.strip().strip('"').strip()
    t = re.sub(r"^(?:answer|response)\s*:\s*", "", t, flags=re.I)
    return re.sub(r"\s+", " ", t)


def review_prompt(kind: str, question: str, answer: str, record: str = "") -> str:
    kit, src = _kit_block(kind, question)
    return (f"You review ONE interview answer against its kit source before the candidate reads it aloud.\nQUESTION: {question}\nANSWER: {answer}\n\nCANDIDATE RECORD (the only facts the answer may rest on):\n{record}\n\n{kit}\nSOURCES: {', '.join(src)}\n\n"
            "FAITHFULNESS FIRST: fail the answer if it states ANY event, action, conversation, audience, reaction, tool or result that the candidate record does not say "
            "(a plausible story detail that is not in the record is an invention). Quote the unsupported phrase in the reason.\n"
            "Fail ONLY for a clear break of a rule above, an answer that does not address the question asked, or an unprofessional register. Style preferences are not failures; give at most 2 reasons, each a concrete fix. "
            'Reply with only JSON: {"verdict": "pass" or "fail", "reasons": [short reasons, each a concrete fix]}')


async def review(kind: str, question: str, answer: str, ask: Ask, record: str = "") -> list[Finding]:
    """The kit review (the copy-reviewer role, run by the model backend): [] = pass. An unparsable reply fails closed."""
    try:
        d = mock_llm.parse_json(await ask(review_prompt(kind, question, answer, record)))
    except mock_llm.LLMUnavailable:
        return [Finding("review", "the reviewer gave no verdict")]
    if str(d.get("verdict")).lower() == "pass":
        return []
    return [Finding("review", str(r)[:200]) for r in (d.get("reasons") or ["failed the kit review"])][:4]


def check_citation(used: list, hits: list) -> list[Finding]:
    """With retrieved examples, an answer must cite at least one of them and nothing else (a source it was not given is invented)."""
    if not hits:
        return []
    ids = {h.id for h in hits}
    if not used:
        return [Finding("source", "cites no retrieved kit example: return the ids you followed in `from`")]
    bad = [u for u in used if u not in ids]
    return [Finding("source", f"cites {bad[0]!r}, which was not retrieved; cite only {sorted(ids)}")] if bad else []


def cf_answer_prompt(p: Profile, j: Job, brief: dict, kind: str, question: str, feedback: list[Finding], hits: list) -> str:
    """Company-first answer prompt (UTO-23053): what THIS interviewer wants to hear, built from public model answers, adapted to the company.
    The candidate record is read only to fill factual slots (employer, title, dates, location); it is never an answer source."""
    lo, hi = KIT["kinds"][kind]["words"]
    ex = ("PUBLIC MODEL ANSWERS (real answers other candidates and engineers shared; build your answer from their ideas and structure, adapted to this company; you must cite the ids you used):\n"
          + "\n".join(f'[{h.id}] "{h.text}" ({h.source})' for h in hits) + "\n\n") if hits else ""
    fb = ("\nYOUR LAST DRAFT FAILED THESE CHECKS, fix every one:\n" + "\n".join(f"- {f.why}" for f in feedback)) if feedback else ""
    return (
        f"Write the EXACT WORDS the candidate says aloud, first person, a script to practice out loud word for word (never a summary, outline or bullets), to answer this question in a {j.format.lower()} for the {j.role} role at {j.company}.\n"
        f"QUESTION: {question}\n\n{brief.get('text') or ''}\nWhat this interviewer wants to hear: " + (brief.get("interviewers_look_for") or "evidence you can do the role and want this company") + "\n\n"
        f"JOB POST:\n{j.post_text[:3000] or '(none)'}\n\n{ex}"
        "FACT SLOTS (the ONLY facts about the candidate you may state; read them only to fill a slot, never as a story source):\n" + "\n".join(p.facts_lines()) + "\n\n"
        f"Aim the answer at what this interviewer wants to hear and at this company's product, customers and values. Tailoring, framing and hypotheticals are encouraged ('at {j.company} I would ...'). "
        "The ONE hard rule: never state a specific employer, job title, years of experience, team size, number or project about the candidate that the fact slots do not give. "
        f"FORM: {lo}-{hi} words of natural speech in complete sentences, contractions, no bullet points, no labels, no stage directions, no quotation marks."
        f"{fb}\n" + ('Reply with only JSON: {"answer": "<the words>", "from": ["<ids of the public answers you used>"]}' if hits else "Reply with only the answer text."))


async def make_answer_cf(p: Profile, j: Job, brief: dict, kind: str, question: str, ask: Ask, ctx: Context, web: Web):
    """-> (answer, [], hits_used) or (None, findings, []). Gate = full sentences + false history facts only; no kit review of tone or style."""
    fb: list[Finding] = []
    hits = await public_answers.find(question, kind, j.company, ask, web)
    for _ in range(RETRIES + 1):
        raw = await ask(cf_answer_prompt(p, j, brief, kind, question, fb, hits))
        used: list = []
        if hits:
            try:
                d = mock_llm.parse_json(raw)
                a, used = clean(str(d.get("answer") or "")), [str(x) for x in (d.get("from") or [])]
            except mock_llm.LLMUnavailable:
                a = ""
        else:
            a = clean(raw)
        _last[question] = a
        fb = gate_company(a, kind, ctx) if a else [Finding("format", "reply had no answer text")]
        fb += check_citation(used, hits)
        if not fb:
            return a, [], [h for h in hits if h.id in used]
    return None, fb, []


async def make_answer(p: Profile, j: Job, kind: str, question: str, ask: Ask, ctx: Context):
    """-> (answer, [], hits_used) when one passes gate, citation and kit review within RETRIES regenerations, else (None, last findings, [])."""
    fb: list[Finding] = []
    hits = retrieve.retrieve(f"{question} {j.role}", kind, entry_id=kitclient.entry_for(kind, question)["id"])
    for _ in range(RETRIES + 1):
        raw = await ask(answer_prompt(p, j, kind, question, fb, hits))
        used: list = []
        if hits:
            try:
                d = mock_llm.parse_json(raw)
                a, used = clean(str(d.get("answer") or "")), [str(x) for x in (d.get("from") or [])]
            except mock_llm.LLMUnavailable:
                a = ""
        else:
            a = clean(raw)
        _last[question] = a
        fb = gate(a, kind, Context(ctx.profile, ctx.corpus_extra + "\n" + question)) if a else [Finding("format", "reply had no answer text")]
        fb += check_citation(used, hits)
        if not fb and REVIEW:
            fb = await review(kind, question, a, ask, "\n".join(p.prompt_lines()))
        if not fb:
            return a, [], [h for h in hits if h.id in used]
    return None, fb, []


def _first_question(x: str) -> str:
    """A planned question is ONE short question: keep the first sentence that ends in ? (or the first sentence), at most 160 characters."""
    t = clean(x)
    m = re.match(r"(.+?[?.!])(?:\s|$)", t)
    t = (m.group(1) if m else t).strip()
    return t if 8 < len(t) <= 160 else ""


async def plan(p: Profile, j: Job, ask: Ask, company_first: bool = False) -> dict:
    d = mock_llm.parse_json(await ask(plan_prompt(p, j, company_first)))
    out = {}
    for k in ("technical", "story", "asks"):
        v = d.get(k)
        out[k] = [q for q in (_first_question(x) for x in v if isinstance(x, str)) if q][: PLANNED.get(k, 3)] if isinstance(v, list) else []
    return out


def default_ask() -> Ask:
    async def ask(prompt: str) -> str:
        return await mock_llm.ask(prompt, 120, NICE)
    return ask


async def generate(p: Profile, j: Job, ask: Ask | None = None, company_first: bool = False, web: Web | None = None, cache=None) -> dict:
    """Build a pack. Raises mock_llm.LLMUnavailable when the planner cannot run: a missing model never becomes made-up questions."""
    ask = ask or default_ask()
    sem = asyncio.Semaphore(MAX_PARALLEL)

    async def limited(prompt: str) -> str:
        async with sem:
            return await ask(prompt)

    brief: dict = {}
    if company_first:   # stage 0: company and interviewer research, cached per company
        web = web or Web(cache)
        brief = await company_stage.research(j.company, j.role, j.post_text, limited, web, cache)
        j.research = (brief["text"] + "\n" + j.research).strip()
    pl = await plan(p, j, limited, company_first)
    qs = []
    qs += [(k, q.replace("{company}", j.company).replace("{role}", j.role)) for k, q in BASE[:4]]
    qs += [("technical", q) for q in pl["technical"]] + [("story", q) for q in pl["story"]]
    qs += [(k, q) for k, q in BASE[4:]]
    ctx = Context(p, f"{j.company} {j.role}\n{j.post_text}\n{j.research}")
    if company_first:
        res = await asyncio.gather(*[make_answer_cf(p, j, brief, k, q, limited, ctx, web) for k, q in qs], return_exceptions=True)
    else:
        res = await asyncio.gather(*[make_answer(p, j, k, q, limited, ctx) for k, q in qs], return_exceptions=True)
    questions, dropped, sources = [], [], []
    for (k, q), r in zip(qs, res):
        if isinstance(r, mock_llm.LLMUnavailable):
            raise r
        if isinstance(r, Exception):
            raise r
        a, fb, used = r
        if a is None:
            dropped.append({"q": q, "kind": k, "findings": [{"rule": f.rule, "why": f.why} for f in fb], "draft": _last.get(q, "")})
            continue
        ke = kitclient.entry_for(k, q)
        e, src = ke["id"], list(ke.get("sources") or [])
        if company_first:
            src = [h.source for h in used]
        sources += [s for s in src if s not in sources]
        i = len(questions)
        questions.append({"id": f"q{i}", "q": q, "a": a, "kind": k, "story": f"a{i}", "answer_points": [a], "theme": "Likely question", "only_if_asked": KIT["kinds"][k]["logistics"],
                          "kit": e, "source": f"Source: {e}", "url": (used[0].source if used else (src[0] if src else "")), "kit_sources": src, "from": [{"id": h.id, "source": h.source, "text": h.text} for h in used], "kit_structure": ke.get("structure") or [], "review": {"verdict": "pass", "note": ("Passed the history gate: no false employer, title, years, team size or number." if company_first else "Passed the copy gate (fragments, concessions, grounding, profile checks)."), "reviewer": "copy-gate"}})
    title = f"{j.company} {j.role}: interview prep"
    return {"venue": j.venue or slug(j.company), "title": title,
            "interview": {"when": j.when, "role": j.role, "role_source": j.role_source, "format": j.format, "rules": "Answer what is asked, then stop or ask a question back. Logistics only if asked."},
            "stories": [], "questions": questions, "script_band": True,
            "cards": [{"id": f"a{i}", "tier": "main", "hook": x["q"], "number": "", "exact": "", "beat": "", "outcome": x["a"]} for i, x in enumerate(questions)],
            "ask_them": [{"id": f"a{i + 1}", "q": q} for i, q in enumerate(pl["asks"])],
            "process": {"themes": [{"name": "Likely questions", "questions": [x["id"] for x in questions], "source": sources[0] if sources else ""}],
                        "tests": []},
            "sources": sources, "generated": {"user": p.user, "dropped": dropped, "mode": "company-first" if company_first else "profile"},
            **({"company": {k: v for k, v in brief.items() if k != "text"}} if company_first else {})}
