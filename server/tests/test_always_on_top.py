"""Replay test (2026-12-07): "[Vizier] is not at the front of the screen anymore ... whenever I click on the browser, it
just goes behind the browser". Always-on-top is on by default, re-asserted on blur and on Alt+V; the pin button cannot
turn it off."""
import pathlib, re

APP = pathlib.Path(__file__).resolve().parents[2] / "app"
MAIN = (APP / "src" / "main.rs").read_text()


def test_topmost_defaults_on():
    m = re.search(r"fn want_top\(\) -> bool \{(.*?)\n\}", MAIN, re.S)
    assert m and "unwrap_or(true)" in m.group(1) and '!= "0"' in m.group(1)
    assert '"alwaysOnTop": true' in (APP / "tauri.conf.json").read_text()


def test_reasserted_on_blur_and_alt_v():
    assert re.search(r"WindowEvent::Focused\(false\) => reassert_top", MAIN)
    restore = MAIN.split("park::Toggle::Restore")[1][:600]
    assert "reassert_top" in restore


def test_pin_button_does_not_toggle_off():
    pin = MAIN.split('"pin" =>')[1][:300]
    assert "write(" not in pin and "!want_top()" not in pin
