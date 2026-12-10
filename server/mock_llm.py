"""The mock interviewer's model calls (follow-up decision now, the debrief rubric later). One backend: the `claude -p` CLI on this box
(the flat subscription; no pay-per-use key). VIZIER_LLM_CMD overrides the command (shlex; the prompt goes on stdin; stdout is the reply).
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


class LLMUnavailable(Exception):
    pass


async def ask(prompt: str, timeout: float = 90, nice: int = 0) -> str:
    c = os.environ.get("VIZIER_LLM_CMD")
    cmd = shlex.split(c) if c and c.strip() else DEFAULT_CMD
    if c is not None and c.strip() in ("", "off"):
        raise LLMUnavailable("no model backend configured (VIZIER_LLM_CMD=off)")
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
