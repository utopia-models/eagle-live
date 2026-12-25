"""Prep research (spec 004, Tyler 12-22): the questions engineers report being asked for this company and role, and the answers
engineers who got the job gave, rewritten as the engineer they would hire and true of Tyler.

Every model call is Kimi (flat-subscription CLI); never Claude, never an API key.
  1. research  one Kimi call with web search: posting, company, reported questions and answers, a source URL on each. No reports for
               the company: reports for the same role at similar companies, marked `similar_company`.
  2. answer    one Kimi call: reported answers copied in their wording where true of Tyler; where he lacks the thing, "how I would do it".
  3. check     deterministic (no Egypt/Cairo/travel, every figure in Tyler's record) plus a Kimi review against the record; a failing
               answer is rewritten once as "how I would do it", else dropped.
  4. order     technical first.
Prior art: Final Round AI / Interview Query reported-question banks. `ask` is injected for tests."""
from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
from pathlib import Path
from typing import Awaitable, Callable

Ask = Callable[..., Awaitable[str]]
FLEET = Path(os.environ.get("EAGLE_LIVE_FLEET_DIR", "/srv/utopia-fleet"))
KIMI_BIN = os.environ.get("EAGLE_LIVE_PREP_KIMI_BIN", "/home/kimi/.npm-global/bin/kimi")
BANNED = re.compile(r"(?i)\b(egypt|egyptian|cairo|travel(l?ing|l?ed)?)\b")
KINDS = ("technical", "behavioral", "recruiter")
FIGURE = re.compile(r"\d[\d,.]*\s*%?")
KIMI_OFF = ("Kimi research is off: eagle may no longer run Kimi as the kimi user, whose sudo grant is root (fleet#18872); "
            "it waits for a dedicated prep user with no sudo and its own Kimi login (fleet#18873), then EAGLE_LIVE_PREP_KIMI_CMD")


class ResearchError(Exception):
    pass


def kimi_argv(prompt: str) -> list[str]:
    """`kimi -p PROMPT`, only when this process already is the kimi user (its login lives in its home); never through sudo (fleet#18872).
    EAGLE_LIVE_PREP_KIMI_CMD (shlex, prompt appended) overrides. Any other case raises ResearchError(KIMI_OFF)."""
    c = os.environ.get("EAGLE_LIVE_PREP_KIMI_CMD")
    if c:
        return [*shlex.split(c), prompt]
    if os.environ.get("USER") != "kimi":
        raise ResearchError(KIMI_OFF)
    return [KIMI_BIN, "-p", prompt, "--output-format", "text"]


def kimi_available() -> bool:
    """True when kimi_argv would give a command: EAGLE_LIVE_PREP_KIMI_CMD is set, or this process is the kimi user (fleet#18890)."""
    return bool(os.environ.get("EAGLE_LIVE_PREP_KIMI_CMD")) or os.environ.get("USER") == "kimi"


async def kimi_ask(prompt: str, timeout: float = 600, nice: int = 10) -> str:
    argv = ["nice", "-n", str(nice), *kimi_argv(prompt)] if nice else kimi_argv(prompt)
    try:
        p = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, err = await asyncio.wait_for(p.communicate(), timeout)
    except (OSError, asyncio.TimeoutError) as e:
        raise ResearchError(f"Kimi unreachable: {type(e).__name__}") from e
    if p.returncode != 0 or not out.strip():
        raise ResearchError(f"Kimi failed (exit {p.returncode}): {err.decode(errors='replace').strip()[-200:]}")
    return out.decode(errors="replace")


def extract_json(text: str):
    """The last <json>...</json> block of a reply (Kimi's progress lines before it are ignored)."""
    blocks = re.findall(r"<json>(.*?)</json>", text, re.S)
    if not blocks:
        raise ResearchError("Kimi reply had no <json> block")
    try:
        return json.loads(blocks[-1])
    except ValueError as e:
        raise ResearchError(f"Kimi reply was not valid JSON: {e}") from e


def truth_corpus() -> str:
    """The only experience an answer may claim: the facts file, candidate notes and the career bullets."""
    parts = []
    for rel in ("docs/tyler/facts.md", "resume/tyler/candidate.yaml"):
        try:
            parts.append((FLEET / rel).read_text())
        except OSError:
            pass
    try:
        import yaml
        bank = yaml.safe_load((FLEET / "resume/tyler/bank.yaml").read_text()) or {}
        parts.append("Career bullets:\n" + "\n".join("- " + str(b["text"]) for b in bank.get("bullets") or [] if b.get("text")))
    except Exception:  # noqa: BLE001 - a missing bank is a thinner corpus, never a made-up one
        pass
    return "\n\n".join(parts)


