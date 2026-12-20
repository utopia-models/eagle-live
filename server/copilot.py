"""The call copilot: a Kimi model that listens to the open call's transcript and answers the questions put to us.

Copied from live meeting copilots (Otter / Cluely: live transcript -> LLM with the meeting's context -> on-screen prompt). Here the
transcript is the one the capture chain already posts (POST /calls/transcript, /lines); the answer lands as a card on Eagle Live
(`calls_put_card`), the same card the app draws as the big SAY THIS line.

The model is Kimi, never Claude (Tyler 12-19: "I want the Kimi model ... in the background, not Claude"):
  EAGLE_LIVE_COPILOT_CMD    a command that reads the prompt on stdin and prints the reply (the flat-subscription `kimi` CLI on the box
                            that has it, e.g. `kimi --print`); a command whose program is `claude` is refused.
  EAGLE_LIVE_COPILOT_KEY    else Kimi's own API (Moonshot, OpenAI-compatible) with this key (else KIMI_API_KEY / MOONSHOT_API_KEY);
  EAGLE_LIVE_COPILOT_URL    default https://api.moonshot.ai/v1 ;  EAGLE_LIVE_COPILOT_MODEL default kimi-k2-turbo-preview.
  EAGLE_LIVE_COPILOT=off    switches the copilot off for the whole server.
Whoever listens is a prompt and a context, not an agent: any agent updates them with POST /calls/copilot {prompt, context}.
Unreachable or failing = no card and a visible `error` in GET /calls/copilot; a missing model never becomes a made-up answer.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import tempfile

DEFAULT_URL = "https://api.moonshot.ai/v1"
DEFAULT_MODEL = "kimi-k2-turbo-preview"
TIMEOUT_S = 9.0          # a card inside 10 s of the question
RECENT_LINES = 14

DEFAULT_PROMPT = (
    "You are the live call copilot for the person marked ME. You hear the call as a transcript (ME = us, THEM = the other side). "
    "THEM just asked a question. Answer it for ME to say out loud: first person, plain, 1 to 3 short sentences, using ONLY facts in the "
    "CONTEXT below or said earlier in the call. If the context does not contain the fact, say what to ask or offer instead and set "
    "confidence to low; never invent a number, name, date or claim."
)

_Q_START = re.compile(r"^\W*(what|how|why|who|where|when|which|can|could|would|will|do|does|did|is|are|was|were|have|has|tell me|walk me|"
                      r"describe|help me understand|talk me through)\b", re.I)


class CopilotUnavailable(Exception):
    pass


def enabled_by_env() -> bool:
    return (os.environ.get("EAGLE_LIVE_COPILOT") or "on").strip().lower() not in ("off", "0", "no", "false")


def settings() -> dict:
    """What the copilot runs on, for GET /calls/copilot. The key itself is never returned."""
    cmd = (os.environ.get("EAGLE_LIVE_COPILOT_CMD") or "").strip()
    if cmd:
        return {"backend": "cli", "command": shlex.split(cmd)[0], "model": "kimi"}
    key = _key()
    return {"backend": "kimi-api", "url": os.environ.get("EAGLE_LIVE_COPILOT_URL") or DEFAULT_URL,
            "model": os.environ.get("EAGLE_LIVE_COPILOT_MODEL") or DEFAULT_MODEL, "key_set": bool(key)}


def configured() -> bool:
    s = settings()
    return s["backend"] == "cli" or bool(s.get("key_set"))


def _key() -> str:
    for k in ("EAGLE_LIVE_COPILOT_KEY", "KIMI_API_KEY", "MOONSHOT_API_KEY"):
        if os.environ.get(k):
            return os.environ[k]
    return ""


def is_question(text: str) -> bool:
    t = (text or "").strip()
    return len(t.split()) >= 3 and ("?" in t or bool(_Q_START.match(t)))


def pending_question(lines: list[dict], answered: set) -> dict | None:
    """The newest FINAL line from THEM that asks something and has not been answered yet; None while the other side is
    mid-sentence, or when ME already spoke after it (we answered ourselves)."""
    for i in range(len(lines) - 1, -1, -1):
        l = lines[i]
        if l.get("speaker") == "ME" and l.get("final") and len((l.get("text") or "").split()) >= 6:
            return None
        if l.get("speaker") == "THEM" and l.get("final"):
            return l if l.get("id") not in answered and is_question(l.get("text", "")) else None
    return None


def build_prompt(question: dict, lines: list[dict], title: str, context: str, prompt: str = "") -> str:
    recent = [l for l in lines if l.get("final") or l.get("id") == question.get("id")][-RECENT_LINES:]
    tr = "\n".join(f"{l.get('speaker', 'THEM')}: {l.get('text', '')}" for l in recent)
    return (f"{(prompt or DEFAULT_PROMPT).strip()}\n\nCALL: {title or '(untitled)'}\n\nCONTEXT:\n{(context or '(none)').strip()[:12000]}\n\n"
            f"TRANSCRIPT (latest last):\n{tr}\n\nQUESTION TO ANSWER: {question.get('text', '')}\n\n"
            'Reply with one JSON object only: {"say": "<what ME says>", "next": "<one short follow-up to ask or do, or empty>", '
            '"confidence": "high|medium|low"}')


def parse_reply(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    d = None
    if m:
        try:
            d = json.loads(m.group(0))
        except ValueError:
            d = None
    if not isinstance(d, dict) or not str(d.get("say") or "").strip():
        say = (text or "").strip()
        if not say:
            raise CopilotUnavailable("model reply was empty")
        return {"say": say[:900], "next": "", "confidence": "low"}
    conf = d.get("confidence") if d.get("confidence") in ("high", "medium", "low") else "medium"
    return {"say": str(d["say"]).strip(), "next": str(d.get("next") or "").strip(), "confidence": conf}


async def ask(prompt: str, timeout: float = TIMEOUT_S) -> str:
    cmd = (os.environ.get("EAGLE_LIVE_COPILOT_CMD") or "").strip()
    if cmd:
        argv = shlex.split(cmd)
        if os.path.basename(argv[0]).lower().startswith("claude"):
            raise CopilotUnavailable("the copilot runs on Kimi, not Claude: EAGLE_LIVE_COPILOT_CMD points at claude")
        try:
            p = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                                                     stderr=asyncio.subprocess.PIPE, cwd=tempfile.gettempdir())
            out, err = await asyncio.wait_for(p.communicate(prompt.encode()), timeout)
        except (OSError, asyncio.TimeoutError) as e:
            raise CopilotUnavailable(f"kimi command unreachable: {type(e).__name__}") from e
        if p.returncode != 0 or not out.strip():
            raise CopilotUnavailable(f"kimi command failed (exit {p.returncode}): {err.decode(errors='replace').strip()[-160:]}")
        return out.decode(errors="replace").strip()
    key = _key()
    if not key:
        raise CopilotUnavailable("no Kimi access: set EAGLE_LIVE_COPILOT_CMD (kimi CLI) or EAGLE_LIVE_COPILOT_KEY")
    import aiohttp
    base = (os.environ.get("EAGLE_LIVE_COPILOT_URL") or DEFAULT_URL).rstrip("/")
    body = {"model": os.environ.get("EAGLE_LIVE_COPILOT_MODEL") or DEFAULT_MODEL, "max_tokens": 400, "temperature": 0.3,
            "messages": [{"role": "user", "content": prompt}]}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as ses:
            async with ses.post(base + "/chat/completions", headers={"authorization": f"Bearer {key}", "content-type": "application/json"}, json=body) as r:
                raw = await r.text()
                if r.status >= 400:
                    raise CopilotUnavailable(f"kimi API failed (HTTP {r.status}): {raw.strip()[-160:]}")
        return (json.loads(raw)["choices"][0]["message"]["content"] or "").strip()
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        raise CopilotUnavailable(f"kimi API unreachable: {type(e).__name__}") from e
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise CopilotUnavailable("kimi reply had an unexpected shape") from e


async def answer(question: dict, lines: list[dict], title: str, context: str, prompt: str = "", ask_fn=None) -> dict:
    """One question -> {"say","next","confidence"}; raises CopilotUnavailable."""
    return parse_reply(await (ask_fn or ask)(build_prompt(question, lines, title, context, prompt)))


async def replay(lines: list[dict], context: str, title: str = "", prompt: str = "", ask_fn=None) -> list[dict]:
    """Run a recorded transcript through the copilot: the answer to every question THEM asks, in order. [{asked, say, next, confidence}]"""
    out, seen = [], []
    for i, l in enumerate(lines):
        if l.get("speaker") == "THEM" and l.get("final", True) and is_question(l.get("text", "")):
            q = {**l, "id": l.get("id", i)}
            r = await answer(q, [{**x, "final": True} for x in lines[: i + 1]], title, context, prompt, ask_fn)
            out.append({"asked": l["text"], **r})
    return out
