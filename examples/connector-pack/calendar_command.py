"""An example calendar connector pack: EAGLE_LIVE_CALENDAR=module:/path/to/calendar_command.py

A pack is a Python file with events(start, end) -> list of {summary, start, end, all_day?, status?} (ISO times; sync or
async). This one runs a command you name in CALENDAR_PACK_CMD that prints that JSON list, the way a team plugs in its own
calendar tool. Keep a private pack outside this repo (a tenant's own repo or config folder) and point EAGLE_LIVE_CALENDAR at it.
"""
import json
import os
import shlex
import subprocess


def events(start, end):
    cmd = shlex.split(os.environ["CALENDAR_PACK_CMD"]) + [start.isoformat(), end.isoformat()]
    return json.loads(subprocess.run(cmd, capture_output=True, check=True, timeout=60).stdout)
