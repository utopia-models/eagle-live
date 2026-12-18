"""Retrieval of public model answers per question (UTO-23053). Prior art: yangshun/tech-interview-handbook (public model answers) and
Exponent's company-specific prep.

For one question: search the public web (Reddit r/cscareerquestions and other threads, Blind, Glassdoor, GitHub interview-answer repos),
read the top pages and have the model COPY OUT the passages that are a model answer to this kind of question. A quote is kept only if it
appears word for word in the page it names, so a source is never invented. The generator then adapts them to the company; the candidate's
career bank is not read here."""
from __future__ import annotations

import asyncio
import hashlib
import re
from dataclasses import dataclass
from typing import Awaitable, Callable

import mock_llm
from .web import Web

Ask = Callable[[str], Awaitable[str]]
# logistics are the candidate's own facts, not something to imitate from the web
SKIP = {"location", "authorization", "start", "travel", "opener"}


@dataclass(frozen=True)
class Hit:
    id: str
    text: str
    source: str
    entry: str = "public"
    score: float = 1.0


def queries(question: str, kind: str, company: str) -> list[str]:
    k = kind.replace("_", " ")
    return [f"{question} sample answer site:reddit.com/r/cscareerquestions", f'"{question}" example answer {company}',
            f"{question} model answer github interview answers", f"{company} interview {k} question answer glassdoor OR teamblind"]


def norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def extract_prompt(question: str, kind: str, company: str, pages: list[dict]) -> str:
    src = "\n\n".join(f"[P{i + 1}] {p['url']}\n{p['text'][:2500]}" for i, p in enumerate(pages))
    return (f"From the web pages below, copy out up to 3 passages that are a spoken MODEL ANSWER to a question like: {question} ({kind.replace('_', ' ')}; the employer is {company}).\n"
            "Copy each passage word for word from the page (40-220 words). Never write, fix or summarize one. If no page has one, return an empty list.\n\n"
            f"PAGES:\n{src or '(none)'}\n\n" 'Reply with only JSON: {"answers": [{"page": <number>, "quote": "<exact passage>"}]}')


async def find(question: str, kind: str, company: str, ask: Ask, web: Web, k: int = 3) -> list[Hit]:
    if kind in SKIP:
        return []
    pages: list[dict] = []
    for q in queries(question, kind, company):
        for r in await asyncio.to_thread(web.search, q, 2):
            if any(p["url"] == r["url"] for p in pages) or len(pages) >= 6:
                continue
            text = await asyncio.to_thread(web.fetch, r["url"], 6000)
            if len(text) > 200:
                pages.append({"url": r["url"], "text": text})
    gs = getattr(web, "github_search", None)
    for q in ([f"interview answers {kind.replace('_', ' ')} questions", "behavioral interview answers examples"] if gs else []):
        for r in await asyncio.to_thread(gs, q, 2):
            if not any(p["url"] == r["url"] for p in pages) and len(pages) < 8:
                text = await asyncio.to_thread(web.fetch, r["url"], 6000)
                if len(text) > 200:
                    pages.append({"url": r["url"], "text": text})
    if not pages:
        return []
    try:
        d = mock_llm.parse_json(await ask(extract_prompt(question, kind, company, pages)))
    except mock_llm.LLMUnavailable:
        return []
    out: list[Hit] = []
    for a in d.get("answers") or []:
        try:
            page = pages[int(a["page"]) - 1]
            quote = re.sub(r"\s+", " ", str(a["quote"])).strip()
        except (KeyError, ValueError, IndexError, TypeError):
            continue
        if len(quote.split()) >= 15 and norm(quote) in norm(page["text"]):   # verbatim in the page it names, or it is dropped
            out.append(Hit("w" + hashlib.sha1((page["url"] + quote).encode()).hexdigest()[:8], quote, page["url"]))
    return out[:k]
