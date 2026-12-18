"""Card 63dba0cc (Tyler 12-18): Eagle Live loads a pack only if the generator built it and its gate passed; a new pack replaces the old whole."""
import json
from pathlib import Path

import pytest

import practice_live
from prepgen import seal

SHIPPED = sorted((Path(__file__).resolve().parent.parent / "prep").glob("*.json"))


def _pack():
    return json.loads(SHIPPED[0].read_text())


def test_shipped_packs_are_sealed():
    assert SHIPPED
    for f in SHIPPED:
        assert seal.problem(json.loads(f.read_text())) == "", f.name


def test_hand_written_pack_refused():
    p = {k: v for k, v in _pack().items() if k != "built"}
    assert "no seal" in seal.problem(p)


def test_hand_edit_refused():
    p = _pack()
    p["questions"][0]["a"] = p["questions"][0]["a"] + " Edited by hand."
    assert "edited" in seal.problem(p)


def test_failing_pack_is_never_sealed():
    p = {k: v for k, v in _pack().items() if k != "built"}
    p["questions"][0]["a"] = ""
    with pytest.raises(ValueError):
        seal.seal(p)


def test_loader_skips_unsealed_and_replace_is_whole(tmp_path, monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_PREP_DIR", str(tmp_path))
    raw = {k: v for k, v in _pack().items() if k != "built"}
    (tmp_path / "zzz.json").write_text(json.dumps(raw))
    assert practice_live.load_pack("zzz") is None   # hand-written file in the data dir: refused
    (tmp_path / "zzz.json").unlink()
    (tmp_path / "Terac.json").write_text("{}")
    seal.replace(tmp_path, "terac", seal.seal(raw), lambda p, s: p.write_text(s))
    assert [f.name for f in tmp_path.glob("*.json")] == ["terac.json"]
    assert seal.problem(json.loads((tmp_path / "terac.json").read_text())) == ""
