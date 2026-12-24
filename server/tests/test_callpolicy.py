"""T8 call policy: every call defaults full (Tyler 12-19, #208: no default-off for AI-barred interviews), ask -> scoped build job (UTO-11766)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import callpolicy as cp


def test_every_call_defaults_full():
    for t in ("Call with Corey", "AI interview: test", "Alignerr 11:00", "micro1 backend", "Mercor async"):
        assert cp.decide(t, "client")["mode"] == "full"


def test_consent_line_only_for_all_party():
    assert cp.decide("client call", regions=["CA"])["consent_line"]
    assert cp.decide("client call", regions=["VA"])["consent_line"] is None
    assert cp.decide("client call", requested="off", regions=["CA"])["consent_line"] is None


def test_ask_becomes_capped_job():
    assert cp.detect_ask("Could it also build a dashboard for my team?")
    assert not cp.detect_ask("Thanks, see you Tuesday.")
    j = cp.build_job("could it build a dashboard?", "Corey Thomas", "c1")
    assert j["cap_usd"] == 25 and j["kind"] == "build" and j["sandbox"].startswith("corey-thomas-c1.")


def test_decide_three_paths(caplog):
    """UTO-15738: default / lowered / raised-after-notice."""
    d = cp.decide("Call with Dana")
    assert d["mode"] == "full" and d["path"] == "default"
    assert cp.decide("Call with Dana", requested="notes-only")["mode"] == "notes-only"      # lower freely
    assert cp.decide("Call with Dana", requested="off")["path"] == "lowered"
    assert cp.decide("no AI allowed")["mode"] == "full"                                      # #208: no default-off
