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


def _var(name):
    m = re.search(rf"^\s*--{name}:\s*(#[0-9a-fA-F]{{6}})\b", TOKENS, re.M)
    assert m, f"--{name} missing from design/tokens.css"
    return m.group(1).upper()


def test_family_dark_palette():
    """fleet#19105 (box 2 of the family look, R1, R12): the call window is always the Eagle family dark, copied from the
    [data-theme="dark"] block of https://brand.utopiamodels.ai/v1/eagle-tokens.css: night page, pale gold accent with ink on it."""
    assert _var("background") == "#0E0E10"
    assert _var("foreground") == "#EDEBE6"
    assert _var("primary") == "#EBE2C2"
    assert _var("primary-foreground") == "#141416"
    assert _var("link") == "#EBE2C2"
    assert "prefers-color-scheme" not in TOKENS  # always dark, even when the computer is set to light (AE2)


def test_no_clear_sky_cyan_left():
    for f in ("design/tokens.css", "app/ui/tokens.css", "app/ui/index.html"):
        src = (ROOT / f).read_text().lower()
        assert "#00a2c7" not in src and "#4ccce6" not in src and "#23afd0" not in src, f
