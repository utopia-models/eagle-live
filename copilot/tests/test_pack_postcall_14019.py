"""UTO-14019: context pack (C2), T-60/T-10 schedule, arm with pack id, post-call Twenty note + tasks, pack write-back, gap list."""
import datetime as dt, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pack as K
import postcall as P

NOW = dt.datetime(2026, 12, 14, 15, 0, tzinfo=dt.timezone.utc)
BRIEF = {"id": "evt1", "title": "Recruiter screen", "start": "2026-12-14T15:50:00Z", "kind": "meeting", "fp": "f1",
         "person": {"name": "Kyle Conte", "email": "kyle@innov.com", "role": "Recruiter"}, "company": "Innovative Solutions",
         "profile": ["Recruiter at Innovative Solutions"], "history": ["2026-12-11 emailed about the Cloud Engineer role"], "last_call": ["asked about start date"],
         "goal": "Pass the recruiter screen for the Cloud Engineer role",
         "questions": [{"q": "Walk me through your cloud experience", "a": "Kratos Prometheus exporter, AWS EC2"}],
         "ask": ["What is the interview process?"], "texts": [], "emails": [],
         "application": {"role": "Cloud Engineer", "company": "Innovative Solutions", "applied_at": "2026-12-09T10:00:00Z"}}
TYLER = [("tyler", "rates", "AI consulting 75 USD/h; employment floor 100 USD/h"), ("story", "story:exporter", "Prometheus exporter at Kratos")]


def test_pack_has_typed_tagged_chunks_and_a_header(tmp_path):
    pk = K.build_pack(BRIEF, NOW, prior=[], tyler=TYLER)
    types = {c["type"] for c in pk["chunks"]}
    assert {"who", "what", "history", "prior", "qa", "ask", "tyler", "story"} <= types
    assert all(c["tag"] and c["text"] for c in pk["chunks"])
    assert "GOAL: Pass the recruiter screen" in pk["header"] and "LIKELY Q: Walk me through" in pk["header"] and len(pk["header"]) <= K.HEADER_CHARS
    assert any(c["tag"] == "application" and "Cloud Engineer at Innovative Solutions" in c["text"] for c in pk["chunks"])
    assert "no job description text" in pk["gaps"]
    K.save(pk, tmp_path)
    assert K.load("cal:evt1", tmp_path)["header"] == pk["header"]


def test_jd_text_fetched_from_the_application_url_becomes_a_what_chunk():
    b = dict(BRIEF, application=dict(BRIEF["application"], url="https://jobs.example/cloud"))
    pk = K.build_pack(b, NOW, jd_fetch=lambda u: "Requires Kubernetes, Terraform, AWS.", prior=[], tyler=[])
    assert any(c["tag"] == "job-description" and "Terraform" in c["text"] for c in pk["chunks"]) and "no job description text" not in pk["gaps"]


def test_tyler_chunks_read_rates_from_the_files_and_stories_from_the_prep_data():
    ch = K.tyler_chunks()
    rates = next(t for typ, tag, t in ch if tag == "rates")
    assert "AI consulting (a client or a prospect)" in rates and "not set" not in rates
    assert any(typ == "story" for typ, _, _ in ch) and any(tag.startswith("bank:") for _, tag, _ in ch)


def test_due_t60_first_then_t10_rebuild():
    start = dt.datetime(2026, 12, 14, 16, 0, tzinfo=dt.timezone.utc)
    b = dict(BRIEF, start=start.isoformat())
    assert not K.due(b, None, start - dt.timedelta(minutes=90))          # too early
    assert K.due(b, None, start - dt.timedelta(minutes=58))              # T-60: first build
    pk = {"built": (start - dt.timedelta(minutes=58)).strftime("%Y-%m-%dT%H:%M:%SZ"), "brief_fp": "f1"}
    assert not K.due(b, pk, start - dt.timedelta(minutes=30))            # nothing changed
    assert K.due(b, pk, start - dt.timedelta(minutes=9))                 # T-10 rebuild
    assert K.due(dict(b, fp="f2"), pk, start - dt.timedelta(minutes=30)) # inputs changed
    assert not K.due(b, None, start + dt.timedelta(minutes=20))          # call started long ago


