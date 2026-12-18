"""UTO-23053: company-first prep: stage 0 company research, public model answers per question, the history-only gate."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from prepgen import company, gate as G, generate as gen, profile as P, public_answers  # noqa: E402

PROF = {"user": "ty", "name": "Ty Lee", "title": "Software Engineer", "location": "Fairfax, VA", "work_authorization": "authorized to work in the US",
        "roles": [{"org": "Kratos", "title": "Software Engineer", "start": "2025-06", "end": "present"}],
        "notes": [{"id": "n1", "text": "SECRETBANKFACT moved billing to 3 instances saving about $50K."}]}
MODEL = ("When something breaks in production, I first protect the customer, then I find the cause, and I write down what changed so it does not happen twice. "
         "I keep my updates short and honest, and I ask for help early when a problem is bigger than I can solve alone, because that is how teams stay fast.")
PAGE = "Reddit thread. Top answer: " + MODEL + " Another reply says good luck."
POST = "Software Engineer at Beta Inc. Python, AWS."


class FakeWeb:
    def __init__(self):
        self.searches = 0

    def search(self, q, n=4):
        self.searches += 1
        return [{"url": "https://www.reddit.com/r/cscareerquestions/comments/abc/x", "title": "t"}, {"url": "https://beta.example/careers", "title": "c"}][:n]

    def fetch(self, url, limit=6000):
        return (PAGE if "reddit" in url else "Beta Inc builds payroll software for small clinics. Values: customers first, ownership. " * 6)[:limit]


class Ask:
    def __init__(self, answer=None):
        self.prompts, self.answer = [], answer

    async def __call__(self, prompt):
        self.prompts.append(prompt)
        if prompt.startswith("You write a company brief"):
            return json.dumps({"product": "payroll software", "customers": "small clinics", "values": "customers first", "role": "Python and AWS",
                               "interviewers_look_for": "ownership and clear communication", "used": [1, 2]})
        if prompt.startswith("From the web pages below"):
            return json.dumps({"answers": [{"page": 1, "quote": MODEL}, {"page": 1, "quote": "A made up quote that is nowhere in any page at all ok ok ok ok ok ok ok"}]})
        if prompt.startswith("You prepare a candidate"):
            return json.dumps({"technical": ["How would you debug a slow API at Beta?", "How do you design for AWS reliability?", "How do you test Python services?"],
                               "story": ["Tell me about a time something broke in production.", "Tell me about a time you owned a hard project."], "asks": ["What does success look like?", "How does the team ship?", "What is next?"]})
        import re
        ids = re.findall(r"\n\[(w[0-9a-f]+)\]", prompt)
        q = prompt.split("QUESTION: ", 1)[1].split("\n", 1)[0]
        logi = {"Where are you based?": "I'm based in Fairfax, Virginia, so I work Eastern hours.", "Are you authorized to work in the US?": "Yes, I'm authorized to work in the US without sponsorship.",
                "What are your salary expectations?": "I'd like to learn more about the role and the range for it first, and I'm sure we can find a number that is fair.",
                "Tell me about yourself.": "I'm a Software Engineer at Kratos, and Beta's payroll mission for small clinics is exactly the kind of work I want to do next.",
                "When could you start?": "I could start about two weeks after an offer."}
        body = logi[q] if q in logi else self.answer(prompt) if self.answer else ("At Beta I would put the customer first, because your clinics depend on payroll running on time. " + MODEL + " I would bring that same ownership to your team.")
        return json.dumps({"answer": body, "from": ids[:1]}) if ids else body


def ctx():
    return G.Context(P.from_dict(PROF), "Beta Inc Software Engineer\n" + POST)


def test_gate_passes_tailoring_and_hypotheticals_and_refuses_false_history():
    ok = ["If I joined Beta Inc I would spend my first 30 days with your team of 12 engineers learning how payroll ships to clinics.",
          "Your customers are small clinics, so at Beta I would treat every payroll run as a promise to 500 families.",
          "At Kratos I work as a Software Engineer and I care about the same things you do."]
    for t in ok:
        assert not G.gate_company(t, "story", ctx()), t
    bad = {"I spent nine years at Google as a Staff Engineer.": "history", "I led a team of 40 engineers at Kratos.": "history",
           "I cut latency by 73 percent last year at Kratos.": "history", "I worked at Stripe before I joined Kratos and built payments there.": "history"}
    for t, rule in bad.items():
        assert {f.rule for f in G.gate_company(t, "story", ctx())} == {rule}, t
    assert G.gate_company("Trips are fine.", "story", ctx())          # still full spoken sentences


def test_public_answer_quotes_must_be_verbatim():
    hits = asyncio.run(public_answers.find("Tell me about a time something broke in production.", "story", "Beta Inc", Ask(), FakeWeb()))
    assert len(hits) == 1 and hits[0].text == MODEL and hits[0].source.startswith("https://www.reddit.com/r/cscareerquestions")
    assert asyncio.run(public_answers.find("Where are you based?", "location", "Beta Inc", Ask(), FakeWeb())) == []


def test_company_brief_is_cached_per_company_with_sources(tmp_path):
    w, a = FakeWeb(), Ask()
    b = asyncio.run(company.research("Beta Inc", "Software Engineer", POST, a, w, tmp_path))
    assert b["product"] == "payroll software" and [s["url"] for s in b["sources"]] == ["https://www.reddit.com/r/cscareerquestions/comments/abc/x", "https://beta.example/careers"]
    n = w.searches
    b2 = asyncio.run(company.research("Beta Inc", "Software Engineer", POST, a, w, tmp_path))
    assert w.searches == n and b2["values"] == "customers first"


def test_pack_is_company_first_and_never_reads_the_career_bank(tmp_path):
    a, w = Ask(), FakeWeb()
    j = gen.Job(company="Beta Inc", role="Software Engineer", venue="beta", post_text=POST, mode="company-first")
    pack = asyncio.run(gen.generate(P.from_dict(PROF), j, a, company_first=True, web=w, cache=tmp_path))
    assert pack["company"]["product"] == "payroll software" and pack["company"]["sources"] and pack["generated"]["mode"] == "company-first"
    assert not any("SECRETBANKFACT" in p or "$50K" in p for p in a.prompts)   # the career bank is not an answer source
    story = next(q for q in pack["questions"] if q["kind"] == "story")
    assert story["from"] and story["from"][0]["source"].startswith("https://www.reddit.com/") and story["url"] == story["from"][0]["source"]
    assert "ownership" in "".join(p for p in a.prompts if "QUESTION:" in p)           # aimed at what the interviewer wants
    assert len(pack["questions"]) == 13 and not pack["generated"]["dropped"]


def test_a_false_history_fact_is_regenerated_then_dropped():
    a = Ask(lambda p: "I led a team of 40 engineers at Google for nine years and shipped everything on time for the whole company.")
    j = gen.Job(company="Beta Inc", role="Software Engineer", venue="beta", post_text=POST)
    pack = asyncio.run(gen.generate(P.from_dict(PROF), j, a, company_first=True, web=FakeWeb()))
    assert all("Google" not in q["a"] for q in pack["questions"])
    assert pack["generated"]["dropped"] and any(f["rule"] == "history" for d in pack["generated"]["dropped"] for f in d["findings"])
