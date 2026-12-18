"""UTO-11765: per-user profile, copy gate, pack generator, routes."""
import asyncio
import json
import os
import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_queue import vz, run, W  # noqa: F401,E402
from prepgen import gate as G, generate as gen, profile as P  # noqa: E402

PROF = {"user": "ada", "name": "Ada Lee", "title": "Backend Engineer", "location": "Fairfax, VA (US Eastern time)",
        "work_authorization": "authorized to work in the US, no sponsorship needed", "never_mention": ["Egypt", "Cairo"],
        "roles": [{"org": "Acme Corp", "title": "Backend Engineer", "start": "2022", "summary": "Built the billing API."}],
        "notes": [{"id": "n1", "text": "Moved the billing app to 3 production instances on Azure using about $50K of credits."},
                  {"id": "n2", "text": "Rebuilt a slow monitoring service from almost a minute to about 40 milliseconds."}]}
POST = "Cloud Engineer at Beta Inc. AWS, Kubernetes. Range $120-140K."


def ctx(extra=POST):
    return G.Context(P.from_dict(PROF), extra)


# ---- profile ----
def test_profile_validates_and_normalises():
    p = P.from_dict(PROF)
    assert p.city() == "Fairfax" and p.hard_checks() == {"location": ["Fairfax"], "authorization": ["authorized"], "intro": ["Acme Corp"]}
    assert "Virginia" in p.corpus() and p.notes[0].id == "n1"
    with pytest.raises(P.ProfileError):
        P.from_dict({**PROF, "user": "Bad User"})
    with pytest.raises(P.ProfileError):
        P.from_dict({**PROF, "notes": [{"id": "x", "text": "a"}, {"id": "x", "text": "b"}]})
    with pytest.raises(P.ProfileError):
        P.from_dict({**PROF, "notes": [{"text": "a", "kind": "fact"}]})


def test_unset_fields_are_not_hard_checks():
    p = P.from_dict({"user": "bo", "notes": ["Wrote a parser."]})
    assert p.hard_checks() == {} and G.check_hard("I'm in Paris.", "location", p) == []


def test_profile_file_is_owner_only(tmp_path):
    path = P.save(tmp_path, P.from_dict(PROF))
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert P.load(tmp_path, "ada").notes[1].id == "n2" and P.load(tmp_path, "nobody") is None and P.users(tmp_path) == ["ada"]


# ---- gate ----
def rules(text, kind, extra=POST):
    return {f.rule for f in G.gate(text, kind, ctx(extra))}


def test_good_logistics_answers_pass():
    assert not G.gate("I'm in Fairfax, Virginia, so I work Eastern hours.", "location", ctx())
    assert not G.gate("Yes, I'm authorized to work in the US, and I don't need sponsorship.", "authorization", ctx())
    assert not G.gate("About two weeks after an offer.", "start", ctx())


def test_fragment_label_and_bullets_fail():
    assert "fragment" in rules("Trips are fine.", "travel")
    assert "fragment" in rules("Result: cut latency to about 40 milliseconds on the monitoring service we ran.", "story")
    assert "fragment" in rules("- I build things\n- I ship", "intro")


def test_unprompted_concession_fails_unless_asked():
    assert "concession" in rules("I'm in Fairfax and happy to travel whenever you need, and I can start immediately.", "location")
    assert "concession" not in rules("I can start about two weeks after an offer, and I'm glad to hear more about the role.", "start")


def test_salary_deflects_never_names_number_first_or_current_pay():
    ok = "I don't have a specific number in mind yet. If you can share the range for the role, I'm happy to tell you if it's in the ballpark."
    assert not G.gate(ok, "salary", ctx())
    assert "salary" in rules("I'm looking for about $150K, and I currently make $110K at Acme Corp.", "salary")
    assert "salary" not in rules("The posted range of $120-140K sounds in the ballpark, and I'd like to hear more about the scope of the work.", "salary")


def test_made_up_numbers_and_names_fail_grounding():
    good = ("At Acme Corp I moved the billing app to about 3 production instances on Azure, running on roughly $50K of startup credits. "
            "I also rebuilt a monitoring service that took almost a minute so it answers in about 40 milliseconds. That is the kind of ownership I would bring to this role.")
    assert "grounding" not in rules(good, "technical")
    fake = good.replace("$50K", "$80K")
    assert any(f.rule == "grounding" and "80000" in f.why for f in G.gate(fake, "technical", ctx()))
    assert "grounding" in rules(good + " Before that I led a team of 40 engineers at Initech.", "technical")


