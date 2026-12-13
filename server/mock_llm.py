"""The model calls (mock interviewer follow-ups, the debrief rubric, Prep pack generation). The provider is the customer's choice
(EAGLE_LIVE_LLM); nothing here names a host, a user or a fleet:

  cli (default)   a command on this machine: EAGLE_LIVE_LLM_CMD (shlex; the prompt goes on stdin; stdout is the reply), else the
                  `claude -p` CLI. EAGLE_LIVE_LLM_CMD=off = no model.
  anthropic       bring your own key: the Anthropic Messages API. EAGLE_LIVE_LLM_API_KEY (else ANTHROPIC_API_KEY),
                  EAGLE_LIVE_LLM_MODEL (default claude-sonnet-5-5), EAGLE_LIVE_LLM_URL (default https://api.anthropic.com).
  openai          bring your own key: any OpenAI-compatible /chat/completions endpoint (OpenAI, OpenRouter, Groq, Ollama, a
                  local server). EAGLE_LIVE_LLM_API_KEY (else OPENAI_API_KEY), EAGLE_LIVE_LLM_URL (default https://api.openai.com/v1),
                  EAGLE_LIVE_LLM_MODEL (default gpt-4o-mini).
  off             no model: callers say so (rules fallback, "model unavailable"), never a made-up decision or score.

Unreachable / failing / unparsable = LLMUnavailable, and callers say so: a missing model never becomes a made-up decision or score."""
from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import tempfile

# no tools, no MCP servers, no user hooks or slash commands: a bare completion (measured 14 s instead of 49 s on a loaded box)
DEFAULT_CMD = ["claude", "-p", "--model", "sonnet", "--no-session-persistence", "--output-format", "text", "--strict-mcp-config", "--setting-sources", "project",
               "--tools", "", "--disable-slash-commands"]

PROVIDERS = ("cli", "anthropic", "openai", "off")
DEFAULTS = {"anthropic": ("https://api.anthropic.com", "claude-sonnet-5-5", "ANTHROPIC_API_KEY"),
            "openai": ("https://api.openai.com/v1", "gpt-4o-mini", "OPENAI_API_KEY")}


class LLMUnavailable(Exception):
    pass


def provider() -> str:
    v = (os.environ.get("EAGLE_LIVE_LLM") or "cli").strip().lower()
    if v in ("", "command", "cmd"):
        v = "cli"
    if v in ("none", "disabled"):
        v = "off"
    if v in ("openrouter", "ollama", "groq", "openai-compatible"):
        v = "openai"
    if v not in PROVIDERS:
        raise LLMUnavailable(f"unknown model provider EAGLE_LIVE_LLM={v!r} (one of {', '.join(PROVIDERS)})")
    return v


def settings() -> dict:
    """What the model provider is, for GET /llm and the settings screen. The key itself is never returned, only whether one is set."""
    try:
        p = provider()
    except LLMUnavailable as e:
        return {"provider": None, "error": str(e)}
    if p in DEFAULTS:
        url, model, env_key = DEFAULTS[p]
        return {"provider": p, "url": os.environ.get("EAGLE_LIVE_LLM_URL") or url, "model": os.environ.get("EAGLE_LIVE_LLM_MODEL") or model,
                "key_set": bool(os.environ.get("EAGLE_LIVE_LLM_API_KEY") or os.environ.get(env_key))}
    if p == "cli":
        c = os.environ.get("EAGLE_LIVE_LLM_CMD")
        return {"provider": "off" if c is not None and c.strip() in ("", "off") else "cli",
                "command": (shlex.split(c) if c and c.strip() and c.strip() != "off" else DEFAULT_CMD)[0]}
    return {"provider": "off"}


async def ask(prompt: str, timeout: float = 90, nice: int = 0) -> str:
    p = provider()
    if p == "off":
        raise LLMUnavailable("no model backend configured (EAGLE_LIVE_LLM=off)")
    if p in DEFAULTS:
        return await _ask_http(p, prompt, timeout)
    c = os.environ.get("EAGLE_LIVE_LLM_CMD")
    cmd = shlex.split(c) if c and c.strip() else DEFAULT_CMD
    if c is not None and c.strip() in ("", "off"):
        raise LLMUnavailable("no model backend configured (EAGLE_LIVE_LLM_CMD=off)")
    if nice:   # background work (pack generation) yields to the voice services on a loaded box
        cmd = ["nice", "-n", str(nice), *cmd]
    try:
        p = await asyncio.create_subprocess_exec(*cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                                 cwd=tempfile.gettempdir(), env={**os.environ, "FLEET_NOTIFY": "off"})
        out, err = await asyncio.wait_for(p.communicate(prompt.encode()), timeout)
    except (OSError, asyncio.TimeoutError) as e:
        raise LLMUnavailable(f"model backend unreachable: {type(e).__name__}") from e
    if p.returncode != 0 or not out.strip():
        raise LLMUnavailable(f"model backend failed (exit {p.returncode}): {err.decode(errors='replace').strip()[-160:]}")
    return out.decode(errors="replace").strip()


