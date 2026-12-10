#!/usr/bin/env python3
"""Refresh the bundled kit snapshot (server/prepgen/kit.json `entries`) from a resource-kit checkout's map.yaml (domain interview_prep).
  python3 scripts/kit-sync.py /path/to/resource-kit/map.yaml        rewrites the snapshot's entries; kinds (gate bands) are kept"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
os.environ["VIZIER_KIT_MAP"] = sys.argv[1]
from prepgen import kitclient  # noqa: E402

snap = Path(kitclient.__file__).with_name("kit.json")
d = json.loads(snap.read_text())
d["entries"] = [e for e in kitclient.entries()]
snap.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
print(f"{len(d['entries'])} entries")