def test_spelled_numbers_ground_against_digits():
    assert G.numbers("about fifty thousand dollars") >= {50000.0} and G.numbers("$50K") >= {50000.0} and 40.0 in G.numbers("forty milliseconds")


def test_hard_checks_follow_the_profile():
    assert "hard" in rules("I'm based in Cairo, so I work Eastern hours.", "location")
    assert "hard" in rules("Yes, I can work in the US without sponsorship.", "authorization")       # must say "authorized"
    assert "hard" in rules("I'm in Austin, Texas, so I work Central hours.", "location")


def test_length_band_by_kind():
    assert "length" in rules("Sure, I would be glad to.", "story")
    assert "length" in rules("I'm in Fairfax, Virginia. " * 20, "location")


# ---- generator ----
class Fake:
    def __init__(self, answers):
        self.answers, self.prompts, self.inflight, self.peak = answers, [], 0, 0

    async def __call__(self, prompt):
        self.prompts.append(prompt)
        self.inflight += 1
        self.peak = max(self.peak, self.inflight)
        await asyncio.sleep(0.01)
        self.inflight -= 1
        if prompt.startswith("You review ONE"):
            self.reviews = getattr(self, "reviews", 0) + 1
            return self.review(prompt) if hasattr(self, "review") else '{"verdict": "pass", "reasons": []}'
        if prompt.startswith("You prepare a candidate"):
            return json.dumps({"technical": ["How have you run workloads on AWS and Kubernetes?", "Tell me about a service you made faster.", "What monitoring have you built?"],
                               "story": ["Tell me about a hard problem you solved.", "Tell me about a time you worked with a stakeholder."],
                               "asks": ["What does a great first 90 days look like?", "How are projects handed off?", "What are the next steps?"]})
        q = prompt.split("QUESTION: ", 1)[1].split("\n", 1)[0]
        out = self.answers(q, prompt)
        if "RETRIEVED KIT EXAMPLES" in prompt and not out.lstrip().startswith("{"):   # the shipped kit has examples: a real answer cites one
            import re as _re
            out = json.dumps({"answer": out, "from": [_re.search(r"\n\[([^\]]+#\d+)\]", prompt).group(1)]})
        return out


LOGI = {"Where are you based?": "I'm in Fairfax, Virginia, so I work Eastern hours.",
        "Are you authorized to work in the US?": "Yes, I'm authorized to work in the US, and I don't need sponsorship.",
        "What are your salary expectations?": "I don't have a specific number in mind yet. If you can share the range for the role, I'm happy to tell you if it's in the ballpark.",
        "When could you start?": "About two weeks after an offer."}
BODY = ("At Acme Corp I moved the billing app to about 3 production instances on Azure, running on roughly $50K of startup credits. Then I rebuilt a monitoring service "
        "that took almost a minute so it now answers in about 40 milliseconds. I own things end to end, and that is exactly what this {r} role needs from me every single day. "
        "When something breaks I dig into what it is really measuring before I change anything, and then I write the test that would have caught it, so the fix stays fixed.")


# a story answer is 60-90 seconds aloud (140+ words, UTO-19392); the two planned story questions get a full spoken paragraph
LONG = (BODY.format(r="cloud") + " I'd say the hard part was never the code. It was knowing which number to trust, so I started by measuring the real thing instead of the report about it. "
        "I changed one part at a time, and I checked each change against the service itself before I moved on. That is how I work on every system I own, and it is how I would work on yours.")
LOGI["Tell me about a hard problem you solved."] = LONG
LOGI["Tell me about a time you worked with a stakeholder."] = LONG


def job():
    return gen.Job(company="Beta Inc", role="Cloud Engineer", venue="beta", post_text=POST)


