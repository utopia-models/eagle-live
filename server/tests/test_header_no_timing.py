"""Tyler 2026-11-26 (ask 4352, UTO-12901): "Make the text fit for the green top section and there's no need for (VSL # Intro (17 s))".
A script that opens on a section heading has no title line, so the green bar never shows "# Intro (17 s)"; a section heading
shows without its read-time; the bar's label is sized to fit, never cut off."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import eagle_live  # noqa: E402

HTML = (Path(__file__).resolve().parents[2] / "app" / "ui" / "app.html").read_text()
MD = "## [Tyler] Intro (17 s)\n[browser] face\nHi, I'm Tyler.\n\n## 2 · Your demo (35s)\nHere it is running.\n"


def test_page_strips_the_read_time_and_fits_the_bar():
    fn = HTML[HTML.index("function drawHdr"):HTML.index("let tsRows")]
    assert "SECS_RE" in fn and 'replace(/^#+\\s*/, "")' in fn and "requestAnimationFrame(fitHdr)" in fn
    assert "h.scrollWidth > h.clientWidth" in fn and "HDR_MIN_PX" in fn
    sre = re.search(r"const SECS_RE = /(.+)/i;", HTML).group(1).replace("\\\\", "\\")
    assert re.search(sre, "Intro (17 s)", re.I) and not re.search(sre, "Intro", re.I)
    assert '.replace(SECS_RE, "")' in HTML[HTML.index("function drawTscript"):]
