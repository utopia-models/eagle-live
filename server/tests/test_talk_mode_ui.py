"""Tyler 2026-12-03: Alt+E / Alt+M drive the gateway's mode through /talk/mode, read it back, and show an error on failure.
Source-level pins on the app (the page needs a browser and LiveKit; the server half is test_talk_mode.py, the pure half mode.test.mjs)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TALK = (ROOT / "app/ui/talk.js").read_text()
INDEX = (ROOT / "app/ui/app.html").read_text()
MAIN = (ROOT / "app/src/main.rs").read_text()


def fn(src, head):
    i = src.index(head)
    return src[i: i + 2500]


def test_the_hotkeys_do_not_need_a_livekit_room():
    line = next(l for l in MAIN.splitlines() if "vizierTalk.toggle('{k}','hotkey')" in l)
    assert "state.room" not in line, "a down LiveKit link must not make Alt+E / Alt+M do nothing when the gateway is reachable"


def test_a_configured_gateway_decides_the_toggle():
    body = fn(TALK, "export async function toggle(")
    assert "if (state.gw)" in body and "setMode(nextMode(" in body
    assert body.index("setMode(") < body.index("saveSwitch()"), "the gateway path returns before the local switch is saved"


def test_only_the_read_back_is_adopted():
    body = fn(TALK, "export async function setMode(")
    assert "adopt(d)" in body and "d.mode" in body
    assert not re.search(r"state\.mode\s*=\s*mode", body), "the asked-for mode is never stored as the state"
    assert "state.modeError" in body, "a failed switch is shown"


def test_the_state_is_polled_and_the_start_state_is_the_gateways():
    assert "readMode(\"poll\")" in TALK
    assert "await readMode(\"start\")" in TALK


def test_mode_is_in_settings_and_on_body():
    """No pill (the user 2026-12-06, UTO-8666): the mode is a SETTINGS row and a data attribute on <body> for headless checks."""
    assert 'k: "mode"' in INDEX and "setMode(" in INDEX
    assert "d.talkMode = state.mode" in TALK
