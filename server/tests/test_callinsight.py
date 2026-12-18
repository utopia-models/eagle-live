"""Post-call analysis (UTO-23055): questions, answers vs prep, what landed, outcome, pass/fail correlation."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import callinsight  # noqa: E402
from test_calls import H, run, vz  # noqa: F401,E402

GOOD = ("I cut p95 latency by 40% on the checkout API. The situation was a slow endpoint, my task was to fix it before launch. "
        "I profiled it with py-spy, I rewrote the N+1 query, and as a result latency dropped from 900 ms to 540 ms and we shipped on time. "
        "I also added a regression test so it stayed fast over the next two releases of the service.")
BAD = "um maybe we sort of did something with the team, I guess it was fine"


def L(sp, t):
    return {"speaker": sp, "text": t, "final": True}


def test_turns_pair_questions_with_answers():
    ts = callinsight.turns([L("THEM", "Tell me about a hard bug?"), L("ME", "It was a race."), L("ME", "I fixed it."), L("THEM", "Why?")])
    assert ts[0]["answer"] == "It was a race. I fixed it." and ts[1]["answer"] == ""


def test_good_answer_lands_bad_does_not():
    g = callinsight.score_turn("Tell me about a time you improved performance", GOOD)
    b = callinsight.score_turn("Tell me about a time you improved performance", BAD)
    assert g["landed"] and g["axes"]["star"] and g["axes"]["specific"] and g["axes"]["ownership"]
    assert not b["landed"] and b["notes"] and g["score"] > b["score"]


def test_prep_coverage_flags_leaving_the_prepared_answer():
    s = callinsight.score_turn("why this role?", "Because the weather is nice today and I like pizza a lot indeed", "mission alignment infrastructure ownership")
    assert s["prep_coverage"] == 0 and "left the prepared answer" in s["notes"]


def test_outcome_and_correlation(tmp_path):
    for i, (txt, out) in enumerate([(GOOD, "pass"), (GOOD, "pass"), (BAD, "fail"), (BAD, "pending")]):
        a = callinsight.build({"id": f"c{i}", "title": "t", "lines": [L("THEM", "Tell me about a time you improved performance?"), L("ME", txt)]})
        callinsight.save(tmp_path, a)
        if out != "pending":
            callinsight.set_outcome(tmp_path, f"c{i}", out, f"row-{i}")
    d = callinsight.dashboard(tmp_path)
    assert d["decided"] == 3 and d["passed"] == 2
    assert d["correlation"]["star"]["pass_rate_with"] == 1.0 and d["correlation"]["star"]["pass_rate_without"] == 0.0
    assert {c["id"]: c["tracker_row"] for c in d["calls"]}["c0"] == "row-0"
    try:
        callinsight.set_outcome(tmp_path, "c0", "maybe")
        assert False
    except ValueError:
        pass


def test_rerun_keeps_outcome(tmp_path):
    a = callinsight.build({"id": "x", "lines": [L("THEM", "q?"), L("ME", GOOD)]})
    callinsight.save(tmp_path, a)
    callinsight.set_outcome(tmp_path, "x", "pass")
    callinsight.save(tmp_path, callinsight.build({"id": "x", "lines": [L("THEM", "q?"), L("ME", GOOD)]}))
    assert callinsight.load(tmp_path, "x")["outcome"] == "pass"


def test_call_end_writes_analysis_and_outcome_endpoint(vz):
    v, tmp, _ = vz
    async def f(c):
        await c.post("/calls/start", json={"title": "Acme interview"}, headers=H)
        await c.post("/calls/transcript", json={"speaker": "THEM", "text": "Tell me about a time you improved performance?", "final": True}, headers=H)
        await c.post("/calls/transcript", json={"speaker": "ME", "text": GOOD, "final": True}, headers=H)
        end = await (await c.post("/call/end", json={}, headers=H)).json()
        aid = end["analysis_id"]
        a = await (await c.get(f"/calls/insights/{aid}", headers=H)).json()
        o = await (await c.post(f"/calls/insights/{aid}/outcome", json={"outcome": "pass", "tracker_row": "Acme"}, headers=H)).json()
        bad = await c.post(f"/calls/insights/{aid}/outcome", json={"outcome": "huh"}, headers=H)
        d = await (await c.get("/calls/insights", headers=H)).json()
        return a, o, bad.status, d
    a, o, bad, d = run(v, f)
    assert a["questions"] == 1 and a["turns"][0]["landed"] and a["outcome"] == "pending"
    assert o["outcome"] == "pass" and bad == 400
    assert d["calls"][0]["tracker_row"] == "Acme" and d["passed"] == 1


def test_no_transcript_writes_nothing(vz):
    v, tmp, _ = vz
    async def f(c):
        await c.post("/calls/start", json={"title": "t"}, headers=H)
        return await (await c.get("/calls/insights", headers=H)).json()
    assert run(v, f)["calls"] == []


def test_email_fills_outcome(tmp_path):
    callinsight.save(tmp_path, callinsight.build({"id": "a1", "title": "Acme interview", "lines": [L("THEM", "q?"), L("ME", GOOD)]}))
    assert callinsight.classify_email("Next steps", "We'd like to schedule the next round") == "pass"
    assert callinsight.classify_email("Update", "Unfortunately we decided to pursue other candidates") == "fail"
    assert callinsight.apply_email(tmp_path, "x@other.com", "Re: Globex", "Unfortunately no") is None
    a = callinsight.apply_email(tmp_path, "hr@acme.com", "Acme update", "Unfortunately we will not be moving forward")
    assert a["outcome"] == "fail" and callinsight.load(tmp_path, "a1")["outcome"] == "fail"


def test_email_endpoint_and_postcall_summary(vz):
    v, tmp, _ = vz
    async def f(c):
        await c.post("/calls/start", json={"title": "Acme interview"}, headers=H)
        await c.post("/calls/transcript", json={"speaker": "THEM", "text": "Tell me about a time you improved performance?", "final": True}, headers=H)
        await c.post("/calls/transcript", json={"speaker": "ME", "text": GOOD, "final": True}, headers=H)
        end = await (await c.post("/call/end", json={"summary": "x"}, headers=H)).json()
        m = await (await c.post("/calls/insights/email", json={"from": "hr@acme.com", "subject": "Acme next steps", "body": "We'd like to schedule the next round"}, headers=H)).json()
        return end, m
    end, m = run(v, f)
    assert end["postcall"]["analysis_summary"].startswith("1 question") and m["matched"] and m["outcome"] == "pass"
