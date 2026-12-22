#!/usr/bin/env python3
"""el_sandbox.py: Eagle Live's always-on Daytona sandbox (spec 006, Tyler 12-22: Daytona credits now, Google Cloud later).

  el_sandbox.py up                 create (or find) the sandbox `eagle-live` (labels app=eagle-live), never auto-stopped; prints its id
  el_sandbox.py sh 'CMD'           run CMD in it (bash -lc), print the output, exit with its code
  el_sandbox.py put LOCAL REMOTE   upload one file
  el_sandbox.py id                 print the sandbox id

The key comes from $DAYTONA_API_KEY or Infisical fleet-infra (the fleet's Daytona adapter, remote/adapters/daytona.py), never printed.
Prior art: fleet capacity/overflow.py DaytonaRunner (the same /sandbox and /toolbox/process/execute calls)."""
import importlib.util
import json
import sys
import time
import urllib.request
import uuid
from pathlib import Path

ADAPTER = next(p for p in (Path("/srv/utopia-fleet/remote/adapters/daytona.py"),) if p.is_file())
spec = importlib.util.spec_from_file_location("daytona_adapter", str(ADAPTER))
D = importlib.util.module_from_spec(spec)
spec.loader.exec_module(D)

LABELS = {"app": "eagle-live"}
DOCKERFILE = ("FROM node:22-bookworm\n"
              "RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv python3-pip ffmpeg curl ca-certificates git "
              "&& rm -rf /var/lib/apt/lists/* && curl -fsSL https://tailscale.com/install.sh | sh\n")


def key():
    return D.key()


def find(k):
    for s in D.call("GET", f"{D.API}/sandbox", k).get("items", []):
        if (s.get("labels") or {}).get("app") == "eagle-live" and s.get("state") not in ("destroyed", "destroying", "error", "build_failed"):
            return s
    return None


def up():
    k = key()
    s = find(k)
    if not s:
        s = D.call("POST", f"{D.API}/sandbox", k, {"autoStopInterval": 0, "autoArchiveInterval": 0, "autoDeleteInterval": -1, "labels": LABELS,
                                                  "buildInfo": {"dockerfileContent": DOCKERFILE}, "cpu": 2, "memory": 4, "disk": 10, "public": False}, timeout=300)
    for _ in range(600):
        if s.get("state") == "started":
            break
        if s.get("state") == "stopped":
            D.call("POST", f"{D.API}/sandbox/{s['id']}/start", k, {})
        if s.get("state") in ("error", "build_failed"):
            raise SystemExit(f"sandbox {s.get('state')}: {s.get('errorReason')}")
        time.sleep(2)
        s = D.call("GET", f"{D.API}/sandbox/{s['id']}", k)
    return s["id"]


def sh(cmd, timeout=600):
    k = key()
    s = find(k)
    r = D.call("POST", f"{D.PROXY}/{s['id']}/process/execute", k, {"command": f"bash -lc {json.dumps(cmd)}", "cwd": "/root", "timeout": timeout}, timeout=timeout + 30)
    return int(r.get("exitCode", 1)), str(r.get("result", ""))


def put(local, remote):
    k = key()
    s = find(k)
    b = uuid.uuid4().hex
    data = Path(local).read_bytes()
    body = f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="f"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + data + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(f"{D.PROXY}/{s['id']}/files/upload?path={remote}", method="POST", data=body,
                                 headers={"Authorization": f"Bearer {k}", "Content-Type": f"multipart/form-data; boundary={b}"})
    with urllib.request.urlopen(req, timeout=300):
        pass


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["up"]:
        print(up())
    elif a[:1] == ["id"]:
        print((find(key()) or {}).get("id", ""))
    elif a[:1] == ["sh"]:
        rc, out = sh(a[1], int(a[2]) if len(a) > 2 else 600)
        print(out, end="")
        sys.exit(rc)
    elif a[:1] == ["put"]:
        put(a[1], a[2])
    else:
        print(__doc__)
        sys.exit(2)
