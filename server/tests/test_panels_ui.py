"""the deployment's issue 13798 (the user's cards 2026-11-15 2:09 PM): "Tab cycles four Eagle Live panels: Live transcript, Settings (voice
picker, ears/mouth, wake rules), Desk picker, Agent status." Static checks on the app page: the four panels exist, Tab
cycles exactly them, the global arrows reach a panel, and every setting row is changeable from the keyboard."""
import re
from pathlib import Path

HTML = (Path(__file__).resolve().parents[2] / "app" / "ui" / "app.html").read_text()


def test_four_panels_and_their_tabs_exist():
    for k in ("calls", "settings", "qc", "approval"):
        assert f'id="tab-{k}"' in HTML and f'id="m-{k}"' in HTML, k
    assert 'id="tab-tscript"' not in HTML and 'id="m-tscript"' not in HTML   # the VSLs tab moved to Universe (fleet#18802)


def test_talk_tab_is_gone_and_nothing_speaks_aloud():
    assert 'id="tab-talk"' not in HTML and 'id="m-talk"' not in HTML and 'id="talkmain"' not in HTML
    assert "speechSynthesis" not in HTML and "SpeechSynthesisUtterance" not in HTML


def test_tab_cycles_the_three_panels_and_qc_approval_are_gone():
    """The user 2026-11-22: QC and APPROVAL "fixed or removed": removed. Tab cycles Calendar, Calls, SETTINGS (the VSLs tab moved to
    Universe with the prompter, fleet#18802)."""
    fn = HTML[HTML.index("window.eagleLiveTab = () =>"):]
    fn = fn[: fn.index("};")]
    assert '["cal", "calls", "settings"]' in fn   # Tab walks the row as drawn, Calendar included (SCRIPT #14)
    assert re.search(r'const PANELS = \["settings"\]', HTML)
    for k in ("qc", "approval"):
        assert re.search(rf'<span id="tab-{k}" hidden></span>', HTML), k     # an inert stub, never a visible tab
        assert f'class="tab hs" id="tab-{k}"' not in HTML, k


def test_settings_has_no_voice_transcript_or_talk_link():
    assert 'id="settalk"' not in HTML and "pollTalk" not in HTML and 'src="talk.js"' not in HTML and "eagleLiveTalk" not in HTML


def test_no_desks_or_agents_panel_and_no_job_header():
    """the reader 2026-11-22: DESKS and AGENTS are gone for now. The VSL job header, the speaker script and the hand-off went with
    the prompter to Universe (fleet#18802)."""
    for k in ("desks", "agents"):
        assert f'id="tab-{k}"' not in HTML and f'id="m-{k}"' not in HTML, k
    assert 'id="jobhdr"' not in HTML and "loadHdr" not in HTML and "maybeHandoff" not in HTML and 'api("handoff"' not in HTML


def test_global_arrows_drive_the_panels():
    step = HTML[HTML.index("window.eagleLiveStep = d =>"):][:200]
    part = HTML[HTML.index("window.eagleLivePart = d =>"):][:200]
    assert "panelStep(d)" in step and "panelChange(d)" in part


def test_settings_has_no_voice_rows():
    rows = HTML[HTML.index("function settingRows"):HTML.index("function drawSettings")]
    for k in ("voice", "ears", "mouth", "wake_on", "wake_call", '"mode"'):
        assert f'k: {k if k.startswith(chr(34)) else chr(34)+k+chr(34)}' not in rows, k


def test_eagle_live_has_no_diagram_or_app_tab():
    """the reader 2026-11-22: the architecture diagram and the working app are plain Chrome tabs the take driver opens, not Eagle Live tabs."""
    low = HTML.lower()
    assert "pvframe" not in low and "tab-pv" not in low and "<iframe" not in low and "preview" not in low
    assert "Mouth" not in HTML and "mouth</b>" not in HTML


def _sections(md):
    import sys; sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import eagle_live
    return eagle_live.spoken_sections(md)


INTRO_ONLY = """# Upwork Intro VSL \u00b7 Take 1

## [Host] Intro
Hi, I'm Alex Doe.
I'm looking at your AI Automation Architect post.
I have an architecture diagram and an MVP ready.

## HANDOFF: the voice agent takes over
Stay silent, the voice agent takes over.

## [AI voice] Architecture diagram
Every morning a routine wakes the chief of staff.
It reads your priorities from memory.

## [AI voice] Working app
Here's one morning briefing, box by box.
"""
ENTIRE = """# Upwork Full VSL \u00b7 Take 1

## [Host] Your post
I read your whole post.
You want one chief of staff.

## [Host] The demo
Here is the demo.
"""


def _no_paragraphs(secs):
    for s in secs:
        for l in s["lines"]:
            assert len(l.split()) <= 15, ("a paragraph, not a line", l)
            assert not re.search(r'[.!?]["\u201d]?\s+[A-Z]', l), ("two sentences in one row", l)