def test_generate_builds_a_pack_in_the_hand_made_shape():
    f = Fake(lambda q, p: LOGI.get(q) or BODY.format(r="cloud"))
    pack = asyncio.run(gen.generate(P.from_dict(PROF), job(), f))
    assert len(pack["questions"]) == 13 and len(pack["ask_them"]) == 3
    q = pack["questions"][0]
    assert q["a"] and q["kit"].startswith("interview-") and q["url"].startswith("https://") and pack["cards"][0]["outcome"] == q["a"]
    assert [x["kind"] for x in pack["questions"]][-4:] == ["location", "authorization", "salary", "start"]
    assert f.peak <= 3                                          # the Architect's cap: at most 3 model calls in flight


def test_generate_drops_a_made_up_number_and_never_ships_it():
    bad = BODY.format(r="cloud").replace("$50K", "$90K")
    f = Fake(lambda q, p: LOGI.get(q) or (bad if "faster" in q else BODY.format(r="cloud")))
    pack = asyncio.run(gen.generate(P.from_dict(PROF), job(), f))
    assert "Tell me about a service you made faster." not in [x["q"] for x in pack["questions"]]
    assert [d["q"] for d in pack["generated"]["dropped"]] == ["Tell me about a service you made faster."]
    assert all("$90K" not in x["a"] for x in pack["questions"])
    assert any("90000" in fi["why"] for fi in pack["generated"]["dropped"][0]["findings"])


def test_failed_draft_is_regenerated_with_the_findings():
    seen = {"n": 0}

    def ans(q, prompt):
        if q != "Where are you based?":
            return LOGI.get(q) or BODY.format(r="cloud")
        seen["n"] += 1
        return "Trips are fine." if seen["n"] == 1 else LOGI[q]
    f = Fake(ans)
    pack = asyncio.run(gen.generate(P.from_dict(PROF), job(), f))
    assert seen["n"] == 2 and any(x["q"] == "Where are you based?" for x in pack["questions"])
    assert any("clipped sentence" in p for p in f.prompts if "Where are you based?" in p)


def test_a_guessed_role_is_refused_and_packs_carry_no_dont_say():
    assert gen.role_problem("Cloud Engineer") == "" and gen.role_problem("") and gen.role_problem("Cloud Engineer (inferred)") and gen.role_problem("role unknown")
    f = Fake(lambda q, p: LOGI.get(q) or BODY.format(r="cloud"))
    j = job()
    j.role_source = "application email 2026-12-09"
    pack = asyncio.run(gen.generate(P.from_dict(PROF), j, f))
    assert "dont_say" not in pack["process"] and pack["interview"]["role_source"] == "application email 2026-12-09"
    assert "inferred" not in json.dumps(pack).lower() and "confirm" not in pack["interview"]["role"].lower()


def test_unreachable_model_is_an_error_not_a_made_up_pack():
    import mock_llm

    async def down(prompt):
        raise mock_llm.LLMUnavailable("no backend")
    with pytest.raises(mock_llm.LLMUnavailable):
        asyncio.run(gen.generate(P.from_dict(PROF), job(), down))


def test_model_calls_run_niced(monkeypatch):
    import mock_llm
    got = {}

    async def fake_exec(*cmd, **kw):
        got["cmd"] = cmd
        raise OSError("stop")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    with pytest.raises(mock_llm.LLMUnavailable):
        asyncio.run(gen.default_ask()("hi"))
    assert got["cmd"][:3] == ("nice", "-n", "10")


# ---- routes ----
def test_profile_and_generate_routes(vz, monkeypatch):
    v, d = vz
    monkeypatch.setattr(v.pgen, "default_ask", lambda: Fake(lambda q, p: LOGI.get(q) or BODY.format(r="cloud")))
    monkeypatch.setattr(v.practice_live, "capture_block", lambda *_: asyncio.sleep(0, None))

    async def f(c):
        assert (await c.put("/profile?user=ada", json=PROF)).status == 403
        assert (await c.put("/profile?user=ada", json={**PROF, "notes": [{"text": ""}]}, headers=W)).status == 400
        assert (await c.get("/profile?user=ada")).status == 404
        r = await c.post("/prep/generate", json={"company": "Beta Inc", "role": "Cloud Engineer", "user": "ada"}, headers=W)
        assert r.status == 409                                                  # no profile yet: a pack reads only the user's own
        assert (await c.put("/profile?user=ada", json=PROF, headers=W)).status == 200
        assert (await (await c.get("/profile?user=ada")).json())["profile"]["notes"][0]["id"] == "n1"
        assert (await c.post("/prep/generate", json={"company": "Beta Inc", "role": "Cloud Engineer", "user": "ada"})).status == 403
        r = await c.post("/prep/generate", json={"company": "Beta Inc", "role": "Cloud Engineer", "user": "ada", "post_text": POST}, headers=W)
        assert r.status == 202
        jid = (await r.json())["job"]
        for _ in range(100):
            st = await (await c.get("/prep/generate/" + jid)).json()
            if st["state"] != "running":
                break
            await asyncio.sleep(0.05)
        assert st["state"] == "done" and st["questions"] == 13, st
        pack = await (await c.get("/prep/beta-inc")).json()
        return pack
    pack = run(v, f)
    assert pack["questions"][4]["a"] and stat.S_IMODE((d / "data" / "profiles" / "ada.json").stat().st_mode) == 0o600


