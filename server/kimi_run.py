"""kimi_run.py: the one runner for every one-shot Eagle Live model call on Kimi (spec 003, FR-006; Tyler 12-22: every model call on Kimi, never Claude).

`kimi -p <prompt> --output-format stream-json` on the flat-subscription Kimi Code CLI (the same binary and login the call copilot's warm
`kimi acp` uses). Used by server/mock_llm.py (prep packs, the practice interviewer, the debrief rubric), copilot/postcall.py and
copilot/briefs.py. The warm per-question path of the live copilot stays in copilot/thoth_copilot.py (ACP).

  EAGLE_LIVE_KIMI_BIN    the kimi binary (default: `kimi` on PATH, else ~/.npm-global/bin/kimi)
  EAGLE_LIVE_KIMI_HOME   KIMI_CODE_HOME for the call (default: THOTH_COPILOT_HOME, else the environment's own)
  EAGLE_LIVE_KIMI_MODEL  a model alias for -m (default: the home's default_model)

Never a Claude binary, never an API key: a command whose program is `claude` is refused in mock_llm, and nothing here reads a key.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import tempfile


class KimiUnavailable(Exception):
    pass


def kimi_bin() -> str:
    b = os.environ.get("EAGLE_LIVE_KIMI_BIN") or shutil.which("kimi") or os.path.expanduser("~/.npm-global/bin/kimi")
    return b


def command(prompt: str, nice: int = 0) -> list[str]:
    cmd = [kimi_bin(), "-p", prompt, "--output-format", "stream-json"]
    m = os.environ.get("EAGLE_LIVE_KIMI_MODEL")
    if m:
        cmd += ["-m", m]
    return ["nice", "-n", str(nice), *cmd] if nice else cmd


def env() -> dict:
    e = {**os.environ, "FLEET_NOTIFY": "off"}
    home = os.environ.get("EAGLE_LIVE_KIMI_HOME") or os.environ.get("THOTH_COPILOT_HOME")
    if home:
        e["KIMI_CODE_HOME"] = home
    return e


def parse(stdout: str) -> str:
    """The assistant's text from the stream-json lines (warnings and meta lines are skipped)."""
    parts = []
    for raw in (stdout or "").splitlines():
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("role") == "assistant" and isinstance(d.get("content"), str):
            parts.append(d["content"])
    return "".join(parts).strip()


async def ask(prompt: str, timeout: float = 90, nice: int = 0) -> str:
    try:
        p = await asyncio.create_subprocess_exec(*command(prompt, nice), stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                                                 stderr=asyncio.subprocess.PIPE, cwd=tempfile.gettempdir(), env=env())
        out, err = await asyncio.wait_for(p.communicate(), timeout)
    except (OSError, asyncio.TimeoutError) as e:
        raise KimiUnavailable(f"kimi unreachable: {type(e).__name__}") from e
    text = parse(out.decode(errors="replace"))
    if p.returncode != 0 or not text:
        raise KimiUnavailable(f"kimi failed (exit {p.returncode}): {err.decode(errors='replace').strip()[-160:]}")
    return text


def ask_sync(prompt: str, timeout: float = 180, nice: int = 0) -> str:
    """The same call for the batch jobs (brief and post-call builders), which are not async."""
    try:
        r = subprocess.run(command(prompt, nice), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout,
                           cwd=tempfile.gettempdir(), env=env())
    except (OSError, subprocess.SubprocessError) as e:
        raise KimiUnavailable(f"kimi unreachable: {type(e).__name__}") from e
    text = parse(r.stdout)
    if r.returncode != 0 or not text:
        raise KimiUnavailable(f"kimi failed (exit {r.returncode}): {(r.stderr or '').strip()[-160:]}")
    return text
