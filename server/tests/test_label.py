"""UTO-8362: the header label is exactly `{Type} · {job title} · #{last4}`, built by script_label() alone."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_queue import vz, run, put, go, script  # noqa: F401,E402


def test_label_shape(vz):
    v, d = vz
    solace = {"id": "fd-senior-full-stack-engineer-596203", "meta": {
        "label": "Founder Full VSL · Solace · Senior Full Stack Engineer · record as Circle + subtitles + their task (FULL-CIRCLE-SUB-DEMO)"}}
    assert v.script_label(solace["meta"], "", "", solace["id"])["label"] == "Founder Full VSL · Senior Full Stack Engineer · #6203"
    up = {"id": "upwork:abc-9471", "meta": {"type": "Upwork Full VSL", "job_title": "AI Engineer (variant X)"}}
    assert v.script_label(up["meta"], "", "", up["id"])["label"] == "Upwork Full VSL · AI Engineer · #9471"


def test_label_on_speaker_script_and_queue(vz):
    v, d = vz
    items = [{"id": "fd-senior-full-stack-engineer-596203", "title": "S", "text": script(1), "meta": {
        "label": "Founder Full VSL · Solace · Senior Full Stack Engineer · record as Circle + subtitles"}}]
    async def f(c):
        await put(c, items)
        await go(c, step=1)
        q = await (await c.get("/queue")).json()
        s = await (await c.get("/speaker-script")).json()
        return q, s
    q, s = run(v, f)
    want = "Founder Full VSL · Senior Full Stack Engineer · #6203"
    assert q["items"][0]["label"] == want and s["label"]["label"] == want
