"""GET /ui/<file> serves app/ui from the server's checkout, read from disk on every request (a merged UI change is live with no
app rebuild), and /health "ui" carries the checkout's commit and a hash of app/ui that moves when a file changes."""
import importlib, os, sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from server_fixture import run  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def ui(tmp_path, monkeypatch):
    for k in list(os.environ):
        if k.startswith("EAGLE_LIVE_"):
            monkeypatch.delenv(k)
    d = tmp_path / "ui"
    d.mkdir()
    (d / "app.html").write_text("<!doctype html><p>v1</p>")
    (d / "app.js").write_text("export const x = 1;")
    (d / "mode.mjs").write_text("export const y = 2;")
    (d / "s.css").write_text("p{}")
    (d / "package.json").write_text("{}")
    (d / "notes.txt").write_text("not served")
    (tmp_path / "secret.html").write_text("outside")
    monkeypatch.setenv("EAGLE_LIVE_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("EAGLE_LIVE_UI_DIR", str(d))
    import eagle_live
    return importlib.reload(eagle_live), d


def test_serves_ui_files_with_types_and_reads_disk_each_time(ui):
    v, d = ui
    async def f(c):
        out = {}
        for name in ("app.html", "app.js", "mode.mjs", "s.css"):
            r = await c.get("/ui/" + name)
            out[name] = (r.status, r.headers["Content-Type"], r.headers.get("Cache-Control"), await r.text())
        (d / "app.html").write_text("<!doctype html><p>v2</p>")
        out["again"] = await (await c.get("/ui/app.html")).text()
        return out
    o = run(v, f)
    assert o["app.html"][:3] == (200, "text/html; charset=utf-8", "no-cache") and "v1" in o["app.html"][3]
    assert o["app.js"][1].startswith("text/javascript") and o["mode.mjs"][1].startswith("text/javascript")
    assert o["s.css"][1].startswith("text/css")
    assert "v2" in o["again"]


def test_no_path_escape_and_no_unknown_types(ui):
    v, _ = ui
    async def f(c):
        return [(await c.get(p)).status for p in
                ("/ui/notes.txt", "/ui/missing.html", "/ui/..%2Fsecret.html", "/ui/%2E%2E/secret.html", "/ui/../secret.html")]
    assert run(v, f) == [404] * 5


def test_health_names_the_ui_and_its_hash_moves(ui):
    v, d = ui
    async def f(c):
        a = (await (await c.get("/health")).json())["ui"]
        (d / "app.js").write_text("export const x = 22;")
        b = (await (await c.get("/health")).json())["ui"]
        return a, b
    a, b = run(v, f)
    assert len(a["hash"]) == 12 and a["hash"] != b["hash"]
    assert "commit" in a


def test_git_head_reads_a_detached_checkout(tmp_path):
    import eagle_live
    g = tmp_path / ".git"
    g.mkdir()
    (g / "HEAD").write_text("a" * 40 + "\n")
    assert eagle_live.git_head(tmp_path) == "a" * 40
    (g / "HEAD").write_text("ref: refs/heads/main\n")
    (g / "packed-refs").write_text("# pack-refs\n" + "b" * 40 + " refs/heads/main\n")
    assert eagle_live.git_head(tmp_path) == "b" * 40
    assert eagle_live.git_head(tmp_path / "nowhere") is None


def test_the_bundled_index_is_a_loader_and_the_page_is_app_html():
    loader = (ROOT / "app" / "ui" / "index.html").read_text()
    page = (ROOT / "app" / "ui" / "app.html").read_text()
    assert '"/ui/app.html"' in loader and 'invoke("config")' in loader and "/health" in loader
    assert 'location.replace("app.html"' in loader          # the fallback: the bundled copy
    assert "uiWatch(h)" in page and "takeBusy(h)" in page     # reloads on a new UI, never mid-take
    assert "prompter/snap" not in page and 'invoke("snapshot")' not in page
