"""The Kimi call copilot: a question from THEM on an open call becomes a card; never Claude; replay answers from the context."""
import asyncio, json, sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import copilot
from test_calls import H, load, run  # noqa: F401
from test_calls import vz  # noqa: F401

CONTEXT = "Acme pays $4,000 a month. Pilot starts 3 Feb. Our lead is Dana. We integrate with HubSpot and Salesforce."
CALL = [
    {"speaker": "THEM", "text": "Thanks for joining.", "final": True},
    {"speaker": "THEM", "text": "What does the pilot cost per month?", "final": True},
    {"speaker": "ME", "text": "Good question, let me pull that up for you now.", "final": True},
    {"speaker": "THEM", "text": "When would we start?", "final": True},
    {"speaker": "THEM", "text": "Which CRMs do you integrate with?", "final": True},
]


def fake(prompt: str) -> str:
    facts = {"cost": ("It is $4,000 a month.", "high"), "start": ("The pilot starts 3 Feb.", "high"), "CRM": ("HubSpot and Salesforce.", "high")}
    q = prompt.split("QUESTION TO ANSWER:")[1].split("\n")[0]
    for k, (say, conf) in facts.items():
        if k in q:
            return json.dumps({"say": say, "next": "", "confidence": conf})
    return json.dumps({"say": "ask", "next": "", "confidence": "low"})


async def fake_async(prompt):
    return fake(prompt)


def test_is_question():
    assert copilot.is_question("What does it cost?")
    assert copilot.is_question("how long does the pilot take")
    assert not copilot.is_question("Thanks for joining.")
    assert not copilot.is_question("why?")   # too short to answer


def test_pending_question_waits_for_final_and_skips_answered():
    lines = [{"id": 1, "speaker": "THEM", "text": "What does it cost?", "final": False}]
    assert copilot.pending_question(lines, set()) is None
    lines[0]["final"] = True
    assert copilot.pending_question(lines, set())["id"] == 1
    assert copilot.pending_question(lines, {1}) is None
    lines.append({"id": 2, "speaker": "ME", "text": "It is four thousand a month, per seat, billed yearly.", "final": True})
    assert copilot.pending_question(lines, set()) is None   # we answered ourselves


def test_replay_answers_three_of_three_from_context():
    out = asyncio.run(copilot.replay(CALL, CONTEXT, "Acme intro", ask_fn=fake_async))
    assert [o["say"] for o in out] == ["It is $4,000 a month.", "The pilot starts 3 Feb.", "HubSpot and Salesforce."]


def test_prompt_carries_context_and_transcript():
    p = copilot.build_prompt({"id": 9, "text": "Who is the lead?"}, [{"id": 1, "speaker": "ME", "text": "hello there", "final": True}], "Acme", CONTEXT)
    assert "Dana" in p and "ME: hello there" in p and "QUESTION TO ANSWER: Who is the lead?" in p


def test_claude_command_refused(monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_COPILOT_CMD", "claude -p")
    with pytest.raises(copilot.CopilotUnavailable):
        asyncio.run(copilot.ask("hi"))


def test_cli_backend_reads_prompt_on_stdin(monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_COPILOT_CMD", "cat")
    assert asyncio.run(copilot.ask("hello kimi")) == "hello kimi"


def test_no_access_says_so(monkeypatch):
    for k in ("EAGLE_LIVE_COPILOT_CMD", "EAGLE_LIVE_COPILOT_KEY", "KIMI_API_KEY", "MOONSHOT_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert not copilot.configured()
    with pytest.raises(copilot.CopilotUnavailable):
        asyncio.run(copilot.ask("hi"))


def test_open_call_question_becomes_card(vz):
    v, _, mp = vz
    async def stub(*a, **k):
        return copilot.parse_reply(fake(a[0] if False else copilot.build_prompt(a[0], a[1], a[2], a[3])))
    mp.setattr(v.copilot, "answer", stub)
    async def f(c):
        assert (await c.post("/calls/copilot", headers=H, json={"context": CONTEXT})).status == 200
        await c.post("/calls/start", headers=H, json={"title": "Acme intro"})
        await c.post("/calls/transcript", headers=H, json={"speaker": "THEM", "text": "What does the pilot cost per month?", "final": True})
        for _ in range(50):
            st = await (await c.get("/calls/state")).json()
            if st["cards"]:
                break
            await asyncio.sleep(0.05)
        return st
    st = run(v, f)
    assert st["cards"][0]["say"] == "It is $4,000 a month."
    assert st["cards"][0]["source"] == "kimi" and st["cards"][0]["kind"] == "question"
    assert st["copilot"]["on"] and st["copilot"]["answers"] == 1


def test_stop_and_listen_mode_make_no_card(vz):
    v, _, mp = vz
    async def stub(*a, **k):
        return {"say": "x", "next": "", "confidence": "high"}
    mp.setattr(v.copilot, "answer", stub)
    async def f(c):
        await c.post("/calls/start", headers=H, json={"title": "t"})
        await c.post("/calls/copilot", headers=H, json={"enabled": False})
        await c.post("/calls/transcript", headers=H, json={"speaker": "THEM", "text": "What does it cost per month?", "final": True})
        await asyncio.sleep(0.3)
        return await (await c.get("/calls/state")).json()
    st = run(v, f)
    assert st["cards"] == [] and st["copilot"]["on"] is False


def test_copilot_write_needs_auth(vz):
    v, _, mp = vz
    mp.setattr(v, "TOKEN", "tok")
    async def f(c):
        return (await c.post("/calls/copilot", json={"enabled": False})).status
    assert run(v, f) in (401, 403)
