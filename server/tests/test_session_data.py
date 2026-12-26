"""session_data: the Session tab's header and log are computed from the stores (UTO-13289 follow-up, Tyler 12-11)."""
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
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


def remote(monkeypatch, tmp_path, run):
    """build() against another machine: `run` stands in for the command; this server's own files are in tmp_path."""
    monkeypatch.setenv("EAGLE_LIVE_SESSION_DATA_CMD", "/usr/bin/curl -sf 'http://stores:1/session'")
    monkeypatch.setattr(sd, "_remote", {"at": float("-inf"), "cmd": None, "v": None, "err": ""})
    monkeypatch.setattr(sd, "STATUS_PATH", tmp_path / "session-status.json")
    monkeypatch.setattr(sd, "STATE", tmp_path)
    monkeypatch.setattr(sd, "_run", run)


THERE = {"header": "B-1 · 2 sent", "events": [{"t": 1, "kind": "send", "text": "x"}], "errors": {},
         "status": {"doing": {"text": "from there"}, "next": [], "blocked": [], "source": "from the session file"}}


def test_list_from_another_machine(monkeypatch, tmp_path):
    seen = []
    remote(monkeypatch, tmp_path, lambda cmd, timeout=25: seen.append((cmd, timeout)) or json.dumps(THERE))
    now = 100_000.0
    assert sd.build(now) == THERE
    mine = {"doing": {"text": "a take"}, "next": [], "blocked": []}
    sd.STATUS_PATH.write_text(json.dumps({**mine, "t": now - sd.STATUS_FRESH - 1}))      # set here, but too long ago
    assert sd.build(now)["status"] == THERE["status"]
    sd.STATUS_PATH.write_text(json.dumps({**mine, "t": now - 5}))
    assert sd.build(now)["status"]["doing"] == {"text": "a take"} and sd.build(now)["events"] == THERE["events"]
    assert seen == [(["/usr/bin/curl", "-sf", "http://stores:1/session"], sd.REMOTE_TIMEOUT)] and sd.REMOTE_TIMEOUT < 15      # one read, kept


def test_another_machine_that_fails_is_asked_once_for_all_callers(monkeypatch, tmp_path):
    seen = []

    def hang(cmd, timeout=25):
        seen.append(cmd)
        time.sleep(0.1)
        raise subprocess.TimeoutExpired(cmd, timeout)
    remote(monkeypatch, tmp_path, hang)
    with ThreadPoolExecutor(6) as ex:
        out = list(ex.map(lambda _: sd.build(1000.0), range(6)))
    assert len(seen) == 1
    for d in out:
        assert d["events"] == [] and d["errors"] == {"remote": "TimeoutExpired"} and d["header"] == "session list not readable"
        assert d["status"] == {"doing": None, "next": [], "blocked": [], "source": "from the session file", "at": 1000.0}


def test_an_answer_that_is_no_list_is_an_error(monkeypatch, tmp_path):
    remote(monkeypatch, tmp_path, lambda cmd, timeout=25: "[]")
    assert sd.build(1.0)["errors"] == {"remote": "ValueError"}
