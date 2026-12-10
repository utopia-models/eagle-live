"""Live call analysis: GET /calls/analysis and the `analysis` block of /calls/state, computed while the call runs."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import livecoach
from test_calls import H, run, vz  # noqa: F401

NOW = 1000.0


def L(i, sp, text, t, final=True):
    return {"id": i, "t": NOW + t, "speaker": sp, "text": text, "final": final}


def codes(a):
    return {x["code"] for x in a["alerts"]}


def test_empty():
    a = livecoach.analyze([], NOW)
    assert a["talk_ratio_me"] is None and a["alerts"] == [] and a["silence_s"] is None


def test_talk_ratio_and_monologue_alert():
    long = " ".join(["we do outbound for agencies and it works well"] * 14)
    a = livecoach.analyze([L(1, "THEM", "hi there", 0), L(2, "ME", long, 5), ], NOW + 20)
    assert a["talk_ratio_me"] > 0.9
    assert "monologue" in codes(a) and "talk_ratio" in codes(a)
    assert a["running_turn"]["speaker"] == "ME"


def test_signals_and_alerts_from_them():
    ls = [L(1, "ME", "what is your budget this quarter?", 0),
          L(2, "THEM", "honestly it feels too expensive and we already use Gong", 4)]
    a = livecoach.analyze(ls, NOW + 5)
    assert {"objection", "competitor"} <= set(a["signals"])
    assert "objection" in codes(a) and "competitor" in codes(a)
    assert a["questions"]["me"] == 1 and a["questions"]["me_open"] == 1
    b = livecoach.analyze(ls + [L(3, "THEM", "sounds great, send over the proposal", 8)], NOW + 9)
    assert "buying" in b["signals"] and "buying" in codes(b)


def test_unanswered_question_and_silence():
    ls = [L(1, "THEM", "how much does this cost?", 0)]
    a = livecoach.analyze(ls, NOW + 4)
    assert a["questions"]["unanswered"] == ["how much does this cost?"] and "unanswered" in codes(a)
    assert "silence" in codes(livecoach.analyze(ls, NOW + 12))


def test_interim_line_is_speaking_now_and_fillers():
    ls = [L(1, "ME", " ".join(["um so like basically we do things"] * 8), 0), L(2, "THEM", "go on", 3, final=False)]
    a = livecoach.analyze(ls, NOW + 4)
    assert a["speaking_now"] == "THEM" and a["filler_rate"] > 0.04 and "fillers" in codes(a)


def test_endpoint_state_and_listen_mode(vz):
    v, *_ = vz
    async def f(c):
        await c.post("/calls/start", json={"title": "t"}, headers=H)
        await c.post("/calls/transcript", json={"speaker": "THEM", "text": "that is too expensive for us", "final": True}, headers=H)
        a = await (await c.get("/calls/analysis")).json()
        st = await (await c.get("/calls/state")).json()
        await c.post("/calls/mode", json={"mode": "listen"})
        l = await (await c.get("/calls/analysis")).json()
        return a, st, l
    a, st, l = run(v, f)
    assert a["ok"] and a["analysis"]["signals"]["objection"]["count"] == 1
    assert st["analysis"]["lines"] == 1
    assert l["analysis"] == {"suppressed": True, "mode": "listen"}
