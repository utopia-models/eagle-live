"""T8 call policy: client calls default full, interviews always off, ask -> scoped build job (UTO-11766)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import callpolicy as cp


def test_client_full_interview_off():
    assert cp.decide("Call with Corey", "client")["mode"] == "full"
    for t in ("AI interview: test", "Alignerr 11:00", "micro1 backend", "Mercor async"):
        assert cp.decide(t, "client")["mode"] == "off"
    assert cp.decide("AI interview", requested="full")["mode"] == "off"


def test_consent_line_only_for_all_party():
    assert cp.decide("client call", regions=["CA"])["consent_line"]
    assert cp.decide("client call", regions=["VA"])["consent_line"] is None
    assert cp.decide("Mercor", regions=["CA"])["consent_line"] is None


def test_ask_becomes_capped_job():
    assert cp.detect_ask("Could it also build a dashboard for my team?")
    assert not cp.detect_ask("Thanks, see you Tuesday.")
    j = cp.build_job("could it build a dashboard?", "Corey Thomas", "c1")
    assert j["cap_usd"] == 25 and j["kind"] == "build" and j["sandbox"].startswith("corey-thomas-c1.")