def test_arm_carries_the_pack_id():
    import briefs as C
    sent = []
    b = dict(BRIEF, end="2026-12-14T16:30:00Z", pack_id="evt1")
    C.arm_eagle_live([b], NOW + dt.timedelta(minutes=45), send=lambda body: sent.append(body) or {"ok": True})
    assert sent[0]["pack_id"] == "evt1"


def test_record_call_feeds_the_next_calls_prior_chunks(tmp_path):
    K.record_call("evt1", [{"speaker": "THEM", "text": "when could you start"}, {"speaker": "ME", "text": "two weeks"}], ["Wants a start date"],
                  [{"owner": "Tyler", "date": "2026-12-15", "what": "Send availability"}], "2026-12-14", tmp_path)
    pr = K.prior_chunks("kyle@innov.com", "Kyle Conte", packs_dir=tmp_path, exclude="evt2")
    pk = K.load("evt1", tmp_path); pk["person"] = {"name": "Kyle Conte", "email": "kyle@innov.com"}; K.save(pk, tmp_path)
    pr = K.prior_chunks("kyle@innov.com", "Kyle Conte", packs_dir=tmp_path, exclude="evt2")
    assert any("Send availability" in t for _, _, t in pr) and any("when could you start" in t for _, _, t in pr)
    assert not any("two weeks" in t for _, _, t in pr)   # only THEM lines are kept as a reference


class FakeCrm:
    def __init__(self, person=True):
        self.person, self.rows = person, {"notes": [], "tasks": [], "noteTargets": [], "taskTargets": []}

    def find_person(self, e):
        return {"id": "p-1"} if self.person else None

    def _q(self, s):
        return '"' + s + '"'

    def _list(self, plural, filt, limit=60):
        key = filt.split('"%')[1].split('%"')[0]
        return [r for r in self.rows[plural] if key in r.get("title", "")]

    def _create(self, plural, singular, body):
        r = dict(body, id=f"{plural}-{len(self.rows[plural])}")
        self.rows[plural].append(r)
        return r


RES = {"summary": ["Kyle wants a start date"], "next_steps": [{"owner": "Tyler", "date": "2026-12-15", "what": "Send availability"},
                                                              {"owner": "Kyle", "date": "none stated", "what": "Send the JD"}], "call_date": "2026-12-14T15:50:00Z"}
LINES = [{"ts": 1796984255, "speaker": "THEM", "text": "when could you start"}]


def test_twenty_note_and_one_task_per_tyler_step_and_idempotent():
    c = FakeCrm()
    out = P.twenty_note_and_tasks(RES, BRIEF, LINES, c)
    assert out["ok"] and out["note"] and len(out["tasks"]) == 1
    assert "Send the JD" in c.rows["notes"][0]["bodyV2"]["markdown"]            # the other side's step is in the note
    assert c.rows["tasks"][0]["dueAt"].startswith("2026-12-15") and c.rows["taskTargets"][0]["targetPersonId"] == "p-1"
    again = P.twenty_note_and_tasks(RES, BRIEF, LINES, c)
    assert again["note"] is None and again["tasks"] == [] and len(c.rows["notes"]) == 1 and len(c.rows["tasks"]) == 1


def test_twenty_skips_when_no_person_or_email():
    assert P.twenty_note_and_tasks(RES, BRIEF, LINES, FakeCrm(person=False))["skipped"].endswith("is not in Twenty")
    assert "no attendee email" in P.twenty_note_and_tasks(RES, {"person": {}}, LINES, FakeCrm())["skipped"]


def test_gap_list_logs_unused_low_confidence_questions_once(tmp_path):
    cards = [{"ev": "card", "asked": "Do you know Rust?", "confidence": "low", "source": ""},
             {"ev": "card", "asked": "What is your rate?", "confidence": "high", "source": "[rates]"},
             {"ev": "card", "asked": "Used one", "confidence": "low"}, {"ev": "used", "asked": "Used one"}]
    g = tmp_path / "gaps.jsonl"
    assert P.gap_list(LINES, cards, g)["gaps"] == 1
    assert P.gap_list(LINES, cards, g)["gaps"] == 0 and json.loads(g.read_text())["q"] == "Do you know Rust?"
