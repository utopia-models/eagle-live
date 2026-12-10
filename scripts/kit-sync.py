#!/usr/bin/env python3
"""Refresh the bundled kit snapshot (server/prepgen/kit.json `entries`) from a resource-kit checkout (UTO-11765).

  python3 scripts/kit-sync.py /srv/resource-kit            reads interview/index.json + interview/*.yaml + corpus/all.jsonl
Copyleft rows (GPL, AGPL, LGPL) are never copied; only permissive rows (MIT, Apache-2.0, CC-BY-4.0) ship in this public repo, each with its
license and source URL. Rows marked 'all rights reserved' stay in the kit and never enter the snapshot. The kit's own paraphrased examples
(interview/*.yaml `examples`) are copied with their source URL. Run niced; rewrites kit.json only when the content changed."""
import json
import re
import sys
from pathlib import Path

import yaml

OK_LICENSE = {"mit", "apache-2.0", "cc-by-4.0"}
KINDS = {"tell-me-about-yourself": ["intro"], "why-this-role-company": ["why_role"], "why-leaving": ["leave"], "clients-stakeholders": ["clients"],
         "hard-technical-problem": ["technical", "story"], "cloud-aws": ["technical"], "ai-llm-agents": ["technical"], "system-design-screen": ["technical"],
         "conflict": ["story"], "failure-mistake": ["story"], "leadership-no-authority": ["story"], "working-independently": ["story", "clients"],
         "logistics": ["location", "authorization", "start", "travel"], "salary": ["salary"], "questions-to-ask": []}
FROM = {"free_text": "notes", "skills": "notes", "current_role": "profile", "top_projects": "notes", "years": "profile", "posting": "post", "company": "post"}
MAX_CORPUS = 10


def convert(kit: Path) -> list[dict]:
    idx = json.loads((kit / "interview/index.json").read_text())
    rows: dict[str, list] = {}
    for ln in (kit / "corpus/all.jsonl").read_text().splitlines():
        r = json.loads(ln)
        if str(r.get("license", "")).lower() in OK_LICENSE and str(r.get("source_url", "")).startswith("http") and r.get("answer") and r.get("question"):
            rows.setdefault(r["question_type"], []).append(r)
    out = []
    for t, meta in idx["types"].items():
        y = yaml.safe_load((kit / f"interview/interview-{t}.yaml").read_text())
        ex = [{"question": (y.get("question_variants") or [""])[0], "text": e["text"], "source": e["url"], "license": "kit paraphrase"}
              for e in y.get("examples") or [] if e.get("text") and str(e.get("url", "")).startswith("http")]
        ex += [{"question": r["question"], "text": re.sub(r"\s+", " ", r["answer"]).strip()[:1200], "source": r["source_url"], "license": r["license"]}
               for r in rows.get(t, [])[:MAX_CORPUS]]
        out.append({"id": y["id"], "title": y.get("title", ""), "qtypes": KINDS.get(t, []), "variants": y.get("question_variants") or [],
                    "scores": y.get("what_interviewer_scores", ""),
                    "structure": [f"{s['step']}: {s['say']} (about {s.get('seconds', '?')} s)" for s in y.get("structure") or []],
                    "slots": [{"name": s["slot"], "from": FROM.get(s.get("from"), "notes"), "hint": f"fills {s.get('fills_step', '')}. If missing: {s.get('fallback', '')}"} for s in y.get("slot_map") or []],
                    "examples": ex, "template": y.get("template", ""),
                    "rules": list(y.get("copy_rules") or []) + ["Avoid: " + a for a in y.get("anti_patterns") or []],
                    "sources": [s["url"] for s in y.get("sources") or [] if str(s.get("url", "")).startswith("http")]})
    return out


def main():
    kit = Path(sys.argv[1])
    snap = Path(__file__).resolve().parents[1] / "server/prepgen/kit.json"
    d = json.loads(snap.read_text())
    legacy = [e for e in d["entries"] if e["id"].startswith("interview-") and not e.get("variants")]
    new = convert(kit)
    new_ids = {e["id"] for e in new}
    d["entries"] = new + [e for e in legacy if e["id"] not in new_ids]
    text = json.dumps(d, indent=2, ensure_ascii=False) + "\n"
    if text != snap.read_text():
        snap.write_text(text)
    print(f"{len(new)} kit entries, {sum(len(e['examples']) for e in new)} examples, {len(legacy)} legacy fallbacks kept")


if __name__ == "__main__":
    main()
