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


def test_mobile_uses_the_same_values():
    cfg = (ROOT / "mobile" / "tailwind.config.js").read_text().lower()
    for name in ("background", "foreground", "primary", "destructive", "border"):
        val = re.search(rf"--{name}:\s*(#[0-9a-f]{{6}})", TOKENS).group(1)
        assert val in cfg, f"mobile lost the {name} token {val}"
