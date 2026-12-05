"""The script schema (2026-12-04, asked many times): the Speaker Script shows only lines he says. Metadata (a description line,
a link, a note, a caption, an HTML comment) is never shown or counted, and the prompter and the Speaker Script agree."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vizier  # noqa: E402

CONTENT = """# Eagle Eye in 100 Seconds
## 1 · Eagle Eye in 100 Seconds
Note: Description line 1: github.com/utopia-models/eagle-eye
Description line 2: subscribe for more
<!-- meta
Caption: the two rings
-->
https://github.com/utopia-models/eagle-eye
On screen: the eye

Eagle Eye, an open-source networking machine.
One line installs it: `curl -fsSL eagleeye.sh/install | sh`.
My public work is at tyleryouk.com/work.
Step one: purpose.
"""

SPOKEN = ["Eagle Eye, an open-source networking machine.",
          "One line installs it: curl -fsSL eagleeye.sh/install | sh.",
          "My public work is at tyleryouk.com/work.",
          "Step one: purpose."]


def test_speaker_script_shows_spoken_lines_only():
    assert [s["lines"] for s in vizier.spoken_sections(CONTENT)] == [SPOKEN]


def test_prompter_and_speaker_script_agree():
    assert [k["lines"] for k in vizier.parse_takes(CONTENT)] == [SPOKEN]


def test_metadata_only_script_is_not_ready():
    assert not vizier.spoken_complete("## 1 · x\nNote: Description line 1: github.com/a/b\nhttps://x.io/y\n<!-- a -->\n")


def test_record_queue_puts_cash_first():
    items = [{"id": "content:a", "source": "content"}, {"id": "teardown:b", "source": "teardowns"},
             {"id": "fv:c", "source": "founder-fullvsl"}, {"id": "upwork:d", "source": "oneshot"},
             {"id": "clip:C18", "source": "introclips"}, {"id": "hunt:e", "source": "oneshot"},
             {"id": "x", "source": "other", "meta": {"priority": 1}}]
    assert [i["id"] for i in vizier.queue_order(items)] == ["clip:C18", "x", "upwork:d", "hunt:e", "fv:c", "teardown:b", "content:a"]
