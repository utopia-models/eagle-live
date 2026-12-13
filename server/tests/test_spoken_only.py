"""The Speaker Script shows only what he reads aloud (2026-12-01): no [browser]/[screen] cue lines, no speaker tags,
no bracketed cues, no unfilled placeholder (FILLED_BY_CODE, {...}, TODO)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import eagle_live  # noqa: E402

MD = """# Speaker script: job

## [Tyler] Intro (20 s)
[browser] none: face on screen
FILLED_BY_CODE
[Tyler] Hi, I'm Tyler with Utopia Models.
(pause)
We do [beat] this.
{ask}
TODO

## [AI voice] The app (10 s)
[browser] tab 1: the working app
I made you a video of your thing running.
"""


def test_only_spoken_lines():
    secs = eagle_live.spoken_sections(MD)
    assert [s["lines"] for s in secs] == [["Hi, I'm Tyler with Utopia Models.", "We do this."], ["I made you a video of your thing running."]]


def test_placeholder_only_script_is_not_ready():
    assert not eagle_live.spoken_complete("## [Tyler] Intro (1 s)\n[browser] none\nFILLED_BY_CODE\n")
