"""Spec 005 call speed: stamps at every hop, the app's draw ack, a streamed first bullet, /calls/metrics, the After-call numbers.
Prior art: LiveKit Agents metrics (transcription_delay, end_of_turn_delay, llm_ttft, e2e_latency)."""
import asyncio, importlib, json, os, sys, time
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import callstamps as cs  # noqa: E402
from test_calls import H, load, run  # noqa: E402,F401


@pytest.fixture
def vz(tmp_path, monkeypatch):
    return load(tmp_path, monkeypatch), tmp_path, monkeypatch


def test_hops_and_percentiles():
    st = {"speech_end": 100.0, "stt_final": 100.4, "copilot_request": 100.5, "prompt_sent": 100.6, "first_token": 101.1,
          "first_bullet_sent": 101.3, "card_posted": 101.35, "card_drawn": 101.5, "full_sent": 102.5, "full_drawn": 102.7}
    h = cs.hops(st)
    assert h["transcription_delay"] == 0.4 and h["end_of_turn_delay"] == 0.1 and h["llm_ttft"] == 0.5
    assert h["e2e_first"] == 1.5 and h["e2e_full"] == 2.7
    no_se = {k: v for k, v in st.items() if k != "speech_end"}
    assert "transcription_delay" not in cs.hops(no_se) and cs.hops(no_se)["e2e_first"] == 1.1   # falls back to stt_final
    assert cs.percentile([1, 2, 3, 4, 5], 50) == 3 and cs.percentile([1, 2, 3, 4, 5], 95) == 4.8 and cs.percentile([], 50) is None
    s = cs.summarize([{"id": i, "stamps": {"stt_final": 10, "card_drawn": 10 + i / 2}} for i in range(1, 5)])
    assert s["questions"] == 4 and s["hops"]["e2e_first"]["p50"] == 1.25 and s["target_met"] is True
    with pytest.raises(ValueError):
        cs.Stamps().mark("nope")
    m = cs.Stamps()
    t = m.mark("prompt_sent", 5.0)
    assert m.mark("prompt_sent", 9.0) == t == 5.0   # the first mark wins
    assert cs.clean({"first_token": 3, "x": 1, "prompt_sent": "a", "stt_final": True}) == {"first_token": 3.0}


def test_every_hop_stamped_and_metrics(vz):
    v, *_ = vz
    async def f(c):
        await c.post("/calls/start", json={"title": "speed"}, headers=H)
        t0 = time.time()
        r = await c.post("/calls/transcript", json={"speaker": "THEM", "text": "Tell me about yourself?", "final": True, "speech_end": t0 - 0.3}, headers=H)
        line = await r.json()
        assert line["final_t"] >= line["t"] and abs(line["speech_end"] - (t0 - 0.3)) < 1e-6
        s = cs.Stamps(copilot_request=time.time())
        s.mark("prompt_sent"); s.mark("first_token"); s.mark("first_bullet_sent")
        r = await c.post("/calls/card", json={"asked": "intro", "say": "I build agents.", "next": "", "partial": True, "line_id": line["id"],
                                              "stamps": s.data}, headers=H)
        card = await r.json()
        assert card["partial"] is True and {"speech_end", "stt_final", "card_posted", "first_token"} <= set(card["stamps"])
        r = await c.post("/calls/drawn", json={"id": card["id"], "rev": "p"}, headers=H)
        j = await r.json()
        assert j["ok"] and "draw_delay" in j["hops"] and "full_drawn" not in (await (await c.get("/calls/state")).json())["cards"][0]["stamps"]
        # the full card replaces the streamed one in place
        r = await c.post("/calls/card", json={"asked": "intro", "say": "I build agents. Eagle Live is mine.", "next": "ready", "update": card["id"],
                                              "stamps": {"full_sent": time.time()}}, headers=H)
        full = await r.json()
        assert full["id"] == card["id"] and full["partial"] is False and "Eagle Live" in full["say"]
        assert len((await (await c.get("/calls/state")).json())["cards"]) == 1
        await c.post("/calls/drawn", json={"id": card["id"], "rev": "f"}, headers=H)
        m = await (await c.get("/calls/metrics?rows=1")).json()
        assert m["questions"] == 1 and m["hops"]["e2e_first"]["n"] == 1 and m["hops"]["e2e_full"]["n"] == 1
        assert m["hops"]["transcription_delay"]["p50"] >= 0.3 and m["rows"][0]["basis"] == "speech_end"
        assert (await c.post("/calls/drawn", json={"id": 999}, headers=H)).status == 404
        a = await (await c.get("/calls/metrics?scope=all")).json()
        assert a["scope"] == "all" and a["questions"] == 1
        # After-call numbers
        e = await (await c.post("/call/end", json={"summary": "ok"}, headers=H)).json()
        assert "First words on screen" in e["postcall"]["speed"]["text"]
    run(v, f)


def test_card_without_stamps_or_line_still_works(vz):
    v, *_ = vz
    async def f(c):
        await c.post("/calls/start", json={"title": "plain"}, headers=H)
        card = await (await c.post("/calls/card", json={"asked": "a", "say": "s", "next": "n"}, headers=H)).json()
        assert "card_posted" in card["stamps"] and "partial" not in card
        await c.post("/calls/drawn", json={"id": card["id"]}, headers=H)
        st = (await (await c.get("/calls/state")).json())["cards"][0]["stamps"]
        assert "card_drawn" in st and "full_drawn" in st   # a card that was never streamed is both at once
    run(v, f)


def test_first_bullet_streams_before_the_card_is_whole():
    assert cs.first_bullet('{"asked":"Tell me about yourself","say":"I build') is None
    assert cs.first_bullet('{"asked":"Tell me","say":"I build agents for Utopia') is None
    assert cs.first_bullet('{"asked":"Tell me","say":"I build agents. At Utopia') == ("Tell me", "I build agents.")
    assert cs.first_bullet('{"say":"Yes. I run it daily.') is None   # under 3 words is not a bullet yet
    assert cs.first_bullet('{"asked":"q","say":"I shipped \\"Eagle\\" last week. Then') == ("q", 'I shipped "Eagle" last week.')