def http_request(p: str, prompt: str) -> tuple[str, dict, dict]:
    """(url, headers, body) for one completion with the customer's key; split out so tests check it without a network."""
    url, model, env_key = DEFAULTS[p]
    base = (os.environ.get("EAGLE_LIVE_LLM_URL") or url).rstrip("/")
    model = os.environ.get("EAGLE_LIVE_LLM_MODEL") or model
    key = os.environ.get("EAGLE_LIVE_LLM_API_KEY") or os.environ.get(env_key) or ""
    if not key and p == "anthropic":
        raise LLMUnavailable(f"no API key for the {p} provider (set EAGLE_LIVE_LLM_API_KEY or {env_key})")
    if not key and not re.match(r"^https?://(127\.0\.0\.1|localhost)(:|/|$)", base):   # a local Ollama needs no key
        raise LLMUnavailable(f"no API key for the {p} provider (set EAGLE_LIVE_LLM_API_KEY or {env_key})")
    max_tokens = int(os.environ.get("EAGLE_LIVE_LLM_MAX_TOKENS") or 4096)
    if p == "anthropic":
        return (base + "/v1/messages", {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]})
    h = {"content-type": "application/json"}
    if key:
        h["authorization"] = f"Bearer {key}"
    return (base + "/chat/completions", h, {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]})


def http_reply(p: str, d: dict) -> str:
    try:
        if p == "anthropic":
            text = "".join(b.get("text", "") for b in d.get("content") or [] if b.get("type") == "text")
        else:
            text = d["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError, AttributeError) as e:
        raise LLMUnavailable("model reply had an unexpected shape") from e
    if not text.strip():
        raise LLMUnavailable("model reply was empty")
    return text.strip()


async def _ask_http(p: str, prompt: str, timeout: float) -> str:
    import aiohttp
    url, headers, body = http_request(p, prompt)
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as ses:
            async with ses.post(url, headers=headers, json=body) as r:
                raw = await r.text()
                if r.status >= 400:
                    raise LLMUnavailable(f"model backend failed (HTTP {r.status}): {raw.strip()[-160:]}")
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        raise LLMUnavailable(f"model backend unreachable: {type(e).__name__}") from e
    try:
        d = json.loads(raw)
    except ValueError as e:
        raise LLMUnavailable("model reply was not JSON") from e
    return http_reply(p, d)


def parse_json(text: str) -> dict:
    """The first {...} object in the reply (models wrap JSON in prose or fences)."""
    m = re.search(r"\{.*\}", text, re.S)
    try:
        d = json.loads(m.group(0)) if m else None
    except ValueError:
        d = None
    if not isinstance(d, dict):
        raise LLMUnavailable("model reply was not JSON")
    return d


ACTIONS = ("PROBE_RESULT", "PROBE_ACTION", "PROBE_WHY", "CHALLENGE", "MOVE_ON")


def followup_prompt(q: dict, story: dict | None, turns: list[dict]) -> str:
    conv = "\n".join(f"{'INTERVIEWER' if t['role'] == 'interviewer' else 'CANDIDATE'}: {t['text']}" for t in turns)
    facts = f"{story.get('title')}: {story.get('summary')}" if story else "(no story matched)"
    return (
        "You are a strict, fair AI interviewer running a recorded screen. Decide the ONE next move after the candidate's last answer.\n"
        "Moves: PROBE_RESULT (no number or outcome stated), PROBE_ACTION (says 'we' and never what THEY did), PROBE_WHY (a decision with no trade-off),\n"
        "CHALLENGE (the answer contradicts a FACT in the candidate's own story record below; quote the fact), MOVE_ON (the answer is complete).\n"
        "Never reveal how the candidate is doing. One short spoken question, max 25 words, no praise.\n"
        f"QUESTION: {q.get('q')}\nCANDIDATE'S OWN STORY RECORD (ground truth): {facts}\n"
        f"KEY POINTS A GOOD ANSWER HITS: {'; '.join(q.get('answer_points') or [])}\n\nCONVERSATION SO FAR:\n{conv}\n\n"
        'Reply with only JSON: {"action": "<one move>", "text": "<the spoken follow-up, empty for MOVE_ON>"}')


async def decide_followup(q: dict, story: dict | None, turns: list[dict]) -> dict:
    d = parse_json(await ask(followup_prompt(q, story, turns), 60))
    a = str(d.get("action") or "").upper()
    if a not in ACTIONS:
        raise LLMUnavailable("model reply had no valid action")
    text = re.sub(r"\s+", " ", str(d.get("text") or "")).strip()[:240]
    if a != "MOVE_ON" and not text:
        a = "MOVE_ON"
    return {"action": a, "text": "" if a == "MOVE_ON" else text}


def rules_followup(answer: str) -> dict:
    """The honest fallback when the model is unreachable: two plain checks on the words, labelled as rules, never a challenge."""
    words = re.findall(r"[a-z0-9']+", answer.lower())
    if re.search(r"\d", answer) is None and not re.search(r"\b(result|faster|reduced|cut|saved|dropped)\b", answer, re.I):
        return {"action": "PROBE_RESULT", "text": "What was the measurable result?"}
    if words.count("we") > words.count("i") + 1:
        return {"action": "PROBE_ACTION", "text": "What did you personally do?"}
    return {"action": "MOVE_ON", "text": ""}
