"""Stage 0 of a company-first pack (UTO-23053): company and interviewer research, cached per company.

Reads public pages (the company's site, careers page, engineering blog, and interview write-ups on Glassdoor, Blind and Reddit)
and has the model write a brief from ONLY those pages: product, customers, values, the role, what interviewers there look for.
Every claim carries the URL it came from; a URL the model was not shown is dropped. The brief is about the COMPANY. It holds
nothing about the candidate, and nothing here reads the career bank."""
from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Awaitable, Callable

import mock_llm
from .web import Web

Ask = Callable[[str], Awaitable[str]]
TTL = 14 * 86400
FIELDS = ("product", "customers", "values", "role", "interviewers_look_for")


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "company"


def queries(company: str, role: str) -> list[tuple[str, str]]:
    return [("site", f"{company} official site about product customers"), ("careers", f"{company} careers values culture"),
            ("blog", f"{company} engineering blog"), ("glassdoor", f"{company} {role} interview questions glassdoor"),
            ("blind", f"{company} interview blind teamblind"), ("reddit", f"{company} {role} interview reddit")]


def brief_prompt(company: str, role: str, post: str, pages: list[dict]) -> str:
    src = "\n\n".join(f"[S{i + 1}] {p['url']} ({p['kind']})\n{p['text'][:2500]}" for i, p in enumerate(pages))
    return (f"You write a company brief for a candidate preparing to interview for the {role} role at {company}. Use ONLY the sources and job post below; "
            "never add a fact they do not contain, and leave a field empty rather than guess.\n"
            f"JOB POST:\n{post[:4000] or '(none)'}\n\nSOURCES:\n{src or '(none)'}\n\n"
            'Reply with only JSON: {"product": "<what the company sells, 1-2 sentences>", "customers": "<who buys it>", "values": "<stated values or culture>", '
            '"role": "<what the job post asks for, 1-2 sentences>", "interviewers_look_for": "<what interviewers there say they score or ask, from the interview write-ups>", '
            '"used": [<numbers of the sources you drew from, e.g. 1, 3>]}')


def render(brief: dict) -> str:
    L = [f"Company brief for {brief['company']} ({brief['role']}):"]
    L += [f"- {k.replace('_', ' ')}: {brief[k]}" for k in FIELDS if brief.get(k)]
    return "\n".join(L)


async def research(company: str, role: str, post: str, ask: Ask, web: Web, cache: Path | None = None) -> dict:
    """-> brief {company, role, product, customers, values, role, interviewers_look_for, sources[{url, kind}], text, fetched}.
    Cached per company+role for 14 days when `cache` is a directory. With no reachable source the brief says so (empty fields, no sources)."""
    f = (cache / f"company-{slug(company)}-{slug(role)}.json") if cache else None
    if f and f.is_file():
        try:
            d = json.loads(f.read_text())
            if time.time() - d["fetched"] < TTL:
                return d
        except (OSError, ValueError, KeyError):
            pass
    pages: list[dict] = []
    for kind, q in queries(company, role):
        for r in await asyncio.to_thread(web.search, q, 2):
            if any(p["url"] == r["url"] for p in pages):
                continue
            text = await asyncio.to_thread(web.fetch, r["url"], 2500)
            if len(text) > 200:
                pages.append({"url": r["url"], "kind": kind, "text": text})
    brief = {"company": company, "role": role, **{k: "" for k in FIELDS}, "sources": [], "fetched": time.time()}
    if pages:
        try:
            d = mock_llm.parse_json(await ask(brief_prompt(company, role, post, pages)))
        except mock_llm.LLMUnavailable:
            d = {}
        for k in FIELDS:
            brief[k] = str(d.get(k) or "").strip()[:700]
        used = {int(x) for x in (d.get("used") or []) if str(x).isdigit()}
        brief["sources"] = [{"url": p["url"], "kind": p["kind"]} for i, p in enumerate(pages) if (i + 1) in used]
    brief["text"] = render(brief)
    if f and brief["sources"]:
        cache.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(brief, indent=1, ensure_ascii=False))
    return brief