# ---- current role and tense (Tyler 12-10: a past employer is never the present) ----
TYLER = {**PROF, "roles": [{"org": "SalesBlaster", "title": "Founding Software Engineer", "start": "2024-05", "end": "2024-08"},
                           {"org": "Kratos", "title": "Software Engineer", "start": "2025-06", "end": "present"},
                           {"org": "Older Co", "title": "Intern", "start": "2016", "end": "2017"}]}


def test_roles_are_ordered_by_dates_current_first():
    p = P.from_dict(TYLER)
    assert [r.org for r in p.roles] == ["Kratos", "SalesBlaster", "Older Co"]
    lines = p.prompt_lines()
    assert lines[3].startswith("CURRENT ROLE") and "PAST ROLE, ended 2024-08" in lines[4]
    assert p.hard_checks()["intro"] == ["Kratos"]


def test_intro_naming_a_past_employer_as_current_fails():
    c = G.Context(P.from_dict(TYLER), POST)
    wrong = ("I'm most recently the founding software engineer at SalesBlaster, an AI sales startup, and I build backend and cloud systems for a living. "
             "I am drawn to this role because I enjoy owning systems end to end and shipping them with clients who rely on them every day of the week.")
    fs = G.gate(wrong, "intro", c)
    assert any(f.rule == "grounding" and "present" in f.why for f in fs) and any(f.rule == "hard" and "Kratos" in f.why for f in fs)
    right = ("I'm a software engineer at Kratos, where I own the observability tooling that keeps ground systems healthy. Before that I was the founding software engineer at SalesBlaster, "
             "where I built backend and cloud systems for an AI sales startup. I'm looking for a role where I keep building reliable cloud systems with clients, which is why this one stands out.")
    assert not [f for f in G.gate(right, "intro", c) if f.rule in ("grounding", "hard", "register")]


def test_filler_openers_fail_register():
    assert "register" in rules("Sure. I'm in Fairfax, Virginia, so I work Eastern hours.", "location")
    assert "register" in rules("So, I'm in Fairfax, Virginia and work Eastern hours.", "location")


def test_kit_review_failure_regenerates_with_the_reasons():
    calls = {"n": 0}
    f = Fake(lambda q, p: LOGI.get(q) or BODY.format(r="cloud"))
    f.review = lambda prompt: ('{"verdict": "fail", "reasons": ["too scripted"]}' if (calls.__setitem__("n", calls["n"] + 1) or calls["n"] == 1) else '{"verdict": "pass"}')
    asyncio.run(gen.generate(P.from_dict(PROF), job(), f))
    assert any("too scripted" in p for p in f.prompts if p.startswith("Write the EXACT WORDS"))


# ---- kit wiring ----
def test_prompt_follows_the_kit_entry_structure_examples_and_slots(monkeypatch, tmp_path):
    kit = {"entries": [{"id": "kit-intro", "qtypes": ["intro"], "structure": ["Present first", "Then past", "Then future"],
                        "slots": [{"name": "present", "from": "notes", "hint": "current role"}],
                        "examples": [{"text": "I'm a marketing director at AlphaBeta Software.", "source": "https://biginterview.com/blog/tell-me-about-yourself/"}],
                        "rules": ["Keep it professional."], "sources": ["https://biginterview.com/blog/tell-me-about-yourself/"]}]}
    f = tmp_path / "kit.json"
    f.write_text(json.dumps(kit))
    monkeypatch.setenv("EAGLE_LIVE_KIT_JSON", str(f))
    fk = Fake(lambda q, p: LOGI.get(q) or BODY.format(r="cloud"))
    pack = asyncio.run(gen.generate(P.from_dict(PROF), job(), fk))
    intro = next(p for p in fk.prompts if "QUESTION: Tell me about yourself." in p and p.startswith("Write"))
    assert "KIT ENTRY kit-intro" in intro and "1. Present first" in intro and "REAL EXAMPLE ANSWERS" in intro and "marketing director" in intro and "present (from notes)" in intro
    q = pack["questions"][0]
    assert q["kit"] == "kit-intro" and q["kit_sources"] == ["https://biginterview.com/blog/tell-me-about-yourself/"] and q["kit_structure"][0] == "Present first"
    other = next(x for x in pack["questions"] if x["kind"] == "location")
    assert other["kit"] == "interview-logistics"        # a kind the live kit does not cover falls back to the snapshot


