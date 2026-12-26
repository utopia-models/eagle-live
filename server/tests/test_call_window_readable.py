"""fleet#19180: the call window reads at AA and cuts no title on a phone (WCAG 2 1.4.3 contrast, 1.4.10 reflow)."""
import re
from pathlib import Path

UI = Path(__file__).resolve().parents[2] / "app" / "ui"
HTML = (UI / "app.html").read_text()


def rules(css, selector_part):
    return [body for sel, body in re.findall(r"([^{}]*)\{([^{}]*)\}", css) if selector_part in sel]


def test_older_cards_recede_by_colour_not_opacity():
    """Opacity .45 gave 2.61 to 3.81 to 1. Muted text (--muted-foreground) holds AA."""
    for f in ("app.html", "app2.css"):
        old = rules((UI / f).read_text(), ".card.old")
        assert old, f
        assert not [b for b in old if "opacity" in b], f
    assert re.search(r"\.card\.old div\.say[^{]*\{[^}]*color:var\(--dim\)", HTML)


def test_call_title_wraps_on_a_phone():
    phone = HTML[HTML.index("@media (max-width:760px) {   /* the phone"):]
    title = rules(phone[:phone.index("\n  }\n")], "#callstitle")
    assert title and "white-space:normal" in title[0]
