"""UTO-11765: the bank importer is generic and one-way; bullets and skills become notes, internal role notes are not carried."""
import importlib.util

import pytest

pytest.importorskip("yaml")
from pathlib import Path

spec = importlib.util.spec_from_file_location("pfb", Path(__file__).resolve().parents[2] / "scripts" / "profile-from-bank.py")
pfb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pfb)

BANK = {"candidate": {"location": "Austin, TX", "work_authorization": "authorized to work in the US", "current_title": "SRE", "never_mention_to_employers": ["Berlin"]},
        "roles": [{"id": "r1", "kind": "job", "org": "Acme", "title": "SRE", "start": "2023-01", "end": "present", "order": 1, "note": "INTERNAL date conflict", "desc": "ran on-call"},
                  {"id": "p1", "kind": "project", "org": "Side Thing", "order": 2}],
        "bullets": [{"id": "b1", "role": "r1", "text": "Cut p99 latency by 40%.", "status": "confirmed"}, {"id": "b2", "role": "r1", "text": "x", "status": "rejected"}],
        "skills": [{"id": "s1", "label": "Languages", "details": "Go, Python"}]}


def test_convert():
    d = pfb.convert(BANK, "sam")
    assert d["user"] == "sam" and d["location"] == "Austin, TX" and d["never_mention"] == ["Berlin"]
    assert [r["org"] for r in d["roles"]] == ["Acme"] and d["roles"][0]["summary"] == "ran on-call" and "INTERNAL" not in str(d)
    assert [n["id"] for n in d["notes"]] == ["b1", "s1"] and d["notes"][0]["text"] == "At Acme: Cut p99 latency by 40%." and d["notes"][1]["kind"] == "skill"
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from prepgen import profile
    assert profile.from_dict(d).hard_checks() == {"location": ["Austin"], "authorization": ["authorized"], "intro": ["Acme"]}
