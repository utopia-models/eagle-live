#!/usr/bin/env python3
"""Seed a Eagle Live profile from a resume bank YAML (candidate block + roles + bullets + skills), one way. Generic: any user with such a bank.

  python3 profile-from-bank.py BANK.yaml --user NAME [--put URL --secret-file F]   (default: print the profile JSON)

Writes no secrets: it reads the bank and either prints the profile or PUTs it to a Eagle Live /profile (the write secret is read from a file
and sent as a header, never printed). Bullets and skills become NOTES (what the user says about their own work), roles keep org/title/dates."""
import argparse
import json
import sys
import urllib.request
from pathlib import Path

import yaml

SKIP = {"rejected", "retired", "draft-rejected"}


def convert(bank: dict, user: str) -> dict:
    c = bank.get("candidate") or {}
    roles = [{"org": r["org"], "title": r.get("title", ""), "start": str(r.get("start") or ""), "end": str(r.get("end") or ""), "summary": r.get("desc", "")}
             for r in sorted(bank.get("roles") or [], key=lambda r: r.get("order", 99)) if r.get("kind") in ("job", "freelance", "internship", None) and r.get("org")]
    org = {r["id"]: r["org"] for r in bank.get("roles") or []}
    notes = []
    for b in bank.get("bullets") or []:
        if b.get("status") in SKIP or not b.get("text"):
            continue
        where = org.get(b.get("role"), "")
        notes.append({"id": str(b["id"]), "text": (f"At {where}: " if where else "") + b["text"], "kind": "achievement", "org": where})
    for s in bank.get("skills") or []:
        if s.get("details"):
            notes.append({"id": str(s["id"]), "text": f"{s.get('label', 'Skills')}: {s['details']}", "kind": "skill"})
    return {"user": user, "name": c.get("name", ""), "title": c.get("current_title", ""), "location": c.get("location", ""),
            "work_authorization": c.get("work_authorization", ""), "roles": roles, "notes": notes, "never_mention": c.get("never_mention_to_employers", [])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bank")
    ap.add_argument("--user", required=True)
    ap.add_argument("--put")
    ap.add_argument("--secret-file")
    a = ap.parse_args()
    prof = convert(yaml.safe_load(Path(a.bank).read_text()) or {}, a.user)
    if not a.put:
        json.dump(prof, sys.stdout, indent=1, ensure_ascii=False)
        return
    h = {"Content-Type": "application/json", "X-Eagle-Live-Write": Path(a.secret_file).read_text().strip()}
    r = urllib.request.urlopen(urllib.request.Request(f"{a.put.rstrip('/')}/profile?user={a.user}", json.dumps(prof).encode(), h, method="PUT"))
    print(r.status, f"{len(prof['notes'])} notes, {len(prof['roles'])} roles")


if __name__ == "__main__":
    main()
