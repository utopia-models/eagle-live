"""Replay test (the user 2026-11-14): the Script / Context tabs, Tab to switch, arrows to step and the helper bar must not
disappear again. the old default mode and hid all of them; the default is the SCRIPT view now."""
import re
from pathlib import Path

HTML = (Path(__file__).resolve().parents[2] / "app" / "ui" / "app.html").read_text()


def test_default_mode_is_the_calendar():
    m = re.search(r"function autoMode\(\) \{ return (.*?); \}", HTML)
    assert m, "autoMode() missing"
    assert m.group(1).strip() == '"cal"', "the default is the Calendar, as on the phone app (the Speaker Script moved to Universe, fleet#18802)"


def test_script_and_context_tabs_exist():
    assert 'data-t="script"' in HTML and 'data-t="context"' in HTML


def test_helper_bar_lists_the_keys():
    bar = re.search(r'<div id="keylegend">(.*?)</div>', HTML, re.S).group(1)
    for k in ("↑ ↓", "← →", "Tab", "Alt+V"):
        assert k in bar, f"helper bar lost {k}"


def test_tab_and_arrow_handlers_exist():
    assert 'k === "Tab"' in HTML and "window.eagleLiveTab" in HTML
    assert "window.eagleLivePart" in HTML and "ArrowDown" in HTML and "ArrowUp" in HTML


def test_one_top_row_talk_script_context():
    """the user 2026-11-14: one top bar, no second SCRIPT row, no Do not say; CALL appears only while a call is live.
    Superseded in part by his cards of 2026-11-15 2:09 PM (the deployment's issue 13798): the row also carries SETTINGS / DESKS /
    AGENTS and Tab cycles TALK / SETTINGS / DESKS / AGENTS (test_panels_ui.py); SCRIPT and CONTEXT stay in the row.
    UTO-8666 (the user 2026-12-06): the row was VSLs, Calls, SETTINGS; VSLs moved to Universe (fleet#18802), Calendar leads it."""
    for i, label in (("tab-calls", "Calls"), ("tab-settings", "SETTINGS")):
        assert re.search(rf'id="{i}"[^>]*>{label}</span>', HTML), f"top bar lost {label}"
    assert 'id="tab-tscript"' not in HTML
    assert re.search(r"#rtabs \{ display:none !important; \}", HTML), "the second tab row must stay hidden"


def test_context_tab_is_live_activity():
    assert "WHAT EAGLE IS DOING" in HTML and "buildlog?n=30" in HTML


def test_no_eagle_script_tab():
    assert "tab-hscript" not in HTML and "p-hscript" not in HTML and "Eagle Script" not in HTML
    assert "18791" not in HTML, "no call into a live browser driver"
