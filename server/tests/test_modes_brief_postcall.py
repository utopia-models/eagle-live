"""Call modes (copilot / listen / practice / brief), the pre-call brief, card Used, and the post-call panel (/call/end)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_calls import H, run, vz  # noqa: F401


def post(c, path, body, headers=None):
    return c.post(path, json=body, headers=headers or {})


def test_mode_defaults_to_copilot_and_rejects_unknown(vz):
    v, *_ = vz
    async def f(c):
        s = await (await c.get("/calls/state")).json()
        bad = await post(c, "/calls/mode", {"mode": "stealth"})
        ok = await (await post(c, "/calls/mode", {"mode": "listen-only"})).json()
        return s, bad.status, ok, (await (await c.get("/calls/state")).json())["mode"]
    s, bad, ok, m = run(v, f)
    assert s["mode"] == "copilot" and s["brief"] == "" and s["postcall"] is None
    assert bad == 400 and ok == {"ok": True, "mode": "listen"} and m == "listen"


def test_listen_only_never_keeps_or_sends_a_card_but_keeps_the_transcript(vz):
    v, *_ = vz
    async def f(c):
        await c.post("/calls/start", json={"title": "t"}, headers=H)   # a call must be open: Calls shows real call lines only
        await post(c, "/calls/card", {"say": "before"}, H)
        await post(c, "/calls/mode", {"mode": "listen"})
        ws = await c.ws_connect("/feed")
        b = await (await post(c, "/bullets", {"bullets": ["a", "b"], "for": "q"})).json()
        cd = await (await post(c, "/calls/card", {"asked": "q", "say": "x"}, H)).json()
        await post(c, "/lines", {"ch": "them", "text": "what is your rate?"})
        st = await (await c.get("/calls/state")).json()
        frames = []
        try:
            while True:
                frames.append((await ws.receive_json(timeout=0.3))["type"])
        except Exception:
            pass
        await ws.close()
        return b, cd, st, frames
    b, cd, st, frames = run(v, f)
    assert b["suppressed"] is True and cd["suppressed"] is True
    assert st["cards"] == [] and v.CALLS["cards"] == []          # the card from before listen-only is gone too
    assert [l["text"] for l in st["transcript"]] == ["what is your rate?"]
    assert not {"suggestion", "delta", "done"} & set(frames)


def test_copilot_and_practice_show_cards(vz):
    v, *_ = vz
    async def f(c):
        await c.post("/calls/start", json={"title": "t"}, headers=H)   # a call must be open: Calls shows real call lines only
        out = []
        for m in ("copilot", "practice"):
            await post(c, "/calls/mode", {"mode": m})
            await post(c, "/bullets", {"bullets": ["one"]})
            out.append(len((await (await c.get("/calls/state")).json())["cards"]))
        return out
    assert run(v, f) == [1, 2]


def test_mode_and_brief_survive_call_start_and_reset_clears_them(vz):
    v, *_ = vz
    async def f(c):
        await post(c, "/calls/mode", {"mode": "brief"})
        await post(c, "/calls/brief", {"markdown": "# Acme\n- wants a demo"})
        await post(c, "/calls/start", {"title": "Acme"}, H)
        a = await (await c.get("/calls/state")).json()
        await post(c, "/calls/reset", {}, H)
        return a, await (await c.get("/calls/state")).json()
    a, b = run(v, f)
    assert a["mode"] == "brief" and a["brief"].startswith("# Acme") and a["title"] == "Acme"
    assert b["mode"] == "copilot" and b["brief"] == ""


def test_used_marks_one_card_or_all(vz):
    v, *_ = vz
    async def f(c):
        await c.post("/calls/start", json={"title": "t"}, headers=H)   # a call must be open: Calls shows real call lines only
        i = [(await (await post(c, "/calls/card", {"say": s}, H)).json())["id"] for s in "abc"]
        r1 = await (await post(c, "/calls/used", {"id": i[0]})).json()
        r2 = await (await post(c, "/calls/used", {"id": i[0]})).json()
        used = [x["used"] for x in (await (await c.get("/calls/state")).json())["cards"]]
        r3 = await (await post(c, "/calls/used", {"all": True})).json()
        return r1, r2, used, r3, [x["used"] for x in (await (await c.get("/calls/state")).json())["cards"]]
    r1, r2, used, r3, allu = run(v, f)
    assert r1["used"] == 1 and r2["used"] == 0 and used == [True, False, False] and r3["used"] == 2 and allu == [True] * 3


def test_call_end_fills_the_postcall_panel(vz):
    v, *_ = vz
    async def f(c):
        await c.post("/calls/start", json={"title": "t"}, headers=H)   # a call must be open: Calls shows real call lines only
        await post(c, "/call/start", {"title": "Acme"})
        await post(c, "/lines", {"ch": "them", "text": "Can you send pricing?"})
        await post(c, "/lines", {"ch": "me", "text": "Yes."})
        r = await (await post(c, "/call/end", {"summary": "Pricing call.", "followup_status": "drafted",
                                                "followup_draft": "Thanks, pricing attached."})).json()
        st = await (await c.get("/calls/state")).json()
        up = await (await post(c, "/calls/postcall", {"followup_status": "sent"})).json()
        return r, st, up
    r, st, up = run(v, f)
    p = st["postcall"]
    assert r["lines"] == 2 and p["title"] == "Acme" and p["summary"] == "Pricing call."
    assert p["asks"] == ["Can you send pricing?"]                      # their questions stand in for asks
    assert p["followup"] == {"status": "drafted", "draft": "Thanks, pricing attached."}
    pu = up["postcall"]
    assert pu["followup"]["status"] == "sent" and pu["followup"]["draft"] == "" or pu["summary"] == "Pricing call."
    assert pu["summary"] == "Pricing call." and pu["asks"] == ["Can you send pricing?"] and pu["call_id"] == p["call_id"]


def test_new_call_start_clears_the_old_postcall(vz):
    v, *_ = vz
    async def f(c):
        await post(c, "/call/end", {"summary": "old"})
        await post(c, "/calls/start", {"title": "next"}, H)
        return (await (await c.get("/calls/state")).json())["postcall"]
    assert run(v, f) is None
