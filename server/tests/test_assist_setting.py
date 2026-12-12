"""Per-call assistance setting (UTO-15596): a started call defaults to full (cards); a call that bars AI defaults to off; the user
lowers it freely and raises it only after a logged one-line notice. The three paths of callpolicy.decide(): default, lower, raise."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import callpolicy as cp  # noqa: E402
from test_calls import H, run, vz  # noqa: E402,F401


def test_default_path_started_call_is_full_and_no_ai_is_off():
    d = cp.decide("Call with Dana", started=True)
    assert (d["mode"], d["assist"], d["default"], d["path"]) == ("full", "cards", "cards", "default")
    assert cp.decide("Call with Dana")["mode"] == "notes-only"          # not started yet: the contact's planned mode
    d = cp.decide("Technical screen (no AI)", started=True)
    assert (d["mode"], d["assist"], d["default"], d["path"]) == ("off", "off", "off", "default")
    assert cp.default_assist("Call with Dana") == "cards" and cp.default_assist("Mercor async") == "off"


def test_lower_path_applies_freely_with_no_notice(capsys):
    for req, mode, assist in (("listen", "listen+build", "listen"), ("off", "off", "off"), ("notes-only", "notes-only", "listen")):
        d = cp.decide("Call with Dana", started=True, requested=req)
        assert (d["mode"], d["assist"], d["path"], d["notice"], d["needs_notice"]) == (mode, assist, "lower", None, False), req
    assert "callpolicy" not in capsys.readouterr().out                 # lowering logs nothing


def test_raise_path_needs_the_notice_then_logs_one_line(capsys):
    held = cp.decide("Interview: Acme. No AI tools allowed", started=True, requested="cards")
    assert held["mode"] == "off" and held["path"] == "held" and held["needs_notice"] is True
    assert held["notice"] and "\n" not in held["notice"] and "bars AI" in held["notice"]
    assert "callpolicy" not in capsys.readouterr().out                 # nothing applied, nothing logged
    up = cp.decide("Interview: Acme. No AI tools allowed", started=True, requested="cards", notice_ack=True)
    assert (up["mode"], up["assist"], up["default"], up["path"]) == ("full", "cards", "off", "raise")
    out = [ln for ln in capsys.readouterr().out.splitlines() if "callpolicy" in ln]
    assert out == [f"vizier: callpolicy: {up['notice']}"]
    # a call not started (planned notes-only) raised to cards also takes the notice
    assert cp.decide("Call with Dana", requested="full")["path"] == "held"


def test_assist_endpoint_lowers_freely_and_raises_after_notice(vz):
    async def f(c):
        await c.post("/calls/start", json={"title": "Call with Dana"}, headers=H)
        st = await (await c.get("/calls/state")).json()
        low = await (await c.post("/calls/assist", json={"assist": "listen"})).json()
        st2 = await (await c.get("/calls/state")).json()
        r = await c.post("/calls/assist", json={"assist": "cards"})
        return st, low, st2, r.status, await r.json()

    st, low, st2, status, up = run(vz[0], f)
    assert st["assist"]["value"] == "cards" and st["assist"]["default"] == "cards" and st["mode"] == "copilot"
    assert low["ok"] and low["assist"]["value"] == "listen" and st2["mode"] == "listen"
    assert status == 200 and up["assist"]["value"] == "cards"            # back up to the default: no notice needed


def test_assist_endpoint_raise_on_no_ai_call_takes_the_notice(vz):
    async def f(c):
        await c.post("/calls/arm", json={"title": "Interview: Acme", "notes": "AI tools are not allowed during this interview."})
        st = await (await c.get("/calls/state")).json()
        r1 = await c.post("/calls/assist", json={"assist": "cards"})
        j1 = await r1.json()
        r2 = await c.post("/calls/assist", json={"assist": "cards", "notice_ack": True})
        j2 = await r2.json()
        start = await c.post("/calls/start", json={}, headers=H)
        st2 = await (await c.get("/calls/state")).json()
        return st, r1.status, j1, r2.status, j2, start.status, st2

    st, s1, j1, s2, j2, s3, st2 = run(vz[0], f)
    assert st["assist"]["value"] == "off" and st["assist"]["default"] == "off"
    assert s1 == 409 and j1["needs_notice"] and j1["notice"]
    assert s2 == 200 and j2["assist"]["value"] == "cards" and j2["assist"]["raised"] is True
    assert s3 == 200 and st2["mode"] == "copilot" and st2["assist"]["value"] == "cards"