def _figures(text: str) -> set[str]:
    return {re.sub(r"[\s,]", "", m).rstrip(".") for m in FIGURE.findall(text) if len(re.sub(r"\D", "", m)) >= 2 or "%" in m}


def problems(a: str, corpus: str, question: str = "") -> list[str]:
    """Deterministic true-of-Tyler check of one answer: [] when it passes."""
    out = []
    if BANNED.search(a):
        out.append("mentions Egypt, Cairo or travel")
    if (bad := sorted(_figures(a) - _figures(corpus) - _figures(question))):
        out.append("figures not in Tyler's record: " + ", ".join(bad[:4]))
    if len(a.split()) < 12:
        out.append("not a full spoken answer")
    return out


def research_prompt(company: str, role: str, notes: str, posting_url: str, when: str) -> str:
    return f"""Research for a job interview. Company: {company}. Role: {role or "(not on record: find the engineering role this call most likely belongs to from the company's open roles, and say which and why)"}. Call: {when}.
Invite notes: {notes[:1200] or "(none)"}. Posting link, if known: {posting_url or "(none)"}.

Use web search and fetch. Find, with the exact page URL for each item:
1. The job posting text for this role (careers page, Greenhouse, Ashby, Lever) and a 5-line company summary.
2. Interview questions engineers REPORT being asked for this company and role: Reddit, Glassdoor, Blind, LeetCode discuss, Greenhouse/Ashby/Lever, Hacker News, blogs. Technical questions first. Keep the reporter's wording.
3. For each, the answer the engineer who got the job reports giving, or what the report says a good answer covered.
4. Few or no public reports for the company: use reports for the same role at similar companies and set similar_company true on each; never present them as this company's.
Never invent a question, answer, quote or URL: an item without a page you actually read does not go in.

Reply with ONLY this, after any work:
<json>{{"company":"", "company_summary":"markdown", "role":"", "role_source":"url or why", "posting_url":"", "posting":"posting text as markdown",
"reported":[{{"q":"", "kind":"technical|behavioral|recruiter", "reported_answer":"", "source":"https://...", "source_kind":"reddit|glassdoor|blind|leetcode|greenhouse|ashby|blog|other", "similar_company":false}}],
"ask_them":["questions Tyler should ask them"]}}</json>"""


def answer_prompt(company: str, role: str, items: list[dict], corpus: str) -> str:
    rows = "\n".join(f"{i}. [{x['kind']}] {x['q']}\n   reported: {x.get('reported_answer', '')}" for i, x in enumerate(items))
    return f"""Write the candidate's spoken interview answers, as the engineer {company} would hire for {role or "this role"}. Copy what engineers who got the job reported: keep their structure and wording where it is true of Tyler.

TRUTH (the ONLY experience Tyler may claim; copy numbers exactly; never add a figure, employer, tool or result not here):
{corpus[:14000]}

Rules:
- First person, 60 to 110 words, spoken, formal, no contractions. Answer first, then one real proof from TRUTH, then why it fits {company}.
- Where Tyler has not done the thing, do not claim it: say what he would do, starting "How I would do it:". basis = "how-i-would". Where TRUTH backs it, basis = "done".
- Location is Fairfax, VA. Never mention Egypt, Cairo or travel.

Questions:
{rows}

Reply with ONLY: <json>[{{"i":0,"a":"the answer","basis":"done|how-i-would"}}]</json>"""


def review_prompt(items: list[dict], corpus: str) -> str:
    rows = "\n".join(f"{i}. {x['a']}" for i, x in enumerate(items))
    return f"""Check each answer against TRUTH. An answer FAILS if it claims any employer, project, tool use, result, number, credential or title TRUTH does not support (a plan phrased "how I would do it" is fine).
TRUTH:
{corpus[:14000]}

Answers:
{rows}

Reply with ONLY: <json>[{{"i":0,"ok":true,"why":"if not ok: the unsupported claim"}}]</json>"""


