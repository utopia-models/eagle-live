"""Tyler 12-11 (ask 9490): "TERAC workplace technology adoption 155 voice interview it's saying done, but it's obviously not done."
The After-call panel says "done" only for a call that really happened (both sides spoke, or the agent says completed=true)."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_calls import H, run, vz  # noqa: F401

UI = Path(__file__).resolve().parents[2] / "app" / "ui"
TITLE = "Terac Workplace Technology Adoption $155 voice interview"


def post(c, path, body, headers=None):
    return c.post(path, json=body, headers=headers or {})


def test_a_call_ended_with_no_conversation_is_not_done(vz):
    v, *_ = vz
    async def f(c):
        await post(c, "/calls/start", {"title": TITLE}, H)
        await post(c, "/call/end", {"summary": "Opened, never taken."})
        return (await (await c.get("/calls/state")).json())["postcall"]
    p = run(v, f)
    assert p["title"] == TITLE and p["completed"] is False and p["lines"] == 0


def test_one_side_only_is_not_done_both_sides_is_done(vz):
    v, *_ = vz
    async def f(c):
        await post(c, "/calls/start", {"title": TITLE}, H)
        await post(c, "/lines", {"ch": "them", "text": "Welcome, let's begin. Ready?"})
        one = (await (await post(c, "/call/end", {})).json())["postcall"]
        await post(c, "/calls/start", {"title": TITLE}, H)
        await post(c, "/lines", {"ch": "them", "text": "How do you use AI tools at work?"})
        await post(c, "/lines", {"ch": "me", "text": "Daily, for code review."})
        both = (await (await post(c, "/call/end", {})).json())["postcall"]
        return one, both
    one, both = run(v, f)
    assert one["completed"] is False and both["completed"] is True and both["lines"] == 2


def test_the_agent_can_say_completed_and_set_postcall_keeps_it(vz):
    v, *_ = vz
    async def f(c):
        await post(c, "/calls/start", {"title": TITLE}, H)
        await post(c, "/lines", {"ch": "them", "text": "Hi?"})
        await post(c, "/lines", {"ch": "me", "text": "Hi."})
        a = (await (await post(c, "/call/end", {"completed": False})).json())["postcall"]
        b = (await (await post(c, "/calls/postcall", {"followup_status": "sent"})).json())["postcall"]
        d = (await (await post(c, "/calls/postcall", {"completed": True})).json())["postcall"]
        return a, b, d
    a, b, d = run(v, f)
    assert a["completed"] is False and b["completed"] is False and d["completed"] is True


def test_the_panel_reads_done_only_when_completed():
    for f in ("app.html", "app2core.js"):
        s = (UI / f).read_text()
        assert "· done</h1>" not in s, f + ": the After-call title must not hard-code done"
        assert re.search(r'fin \? "done" : "not done"', s), f
    tsx = (UI.parents[1] / "mobile" / "src" / "screens" / "Calls.tsx").read_text()
    assert '" · done"}' not in tsx and "postDone(v.post)" in tsx
