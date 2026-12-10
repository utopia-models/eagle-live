"""Practice mode (mock interviewer, scored replay) and the AI-interview capture refusal."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_calls import H, run, vz  # noqa: F401

STAR = ("When our team had a flaky eval suite I was responsible for it, so I built a harness and I measured every run. "
        "As a result we cut failures by 40% and shipped faster. ") * 3


def test_three_question_mock_writes_score_card(vz):
    v, tmp, _ = vz
    async def f(c):
        s = await (await c.post("/calls/practice/start", json={"venue": "alignerr"})).json()
        for i in range(3):
            txt = STAR if i == 0 else "um, like, I basically did stuff, you know"
            r = await (await c.post(f"/calls/practice/{s['id']}/answer", json={"i": i, "text": txt, "seconds": 75 if i == 0 else 10})).json()
            assert "replay" in r
        card = await (await c.post(f"/calls/practice/{s['id']}/finish")).json()
        got = await (await c.get(f"/calls/practice/{s['id']}")).json()
        return s, card, got
    s, card, got = run(v, f)
    assert len(s["questions"]) == 3 and card["answered"] == 3 and got["id"] == s["id"]
    assert card["answers"][0]["star_missing"] == [] and card["answers"][0]["score"] > card["answers"][1]["score"]
    assert card["fillers"] >= 5 and card["star_gaps"]["result"] >= 2


def test_ai_interview_event_refuses_capture(vz, capsys):
    v, *_ = vz
    async def f(c):
        a = await c.post("/calls/start", json={"title": "AI interview: test"}, headers=H)
        await c.post("/calls/arm", json={"title": "x"})
        ok = await c.post("/calls/start", json={"title": "Client call"}, headers=H)
        await c.post("/calls/start", json={"title": "ai interview: x"}, headers=H)
        return a.status, ok.status, (await (await c.get("/calls/state")).json())["active"]
    a, ok, active = run(v, f)
    assert a == 409 and ok == 200 and active is True
    assert "AI interview: capture refused" in capsys.readouterr().out
