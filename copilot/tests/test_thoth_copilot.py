"""Deterministic checks for thoth_copilot (Kimi ACP framing, screen question detection, lean prompts)."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import thoth_copilot as tc  # noqa: E402


def test_clean_ocr_drops_buttons_and_garbage():
    raw = "Continue\nTell me about a time you improved a slow API.\n----\nab\nSettings\nHow would you design a rate limiter?"
    lines = tc.clean_ocr_lines(raw)
    assert lines == ["Tell me about a time you improved a slow API.", "How would you design a rate limiter?"]


def test_find_screen_question_picks_new_question_only_once():
    lines = ["Tell me about a time you improved a slow API.", "How would you design a rate limiter?", "Continue"]
    q1 = tc.find_screen_question(lines, set())
    assert q1 == "Tell me about a time you improved a slow API."
    q2 = tc.find_screen_question(lines, {q1.lower()})
    assert q2 == "How would you design a rate limiter?"
    assert tc.find_screen_question(lines, {q1.lower(), q2.lower()}) is None
    assert tc.find_screen_question(["> which subscription has quota?", "$ how do you deploy this?"], set()) is None


def test_pack_brief_reads_stamped_pack(tmp_path):
    pack = tmp_path / "acme.json"
    pack.write_text(json.dumps({"interview": {"role": "SWE", "format": "async", "rules": "STAR"},
                                "questions": [{"q": "Tell me about yourself", "a": "I am Sam at Acme."}],
                                "ask_them": [{"q": "What does the trial look like?"}]}))
    b = tc.pack_brief(pack)
    assert "Q: Tell me about yourself" in b and "A: I am Sam at Acme." in b and "ASK THEM: What does the trial look like?" in b
    assert tc.pack_brief(tmp_path / "missing.json") == ""


def test_compact_brief_prefers_pack_then_live_and_caps_size(tmp_path):
    pack = tmp_path / "acme.json"
    pack.write_text(json.dumps({"questions": [{"q": "Q1", "a": "A1"}]}))
    orig = tc.PREP_PACK
    try:
        tc.PREP_PACK = pack
        assert "Q: Q1" in tc.compact_brief({"brief": "legacy"})
        tc.PREP_PACK = tmp_path / "missing.json"
        assert len(tc.compact_brief({"brief": "x" * 20000})) == 6000
        assert tc.compact_brief({"brief": "short brief"}) == "short brief"
    finally:
        tc.PREP_PACK = orig


def test_kimi_acp_jsonrpc_framing_and_chunk_collection():
    class FakeProc:
        def __init__(self, replies):
            self.stdin = self
            self.writes = []
            self.replies = list(replies)
            self.stdout = self

        def write(self, b):
            self.writes.append(json.loads(b))

        def flush(self):
            pass

        def fileno(self):
            return 0

        def readline(self):
            return json.dumps(self.replies.pop(0)) + "\n"

    replies = [
        {"jsonrpc": "2.0", "method": "session/update", "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": '{"asked":"q",'}}}},
        {"jsonrpc": "2.0", "method": "session/update", "params": {"update": {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": "ignore"}}}},
        {"jsonrpc": "2.0", "method": "session/update", "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": '"say":"a","next":"n"}'}}}},
        {"jsonrpc": "2.0", "id": 1, "result": {"stopReason": "end_turn"}},
    ]
    k = tc.KimiACP()
    k.proc = FakeProc(replies)
    k._read_msg = lambda timeout: json.loads(k.proc.readline())
    res, text = k._call("session/prompt", {"sessionId": "s", "prompt": []}, timeout=1)
    assert res["stopReason"] == "end_turn"
    assert text == '{"asked":"q","say":"a","next":"n"}'
    assert k.proc.writes[0]["method"] == "session/prompt"


def test_setup_home_has_no_api_key():
    cfg = (HERE / "copilot_home" / "config.toml").read_text()
    assert "api_key" not in cfg and "anthropic" not in cfg.lower() and "claude" not in cfg.lower()
    unit = (HERE.parent / "deploy" / "eagle-live-copilot.service").read_text()
    assert "ExecStart=" in unit and "calls_producer.py copilot" not in unit


def test_private_text_comes_from_the_profile_file(tmp_path, monkeypatch):
    import private_profile as pp
    f = tmp_path / "p.yaml"
    f.write_text("employer_safe_rules: 'RULES FROM FILE'\nfix_say_fallback: 'fallback from file'\n")
    monkeypatch.setenv("THOTH_PROFILE", str(f))
    assert tc.employer_rules() == "RULES FROM FILE" and pp.get("fix_say_fallback") == "fallback from file"
    monkeypatch.setenv("THOTH_PROFILE", str(tmp_path / "none.yaml"))
    assert "HARD RULES" in tc.employer_rules() and "ACME-ONLY-RULE" not in tc.employer_rules()
