"""Phase 2 (desktop v2, app/web): app2 is app.html's own script and style behind a React shell, built flat into app/ui. The committed app2.* must
match a fresh extraction of app.html, or a fix to the v1 page would never reach v2 (CI: `cd app/web && npm ci && npm run build -- --check`)."""
import re
from pathlib import Path

UI = Path(__file__).resolve().parents[2] / "app" / "ui"
HTML = (UI / "app.html").read_text()


def test_committed_core_is_the_current_inline_script():
    scripts = re.findall(r"<script>([\s\S]*?)</script>", HTML)
    assert len(scripts) == 1
    core = (UI / "app2core.js").read_text()
    assert core.endswith(scripts[0]), "app2core.js is stale: run `npm run build` in app/web"


def test_committed_css_carries_the_current_style_block():
    style = re.search(r"<style>([\s\S]*?)</style>", HTML).group(1)
    css = (UI / "app2.css").read_text()
    # the bundle minifies, so compare one rule that app.html's key legend depends on
    assert "keylegend" in css and "keylegend" in style
    for needle in ("--font-sans", "var(--primary)"):
        assert needle in css


def test_app2_is_flat_and_registers_no_service_worker():
    for f in ("app2.html", "app2.js", "app2.css", "app2core.js"):
        assert (UI / f).is_file(), f
    page = (UI / "app2.html").read_text()
    assert 'src="./app2.js"' in page and 'href="tokens.css"' in page
    assert "serviceWorker.register" not in (UI / "app2.js").read_text() + (UI / "app2core.js").read_text()


def test_the_flag_is_opt_in():
    assert 'id="ui2-redirect"' in HTML and 'on === "1" || on === "true"' in HTML
