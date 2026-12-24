"""Spec 004: one prep folder per call: store, display read, research checks, T-60 build and T-10 refresh, the event filter."""
import asyncio
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import practice_live  # noqa: E402
from prep import build, research as rs, store  # noqa: E402

CORPUS = "Tyler built 13 alert rules and a Prometheus exporter at Acme. Location: Fairfax, VA."
EV = {"id": "abc123evt", "start": "2026-12-22T14:00:00Z", "title": "Interview with Acmevision", "people": []}


def fake_ask(replies):
    calls = []

    async def ask(prompt, timeout=0, nice=0):
        calls.append(prompt)
        return "progress noise\n" + replies[min(len(calls) - 1, len(replies) - 1)]
    ask.calls = calls
    return ask


def replies(extra_a=None):
    rep = {"company": "Acmevision", "company_summary": "CV platform", "role": "Security Engineer", "role_source": "https://x/job", "posting_url": "https://x/job",
           "posting": "Own security.", "ask_them": ["What next?"],
           "reported": [{"q": "Where are you based?", "kind": "recruiter", "reported_answer": "US", "source": "https://reddit.com/r/a", "source_kind": "reddit"},
                        {"q": "How would you secure GKE?", "kind": "technical", "reported_answer": "private cluster", "source": "https://glassdoor.com/b", "source_kind": "glassdoor"},
                        {"q": "No source question", "kind": "technical", "reported_answer": "x", "source": "", "source_kind": "other"}]}
    good = "At Acme I built 13 alert rules on our Prometheus stack, so I would start from audit logs and alerting before hardening the cluster further."
    ans = [{"i": 0, "a": extra_a or good, "basis": "done"},   # items are ordered technical first: 0 is the GKE question
           {"i": 1, "a": "I live in Fairfax, VA and I am authorized to work in the United States with no sponsorship needed.", "basis": "done"}]
    ok = [{"i": 0, "ok": True}, {"i": 1, "ok": True}]
    return [f"<json>{json.dumps(rep)}</json>", f"<json>{json.dumps(ans)}</json>", f"<json>{json.dumps(ok)}</json>"]


def test_event_filter():
    assert build.is_interview("Interview with Acmevision")
    assert not build.is_interview("Tour: Assem garden studio")
    assert build.company_of("Interview with Acmevision") == "Acmevision"
    assert build.company_of("Stripe technical interview") == "Stripe"


def test_research_orders_technical_first_and_sources_every_item():
    r = asyncio.run(rs.research("Acmevision", ask=fake_ask(replies()), corpus=CORPUS))
    assert [q["kind"] for q in r["questions"]] == ["technical", "recruiter"]
    assert all(q["source"].startswith("https://") for q in r["questions"])


def test_invented_figure_and_egypt_are_dropped():
    bad = "At Acme I cut incident time by 73% across 400 services after a trip to Cairo, so I would harden the cluster the same way."
    rp = replies(bad)
    redo = [{"i": 0, "a": bad, "basis": "how-i-would"}]   # the rewrite is still bad: dropped
    r = asyncio.run(rs.research("Acmevision", ask=fake_ask([rp[0], rp[1], rp[2], f"<json>{json.dumps(redo)}</json>"]), corpus=CORPUS))
    assert [q["q"] for q in r["questions"]] == ["Where are you based?"] and r["dropped"] == ["How would you secure GKE?"]


def test_no_sourced_report_raises():
    rep = {"reported": [{"q": "x", "kind": "technical", "source": "", "reported_answer": ""}]}
    try:
        asyncio.run(rs.research("Z", ask=fake_ask([f"<json>{json.dumps(rep)}</json>"]), corpus=CORPUS))
        assert False
    except rs.ResearchError:
        pass


def test_t60_build_t10_refresh_and_display(tmp_path, monkeypatch):
    monkeypatch.setenv("EAGLE_LIVE_PREP_DIR", str(tmp_path))
    monkeypatch.setattr(build, "BRIEF_DIRS", [str(tmp_path / "none")])
    start = dt.datetime(2026, 12, 22, 14, 0, tzinfo=dt.timezone.utc)
    ask = fake_ask(replies())
    assert asyncio.run(build.run(start - dt.timedelta(minutes=90), [EV], ask=ask, corpus=CORPUS)) == []   # before T-60: nothing
    assert asyncio.run(build.run(start - dt.timedelta(minutes=59), [EV], ask=ask, corpus=CORPUS))        # T-60: built
    d = tmp_path / EV["id"]
    assert {p.name for p in d.iterdir()} == set(store.FILES)
    assert asyncio.run(build.run(start - dt.timedelta(minutes=30), [EV], ask=ask, corpus=CORPUS)) == []
    n = len(ask.calls)
    assert asyncio.run(build.run(start - dt.timedelta(minutes=9), [EV], ask=ask, corpus=CORPUS))         # T-10: refreshed, no new research
    assert len(ask.calls) == n and store.read(EV["id"])["refreshed"].startswith("2026-12-22T13:51")
    assert asyncio.run(build.run(start - dt.timedelta(minutes=8), [EV], ask=ask, corpus=CORPUS)) == []
    # the display's one read path lists it, and the copilot context carries the whole folder
    files = practice_live.pack_files((tmp_path,))
    assert files["acmevision"] == [d / "prep.json"]
    pk = practice_live.read_pack(files["acmevision"][0])
    assert pk and pk["questions"][0]["q"] == "How would you secure GKE?"
    assert "Reported interview questions" in store.context(EV["id"]) and store.card(EV["id"])["questions"][0]["source"]
    (d / "prep.json").write_text((d / "prep.json").read_text().replace("GKE", "EKS"))   # a hand edit is refused
    assert store.read(EV["id"]) is None


def test_event_id_is_a_safe_folder_name():
    try:
        store.folder("../x")
        assert False
    except ValueError:
        pass