def order(qs: list[dict]) -> list[dict]:
    """Technical first, then behavioral, then recruiter; reported order kept inside each group."""
    rank = {k: i for i, k in enumerate(KINDS)}
    return sorted(qs, key=lambda q: rank.get(q.get("kind"), len(KINDS)))


def reported_md(company: str, items: list[dict]) -> str:
    out = [f"# Reported interview questions: {company}", ""]
    for x in items:
        tag = " (similar company, not this one)" if x.get("similar_company") else ""
        out += [f"- **{x['q']}** [{x['kind']}]{tag}", f"  - reported: {x.get('reported_answer', '')}", f"  - source: {x['source']} ({x.get('source_kind', '')})"]
    return "\n".join(out)


def _clean(items) -> list[dict]:
    out = []
    for x in items if isinstance(items, list) else []:
        if isinstance(x, dict) and str(x.get("q") or "").strip() and re.match(r"https?://", str(x.get("source") or "")):
            k = str(x.get("kind") or "").lower()
            out.append({**x, "q": str(x["q"]).strip(), "kind": k if k in KINDS else "behavioral", "source": str(x["source"]).strip()})
    return out


def _by_i(rows) -> dict[int, dict]:
    return {int(a["i"]): a for a in rows if isinstance(a, dict) and "i" in a}


async def research(company: str, role: str = "", notes: str = "", posting_url: str = "", when: str = "", ask: Ask = kimi_ask,
                   corpus: str | None = None) -> dict:
    """-> {company, role, role_source, company_md, posting_md, reported_md, questions, ask_them, dropped, similar}.
    ResearchError when Kimi cannot be reached or nothing sourced came back: never a made-up pack."""
    corpus = truth_corpus() if corpus is None else corpus
    r = extract_json(await ask(research_prompt(company, role, notes, posting_url, when), timeout=900))
    items = order(_clean(r.get("reported")))[:14]
    if not items:
        raise ResearchError("no sourced question found for " + company)
    rl = r.get("role") or role
    for i, a in _by_i(extract_json(await ask(answer_prompt(company, rl, items, corpus), timeout=420))).items():
        if 0 <= i < len(items):
            items[i]["a"], items[i]["basis"] = str(a.get("a") or "").strip(), a.get("basis") or "how-i-would"
    for x in items:
        x.setdefault("a", "")
        x.setdefault("basis", "how-i-would")
    live = [x for x in items if x["a"]]
    bad = {id(x): problems(x["a"], corpus, x["q"]) for x in live}
    if live:
        rv = _by_i(extract_json(await ask(review_prompt(live, corpus), timeout=300)))
        for j, x in enumerate(live):
            if not (rv.get(j) or {}).get("ok", False):
                bad[id(x)].append("review: " + str((rv.get(j) or {}).get("why") or "no verdict")[:160])
    failing = [x for x in live if bad[id(x)]]
    if failing:   # one rewrite as "how I would do it", then the same deterministic check; still failing = dropped
        redo = [{**x, "reported_answer": "(rewrite as how Tyler would do it; claim no experience) " + "; ".join(bad[id(x)])} for x in failing]
        for k, a in _by_i(extract_json(await ask(answer_prompt(company, rl, redo, corpus), timeout=420))).items():
            if 0 <= k < len(failing):
                failing[k]["a"], failing[k]["basis"] = str(a.get("a") or "").strip(), "how-i-would"
    kept = [x for x in items if x["a"] and not problems(x["a"], corpus, x["q"]) and (x not in failing or x["basis"] == "how-i-would")]
    dropped = [x["q"] for x in items if x not in kept]
    if not kept:
        raise ResearchError("no answer passed the true-of-Tyler check; nothing saved")
    return {"company": r.get("company") or company, "role": rl, "role_source": r.get("role_source") or "",
            "company_md": str(r.get("company_summary") or ""), "posting_md": str(r.get("posting") or ""),
            "posting_url": str(r.get("posting_url") or ""), "reported_md": reported_md(company, items),
            "questions": [{"id": f"q{n + 1}", "q": x["q"], "a": x["a"], "kind": x["kind"], "source": x["source"], "source_kind": x.get("source_kind", ""),
                           "basis": x["basis"], "similar_company": bool(x.get("similar_company")), "reported_answer": x.get("reported_answer", "")}
                          for n, x in enumerate(kept)],
            "ask_them": [str(a) for a in r.get("ask_them") or []][:6], "dropped": dropped, "similar": any(x.get("similar_company") for x in kept)}