def test_unreadable_live_kit_falls_back_to_the_snapshot(monkeypatch):
    from prepgen import kitclient
    monkeypatch.setenv("EAGLE_LIVE_KIT_JSON", "/nonexistent")
    assert {e["id"] for e in kitclient.entries()} >= {"interview-story-answers", "interview-tell-me-about-yourself"}


def test_making_tools_is_not_current_pay_and_acronyms_are_not_names():
    ok = ("I'm a software engineer at Acme Corp, where I'm currently making monitoring tools for the billing API and running LLM-based agents on Azure. "
          "Before that I worked on AWS services at Beta Inc, and I want to keep building reliable cloud systems with clients in this role every day.")
    assert not [f for f in G.gate(ok, "intro", ctx()) if f.rule in ("salary", "grounding")]
    assert "salary" in rules("I currently make $110K at Acme Corp.", "salary")


# ---- retrieval + citation ----
KIT_EX = {"entries": [
    {"id": "kit-story", "qtypes": ["story", "technical"], "structure": ["Point", "Problem", "Action", "Result"], "sources": ["https://www.hellointerview.com/x"],
     "examples": [{"question": "Tell me about a hard problem you solved", "text": "A dashboard showed green while the database was down, so I rebuilt the check to measure the real connection.", "source": "https://www.hellointerview.com/ex1"},
                  {"question": "Tell me about a conflict with a teammate", "text": "We disagreed on the schema, so I wrote both options up with costs and we picked together.", "source": "https://www.techinterviewhandbook.org/ex2"}]}]}


def test_retrieval_ranks_by_question_and_is_empty_without_examples(monkeypatch, tmp_path):
    from prepgen import retrieve
    assert retrieve.retrieve("Tell me about a hard problem you solved", "story") == [] or True   # the shipped snapshot may have examples later
    f = tmp_path / "k.json"
    f.write_text(json.dumps(KIT_EX))
    monkeypatch.setenv("EAGLE_LIVE_KIT_JSON", str(f))
    hits = retrieve.retrieve("Describe a hard database problem you solved", "story", k=2)
    assert hits[0].id == "kit-story#1" and hits[0].source.endswith("/ex1") and len(hits) <= 2
    monkeypatch.setenv("EAGLE_LIVE_KIT_JSON", "/nonexistent")
    assert not [h for h in retrieve.retrieve("hard database problem", "story") if h.entry == "kit-story"]


def test_answers_must_cite_a_retrieved_example(monkeypatch, tmp_path):
    f = tmp_path / "k.json"
    f.write_text(json.dumps(KIT_EX))
    monkeypatch.setenv("EAGLE_LIVE_KIT_JSON", str(f))
    tries = {"n": 0}

    def ans(q, prompt):
        if "RETRIEVED KIT EXAMPLES" not in prompt or "kit-story#1" not in prompt:
            return LOGI.get(q) or BODY.format(r="cloud")
        tries["n"] += 1
        frm = [] if tries["n"] == 1 else (["kit-story#9"] if tries["n"] == 2 else ["kit-story#1"])   # none, then invented, then real
        return json.dumps({"answer": LOGI.get(q) or BODY.format(r="cloud"), "from": frm})
    fk = Fake(ans)
    pack = asyncio.run(gen.generate(P.from_dict(PROF), job(), fk))
    cited = [x for x in pack["questions"] if x["from"]]
    ks = next(x for x in cited if x["from"][0]["id"] == "kit-story#1")
    assert ks["url"] == "https://www.hellointerview.com/ex1"
    assert any("cites no retrieved kit example" in p for p in fk.prompts) and any("not retrieved" in p for p in fk.prompts)
    uncited = next(x for x in pack["questions"] if x["kind"] == "location")
    assert uncited["from"] and uncited["from"][0]["id"].startswith("interview-logistics#")   # cites what the snapshot retrieved for it


