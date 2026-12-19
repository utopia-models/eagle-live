"""Tyler 12-19: the no-AI / AI-interview capture guardrail was removed. Even when an invite says "no AI" or "AI interview",
Eagle Live still starts capture and feeds cards in copilot mode (bars_ai stays as a text classifier only)."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import callpolicy as cp  # noqa: E402
from test_calls import H, run, vz  # noqa: E402,F401


def test_no_ai_wording_bars_ai():
    for t in ("Technical screen (no AI)", "Interview: Acme. No AI tools allowed", "AI tools are not allowed during the interview",
              "Please complete this without the use of AI", "Do not use ChatGPT or any AI", "Use of AI is prohibited",
              "LLMs are not permitted", "AI interview: Patronus", "AI-free coding round", "no-AI rule applies"):
        assert cp.bars_ai(t), t
        assert cp.decide(t, "client")["mode"] == "full", t
    for t in ("Call with Corey", "Interview: Mercor", "AI engineer interview prep", "We build AI agents", "Needs assessment", ""):
        assert not cp.bars_ai(t), t


def test_no_ai_in_invite_notes_still_captures_and_cards(vz):
    v, *_ = vz

    async def f(c):
        arm = await (await c.post("/calls/arm", json={"title": "Interview: Acme backend",
                                                      "notes": "Camera on. AI tools are not allowed during this interview."})).json()
        state = await (await c.get("/calls/state")).json()
        start = await c.post("/calls/start", json={}, headers=H)
        start_t = await c.post("/calls/start", json={"title": "Interview: Acme backend"}, headers=H)
        card = await c.post("/calls/card", json={"asked": "a", "say": "b", "next": "c"}, headers=H)
        after = await (await c.get("/calls/state")).json()
        return arm, state, start.status, await start.json(), start_t.status, card.status, after
    arm, state, s1, j1, s2, _card, after = run(v, f)
    assert arm["armed"]["no_ai"] is True and arm["mode"] == "copilot"
    assert s1 == 200 and s2 == 200
    assert after["active"] is True and len(after["cards"]) == 1


def test_no_ai_title_still_starts_capture(vz):
    v, *_ = vz

    async def f(c):
        r = await c.post("/calls/start", json={"title": "Coding round - no AI"}, headers=H)
        tr = await c.post("/calls/transcript", json={"speaker": "THEM", "text": "Tell me about yourself", "final": True}, headers=H)
        return r.status, tr.status
    s, ts = run(v, f)
    assert s == 200 and ts == 200


def test_next_ordinary_call_is_copilot_again(vz):
    v, *_ = vz

    async def f(c):
        await c.post("/calls/arm", json={"title": "Screen", "markdown": "# Screen\nNo AI assistance is permitted."})
        mid = await (await c.get("/calls/state")).json()
        arm2 = await (await c.post("/calls/arm", json={"title": "Call with Corey"})).json()
        start = await c.post("/calls/start", json={}, headers=H)
        return mid, arm2, start.status
    mid, arm2, s = run(v, f)
    assert mid["mode"] == "copilot" and mid["armed"]["no_ai"] is True
    assert arm2["mode"] == "copilot" and arm2["policy"] is None and "no_ai" not in arm2["armed"]
    assert s == 200


def test_ordinary_interview_still_copilot(vz):
    v, *_ = vz

    async def f(c):
        arm = await (await c.post("/calls/arm", json={"title": "Interview: Acme", "notes": "We build AI agents for clinics."})).json()
        start = await c.post("/calls/start", json={}, headers=H)
        return arm, start.status
    arm, s = run(v, f)
    assert arm["mode"] == "copilot" and arm["policy"] is None and s == 200


def test_calendar_event_description_bars_ai():
    import practice_live as pl
    now = dt.datetime.now(dt.timezone.utc)
    t = lambda **k: {"start": (now - dt.timedelta(minutes=1)).isoformat(), "end": (now + dt.timedelta(minutes=1)).isoformat(), **k}
    assert pl.match_interview([t(summary="Interview: Acme", description="Note: no AI tools may be used.")], now)
    assert pl.match_interview([t(summary="Interview: Acme", description="Use of AI is not allowed")], now)
    assert pl.match_interview([t(summary="Interview: Acme", description="Agenda: system design")], now) is None


def test_ics_event_keeps_description():
    import providers
    ics = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:Interview: Acme\r\nDTSTART:20261212T150000Z\r\nDTEND:20261212T160000Z\r\n"
           "DESCRIPTION:Camera on\\, no AI tools allowed.\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
    evs = providers.parse_ics(ics)
    assert "no AI tools allowed" in evs[0]["description"]
