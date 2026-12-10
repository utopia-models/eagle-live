"""Calm copy (Tyler 12-08): one shared tokens file. design/tokens.css is the source; app/ui/tokens.css is its flat served copy;
app.html has no colour literal of its own and links tokens.css; the phone's tailwind config carries the same values."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOKENS = (ROOT / "design" / "tokens.css").read_text()
HTML = (ROOT / "app" / "ui" / "app.html").read_text()


def test_served_copy_equals_source():
    assert (ROOT / "app" / "ui" / "tokens.css").read_text() == TOKENS


def test_page_links_tokens_and_has_no_colour_literal():
    assert 'href="tokens.css"' in HTML
    lits = re.findall(r"(?<![&\w])#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?\b(?![;\w])", re.sub(r"var\(--(?:ok|bad),#\w+\)", "", HTML))
    assert not lits, f"colour literals outside tokens.css: {sorted(set(lits))}"


def test_mobile_takes_its_palette_from_its_own_theme_file():
    """Tyler 12-10 (look = Cluely glass, dark glass + one blue accent) is the /app/ palette, mobile/src/theme.json (tests in mobile/src/theme.test.ts);
    the classic page keeps design/tokens.css until it is retired, so the two are no longer the same values."""
    import json
    cfg = (ROOT / "mobile" / "tailwind.config.js").read_text()
    theme = json.loads((ROOT / "mobile" / "src" / "theme.json").read_text())
    assert 'require("./src/theme.json")' in cfg
    assert theme["primary"].lower() != "#ffc53d" and "T.background" in cfg and "T.primary" in cfg