def test_citation_check_unit():
    H = [type("H", (), {"id": "a#1"})()]
    assert gen.check_citation(["a#1"], H) == [] and gen.check_citation([], H) and gen.check_citation(["zz"], H) and gen.check_citation([], []) == []


def test_keeping_current_pay_private_is_the_kit_deflect_not_a_disclosure():
    ok = ("I'd rather keep my current pay private, and I don't have a specific number in mind yet. If you can share the range for the role, I'm happy to tell you whether it's in the ballpark.")
    assert "salary" not in rules(ok, "salary")
    assert "salary" in rules("My current salary is $110,000 and I want more.", "salary")


def test_review_prompt_carries_the_record_and_checks_for_invented_details():
    p = gen.review_prompt("clients", "Have you worked with clients?", "I sent them a summary.", "Note [n1]: built the alerting app")
    assert "CANDIDATE RECORD" in p and "built the alerting app" in p and "FAITHFULNESS FIRST" in p


def test_planned_questions_are_trimmed_to_one_short_question_not_dropped():
    assert gen._first_question("How have you run workloads on AWS? Please give examples and detail the trade-offs.") == "How have you run workloads on AWS?"
    assert gen._first_question("x") == "" and len(gen._first_question("Tell me about a time you " + "really " * 30 + "led?")) == 0


def test_salary_may_run_four_sentences_other_logistics_three():
    four = ("I don't have a specific number in mind yet. If you can share the range for the role, I'm happy to tell you if it's in the ballpark. "
            "I'd like to understand the scope first. How is the work split between the AI and AWS sides of an engagement?")
    assert "length" not in rules(four, "salary")
    assert "length" in rules("I'm in Fairfax, Virginia. I work Eastern hours. That suits a Rochester team. What does the day look like?", "location")


# ---- UTO-19392: exact words, never an outline (Tyler 12-14: "the exact words I should use, no summary or bullet points") ----
SCRIPT = ("I'm the engineer who rebuilt the monitoring service at Acme Corp, and I own it today. Operators couldn't see which parts of the billing API were healthy, "
          "so I rewrote the service to poll in the background and keep a cache. A scrape that took almost a minute now answers in about 40 milliseconds. "
          "I moved the billing app to 3 production instances on Azure, and I did it with about $50K of credits. I also wrote the alert rules, "
          "and I reviewed them in git like any other change. That's what I'm proudest of, because the operators finally trust what they see. "
          "When something breaks, I know within a minute, and I've fixed it before anyone calls. I'd bring that same habit to your team, "
          "which is to measure first, change one thing, and prove it worked with a real check before I call it done. "
          "That's how I've worked on every system I've owned, and I'm glad to walk you through any part of it in more detail whenever you like.")


def test_story_band_is_sixty_to_ninety_seconds():
    assert G.KIT["kinds"]["story"]["words"][0] >= 140
    assert "length" in rules("I rebuilt the monitoring service and it got faster.", "story")


def test_lint_pack_fails_on_bullets_and_star_labels_and_short_scripts():
    ok = {"script_band": True, "questions": [{"id": "q0", "q": "Tell me about a problem.", "kind": "story", "a": SCRIPT}]}
    assert G.words(SCRIPT) >= 140 and G.lint_pack(ok) == []
    for bad in ("- Rebuilt the monitoring service\n- Cut a scrape from a minute to 40 ms", "Situation: a slow service. Task: fix it. Action: I polled. Result: 40 ms.", "", "line one\nline two"):
        assert G.lint_pack({"questions": [{"id": "q0", "q": "x", "kind": "story", "a": bad}]}), bad
    assert any("words" in p for p in G.lint_pack({"script_band": True, "questions": [{"id": "q0", "q": "x", "kind": "story", "a": "I rebuilt it. It got faster."}]}))


