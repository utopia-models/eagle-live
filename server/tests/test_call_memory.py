"""Cross-call memory (UTO-18114, ask 10153): past calls' answers surface in the background of the open call."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_calls import H, run, vz  # noqa: F401

import callmemory


def test_pairs_of_question_then_my_lines():
    call = {"id": "r1", "title": "t", "lines": [
        {"speaker": "THEM", "text": "What does it cost?"}, {"speaker": "ME", "text": "Forty nine a month per seat."},
        {"speaker": "THEM", "text": "mm-hm"}, {"speaker": "ME", "text": "Cancel any time."},
        {"speaker": "THEM", "text": "Who else uses it?"}, {"speaker": "THEM", "text": "Anything else?"}]}
    p = callmemory.pairs_of(call)
    assert len(p) == 1 and p[0]["said"] == "Forty nine a month per seat. Cancel any time."   # unanswered questions make no pair


async def _say(c, rows):
    for sp, t in rows:
        await c.post("/calls/transcript", json={"speaker": sp, "text": t, "final": True}, headers=H)


def test_past_answer_shows_on_the_next_call(vz, monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_RECORD_CALLS", "1")
    v, *_ = vz

    async def f(c):
        await c.post("/calls/start", json={"title": "Acme intro"}, headers=H)
        await _say(c, [("THEM", "How do you handle pricing for a small agency?"),
                       ("ME", "Small agencies start on the 49 dollar seat plan, billed monthly."),
                       ("THEM", "What timezone are you in?"), ("ME", "Cairo, but I keep US hours.")])
        await c.post("/call/end", json={"summary": "intro"})
        await c.post("/calls/start", json={"title": "Beta follow-up"}, headers=H)
        await _say(c, [("THEM", "Remind me, what is the pricing for an agency like ours?")])
        st = await (await c.get("/calls/state")).json()
        q = await (await c.get("/calls/memory", params={"q": "which timezone do you work in"})).json()
        api = await (await c.get("/api/eagle-live/calls/memory")).json()
        await c.post("/calls/mode", json={"mode": "listen"}, headers=H)
        off = await (await c.get("/calls/state")).json()
        return st, q, api, off

    st, q, api, off = run(v, f)
    m = st["memory"]
    assert m["question"].startswith("Remind me") and m["calls"] >= 1
    assert m["hits"] and "49 dollar seat plan" in m["hits"][0]["said"] and m["hits"][0]["title"] == "Acme intro"
    assert all("Remind me" not in h["asked"] for h in m["hits"])      # the open call's own lines are never "memory"
    assert q["hits"][0]["said"].startswith("Cairo")
    assert api["hits"] and api["question"] == m["question"]
    assert off["memory"] == {"suppressed": True, "mode": "listen"}    # listen-only bans assistance


def test_same_event_ranks_first(tmp_path):
    for rid, eid, said in [("a", "ev-other", "Other client: ninety per hour."), ("b", "ev-yusuf", "For you: the retainer we agreed.")]:
        callmemory.callrec.append_line(tmp_path, rid, {"title": rid, "event_id": eid}, {"speaker": "THEM", "text": "What is your rate?", "final": True})
        callmemory.callrec.append_line(tmp_path, rid, {}, {"speaker": "ME", "text": said, "final": True})
    hits = callmemory.recall(tmp_path, "what's your rate?", k=2, event_id="ev-yusuf")
    assert hits[0]["said"].startswith("For you") and hits[0]["same_event"]
    assert len(hits) == 1   # the same question text is shown once, best answer only
    assert callmemory.recall(tmp_path, "") == [] and callmemory.recall(tmp_path / "none", "rate?") == []


def test_synonyms_find_the_same_topic(tmp_path):
    callmemory.callrec.append_line(tmp_path, "c", {"title": "c"}, {"speaker": "THEM", "text": "How much does it cost?", "final": True})
    callmemory.callrec.append_line(tmp_path, "c", {}, {"speaker": "ME", "text": "Forty nine dollars per user per month.", "final": True})
    hits = callmemory.recall(tmp_path, "What is the price per seat?")
    assert hits and hits[0]["said"].startswith("Forty nine")
