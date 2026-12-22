import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import postcall as P

FIX = Path(__file__).parent / "fixtures" / "call_transcript.jsonl"
BRIEF = {"person": {"name": "Pat Lee", "email": "pat@acme.com"}, "company": "Acme", "history": ["Upwork client"]}
REPLY = """SUMMARY:
- Pat needs a bot for the Acme support inbox, about 200 tickets a day.
- Budget is about $3,000 a month.
NEXT STEPS:
- Tyler | 2026-12-04 | Send a scoped proposal
- Pat | 2026-12-07 | Send the Zendesk export
"""


def test_read_lines_keeps_only_final_lines():
    ls = P.read_lines(FIX)
    assert [r["id"] for r in ls] == [1, 2, 3, 4]


def test_read_lines_takes_last_call_after_gap(tmp_path):
    f = tmp_path / "c.jsonl"
    f.write_text(json.dumps({"ev": "line", "speaker": "ME", "text": "old", "ts": 1}) + "\n" + FIX.read_text())
    assert [r["text"][:6] for r in P.read_lines(f)][0] == "Thanks"
    assert len(P.read_lines(f, since=0)) == 5


def test_no_lines_skips(tmp_path, capsys):
    f = tmp_path / "e.jsonl"; f.write_text('{"ev": "claude_up", "ts": 1}\n')
    assert P.main(["--log", str(f), "--dry-run"]) == 0
    assert "skipped" in capsys.readouterr().out


def test_parse_and_cap():
    r = P.parse(REPLY)
    assert len(r["summary"]) == 2 and r["next_steps"][0] == {"owner": "Tyler", "date": "2026-12-04", "what": "Send a scoped proposal"}
    many = "SUMMARY:\n" + "".join(f"- b{i}\n" for i in range(9)) + "NEXT STEPS:\n- none agreed\n"
    r = P.parse(many)
    assert len(r["summary"]) == 5 and r["next_steps"] == []


def test_prompt_has_transcript_brief_and_date():
    p = P.prompt(P.read_lines(FIX), BRIEF)
    assert "THEM: Yes, around two hundred" in p and "Upwork client" in p and "ignored" not in p and "CALL DATE: 2026-" in p


def test_summarize_with_fake_runner():
    seen = []
    res = P.summarize(P.read_lines(FIX), BRIEF, runner=lambda t: seen.append(t) or REPLY)
    assert res["lines"] == 4 and res["brief_used"] and res["summary"][0].startswith("Pat needs") and "TRANSCRIPT" in seen[0]


def test_empty_model_reply_is_an_error():
    try:
        P.summarize(P.read_lines(FIX), None, runner=lambda t: "sorry")
    except RuntimeError:
        return
    assert False
