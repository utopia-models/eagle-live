"""An example model connector pack: VIZIER_LLM=module:/path/to/llm_command.py

A pack is a Python file with complete(prompt) -> str (sync or async). This one pipes the prompt to a command you name in
LLM_PACK_CMD and returns its stdout, the way a team plugs in its own gateway, CLI wrapper or key vault. Keep a private pack
outside this repo (a tenant's own repo or config folder) and point VIZIER_LLM at it.
"""
import os
import shlex
import subprocess


def complete(prompt):
    cmd = shlex.split(os.environ["LLM_PACK_CMD"])
    return subprocess.run(cmd, input=prompt, capture_output=True, text=True, check=True, timeout=120).stdout
