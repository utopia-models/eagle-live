"""Replay test (2026-11-15, asked twice): "I want the option to be able to minimize Eagle Live" (Alt+V; Alt+V Alt+V until #13798), and
"I don't want a rule or anything saying like Eagle Live only comes up during VSLs". The window keeper un-minimized Eagle Live every
2 s, so a minimize never stuck. Alt+V Alt+V parks it; the keeper must consult the park before restoring."""
import re
from pathlib import Path

APP = Path(__file__).resolve().parents[2] / "app"
MAIN = (APP / "src" / "main.rs").read_text()
HTML = (APP / "ui" / "app.html").read_text()


def test_alt_v_is_a_global_shortcut():
    """Alt+V is registered always (always_keys), never only while visible (plain_keys); fleet#18644 moved Alt+Up/Down out."""
    always = re.search(r"fn always_keys\(\).*?\n\}\n", MAIN, re.S)
    assert always and re.search(r"Shortcut::new\(Some\(Modifiers::ALT\), Code::KeyV\)", always.group(0)), "Alt+V is not in always_keys"
    m = re.search(r"\.with_shortcuts\((.*?)\)\s*\n\s*\.expect", MAIN, re.S)
    assert m and "always_keys()" in m.group(1), "with_shortcuts does not register always_keys (Alt+V)"


def test_one_alt_v_pops_eagle_live_up_or_hides_it():
    """the deployment's issue 13798 (the user's card 2026-11-15 2:09 PM): "Alt+V pops Eagle Live bottom-left, small". One press, not two."""
    assert "park::alt_v(" not in MAIN, "Alt+V is a single press now (it was Alt+V Alt+V)"
    # Cluely window (12-10): the window never minimizes; Alt+V hide()s and show()s it
    assert "fn hide_window(" in MAIN and ".hide()" in MAIN, "nothing ever hides the window"
    show = MAIN[MAIN.index("fn show_window("):]
    show = show[: show.index("\n}\n")]
    assert ".show()" in show and "reassert_top" in show, "Alt+V must bring Eagle Live back on top (no focus grab: the window is click-through, Cluely avoid-stealing-focus)"


def test_keeper_asks_the_park_and_leaves_a_minimized_window():
    loop = MAIN[MAIN.index("std::thread::spawn(move || loop {"):]
    loop = loop[: loop.index("park::Keep::Restore => {}")]
    assert "park::keep(" in loop, "the 2 s keeper restores a hidden window without asking park.rs"
    assert loop.index("set_content_protected") < loop.index("park::keep("), "content protection must hold while parked"
    rest = MAIN[MAIN.index("park::Keep::Restore => {}"):]
    assert rest.index("is_minimized()") < rest.index("\n}\n"), "a minimized window is the reader's choice: the keeper leaves it"


def test_no_visibility_rule():
    """The ability, not a rule: nothing hides Eagle Live on its own (no VSL/recording gate on showing the window)."""
    assert "w.show()?;" in MAIN, "Eagle Live must still open on screen"
    assert not re.search(r"(?i)(vsl|recording)[^\n]*\.(hide|minimize)\(", MAIN)


def test_helper_bar_lists_alt_v():
    bar = re.search(r'<div id="keylegend">(.*?)</div>', HTML, re.S).group(1)
    assert "<b>Alt+V</b> show / hide" in bar
