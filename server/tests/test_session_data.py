"""session_data: the Session tab's header and log are computed from the stores (UTO-13289 follow-up, Tyler 12-11)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import session_data as sd  # noqa: E402


def row(i, t, kind, payload, name=None):
    return {"id": i, "t": t, "kind": kind, "payload": payload, "name": name}


def test_sends_dedupe_name_and_describe():
    rows = [row(3, 1000, "matrix_sms_result", {"ok": True, "to": "+1", "files": 1, "event_ids": ["a", "b"]}),
            row(2, 1030, "matrix_sms_result", {"ok": True, "to": "+1", "files": 1, "event_ids": ["c", "d"]}),
            row(1, 1001, "contact_outbound", {"ok": True, "status": "sent", "to": "+1", "line": "571", "send_id": "a"}, "Kerim Idris"),
            row(0, 900, "matrix_sms_result", {"ok": False, "error": "REFUSED"})]
    ev = sd.send_events(rows)
    assert [e["text"] for e in ev] == ["Kerim: link + video sent (571)"]


def test_takes_distinct():
    rows = [row(2, 5, "take.recorded", {"take_id": "t1", "item_id": "warm-account:yusuf-1211"}),
            row(1, 4, "take.recorded", {"take_id": "t1", "item_id": None})]
    assert [e["text"] for e in sd.take_events(rows)] == ["Take recorded: yusuf-1211"]


def test_block_reads_files(tmp_path, monkeypatch):
    (tmp_path / "session.json").write_text(json.dumps({"block": "B-1", "opened": "2026-12-11T11:13:25Z", "status": "open", "items": ["UTO-13475"]}))
    (tmp_path / "session.md").write_text("block: B-1 · SESSION 13:15-18:30 Cairo (x)\n## Open Feature and UTO numbers\n- 13472\n\n## Next\n")
    monkeypatch.setattr(sd, "STATE", tmp_path)
    b = sd.block()
    assert b["id"] == "B-1" and b["start_hm"] == "13:15" and b["end_hm"] == "18:30" and {"13472", "13475"} <= b["numbers"]


def test_build_header_and_one_source_failing(monkeypatch):
    monkeypatch.setattr(sd, "block", lambda: {"id": "B-1", "start": 1.0, "start_hm": "13:15", "end_hm": "18:30", "numbers": set(), "open": True})
    monkeypatch.setattr(sd, "ledger_rows", lambda since: [row(1, 10, "take.recorded", {"take_id": "x", "item_id": "a:b"})])
    monkeypatch.setattr(sd, "pr_events", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(sd, "card_events", lambda since: [])
    monkeypatch.setattr(sd, "next_label", lambda now: "Kyle 18:00")
    d = sd.build(now=100.0)
    assert d["header"] == "B-1 · 13:15-18:30 Cairo · 0 sent · 1 recorded · 0 PRs · 0 cards · next: Kyle 18:00"
    assert "prs" in d["errors"] and d["events"][0]["text"] == "Take recorded: b"


def test_list_from_another_machine(monkeypatch):
    """EAGLE_LIVE_SESSION_DATA_CMD: the list comes ready-made from the machine that has the stores; a status set here in the last 10 minutes wins."""
    there = {"header": "B-1 · 2 sent", "events": [{"t": 1, "kind": "send", "text": "x"}], "errors": {}, "status": {"doing": None, "source": "from the session file"}}
    monkeypatch.setenv("EAGLE_LIVE_SESSION_DATA_CMD", "/usr/bin/curl -sf 'http://stores:1/session'")
    monkeypatch.setattr(sd, "_cache", {})
    seen = []
    monkeypatch.setattr(sd, "_run", lambda cmd, timeout=25: seen.append(cmd) or json.dumps(there))
    monkeypatch.setattr(sd, "status_view", lambda now: {"doing": None, "source": "from the session file"})
    assert sd.build(100.0) == there and seen == [["/usr/bin/curl", "-sf", "http://stores:1/session"]]
    monkeypatch.setattr(sd, "status_view", lambda now: {"doing": {"text": "a take"}, "source": "set by Eagle"})
    assert sd.build(101.0)["status"]["doing"] == {"text": "a take"} and len(seen) == 1      # one read is kept 15 s


def test_list_from_another_machine_that_does_not_answer(monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_SESSION_DATA_CMD", "false")
    monkeypatch.setattr(sd, "_cache", {})
    d = sd.build(1000.0)
    assert d["events"] == [] and d["errors"] == {"remote": "RuntimeError"} and d["header"] == "session list not readable" and "status" in d