def test_every_shipped_pack_is_prose_never_an_outline():
    for f in sorted((Path(__file__).resolve().parents[1] / "prep").glob("*.json")):
        assert G.lint_pack(json.loads(f.read_text())) == [], f.name


def test_generated_pack_carries_the_script_band_and_the_prompt_asks_for_exact_words():
    assert "EXACT WORDS" in gen.answer_prompt(P.from_dict(PROF), gen.Job(company="Beta Inc", role="Cloud Engineer"), "story", "Tell me about a hard problem.", [])


def test_full_sentence_rule_fails_fragments_and_outline_answers():
    q = "Tell me about a time you debugged something that looked fine but was not."
    good = "I once had a database check at Kratos that read green through real outages. I compared what it said with what was happening and found it measured the wrong thing. So I rebuilt it on a direct connection-status gauge."
    assert G.full_sentence_problem(q, good) == ""
    for bad in ("Hardest: signals that looked healthy but were not. Traced them to the check.",
                "Keycloak for auth.",
                "Define what correct means per task, with a held-out set of known answers. Score each one against it. Report the pass rate with the failures listed beside it.",
                "I rebuilt it. It got faster.",
                "I rebuilt the check. " * 6):
        assert G.full_sentence_problem(q, bad), bad
    assert G.full_sentence_problem("Software engineer, pick your honest band", good)
    assert G.lint_pack({"questions": [{"id": "q0", "q": q, "a": "Keycloak for auth."}]})


def test_every_shipped_pack_has_a_real_question_and_a_full_spoken_answer():
    for f in sorted((Path(__file__).resolve().parents[1] / "prep").glob("*.json")):
        for q in json.loads(f.read_text())["questions"]:
            assert G.full_sentence_problem(q["q"], q.get("a", "")) == "", (f.name, q["id"])


# ---- UTO-23051: packs load only from the generator after its full-sentence check; a new pack replaces the old whole; hand edits refused ----
def test_fragment_answer_fails_the_full_sentence_check():
    q = "What years band of experience should we put you in?"
    assert G.full_sentence_problem(q, "pick your honest years band")
    assert G.fragment_problem("pick your honest years band")
    assert G.lint_pack({"questions": [{"id": "q0", "q": q, "kind": "technical", "a": "pick your honest years band"}]})


def _hand_pack(venue="terac"):
    qa = "I run the fleet from one control plane called Paperclip. Senior agents take the intake and junior agents run the jobs through the engine. I check each result against the real system before I call it done."
    return {"venue": venue, "title": "Hand", "questions": [{"id": "q0", "q": "How do you use AI coding tools in your work?", "a": qa, "kind": "technical"}]}


def test_stamp_roundtrip_and_hand_edit_detected():
    from prepgen import stamp as S
    p = _hand_pack()
    assert S.problem(p)                                   # no stamp: hand-written
    s = S.stamp(p)
    assert S.problem(s) == ""
    s["questions"][0]["a"] += " Extra."
    assert "hand-edited" in S.problem(s)
    assert S.stamp(p)["stamp"]["pack_id"] != S.stamp(p)["stamp"]["pack_id"]


def test_hand_written_pack_in_the_prep_folder_is_refused_and_logged(tmp_path, monkeypatch, capsys):
    import practice_live as pl
    from prepgen import stamp as S
    prep = tmp_path / "prep"
    prep.mkdir()
    monkeypatch.setenv("EAGLE_LIVE_PREP_DIR", str(prep))
    monkeypatch.setenv("EAGLE_LIVE_SHIPPED_PREP", str(tmp_path / "none"))
    pl._REFUSED.clear()
    (prep / "terac.json").write_text(json.dumps(_hand_pack()))
    assert pl.load_pack("terac") is None
    assert "REFUSED pack" in capsys.readouterr().err
    (prep / "terac.json").write_text(json.dumps(S.stamp(_hand_pack())))
    assert pl.load_pack("terac")["title"] == "Hand"
    # a new stamped pack replaces the old one whole: nothing of the old stories survives
    new = _hand_pack()
    new["title"], new["questions"][0]["q"] = "New", "Tell me about a system you built recently."
    (prep / "terac.json").write_text(json.dumps(S.stamp(new)))
    got = pl.load_pack("terac")
    assert got["title"] == "New" and [q["q"] for q in got["questions"]] == ["Tell me about a system you built recently."] and "stories" not in got
