"""UTO-8257: the green header is one line, "{Type} · {job title} · #{last4}", the same for every script, the first one included."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_queue import vz, run, put, go, script  # noqa: F401,E402


def test_header_label_for_first_and_next(vz):
    v, d = vz
    items = [{"id": "up-12345678", "title": "Senior AI Engineer", "text": script(2), "meta": {"type": "Upwork Full VSL", "job_id": "12345678"}},
             {"id": "fo-9", "title": "Founder video", "text": script(3), "meta": {"type": "Founder Full VSL", "job": "fo-0042"}}]
    (d / "speaker-script.md").write_text("# 1 Hook\n\n## [Reader] Intro\nhello\n")
    async def f(c):
        await put(c, items)
        first = await (await c.get("/speaker-script")).json()   # before any Next: the file is no queue item's text
        r1 = await go(c, step=1); r2 = await go(c, step=1)
        return first, r1, r2
    first, r1, r2 = run(v, f)
    assert first["label"]["label"] == "Upwork Full VSL · Senior AI Engineer · #5678"
    assert "Hook" not in first["label"]["label"]
    last = lambda r: (r[1] if isinstance(r, tuple) else r)["speaker"]["label"]["label"]
    assert last(r1) == "Upwork Full VSL · Senior AI Engineer · #5678"
    assert last(r2) == "Founder Full VSL · Founder video · #0042"
    html = (Path(__file__).resolve().parents[2] / "app" / "ui" / "index.html").read_text()
    assert 'class="mvp take"' not in html and 'class="mvp redo"' not in html
