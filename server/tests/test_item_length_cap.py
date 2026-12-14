"""Tyler 12-13: a video is about 2 minutes; 5 minutes (750 words at 2.5 words/s) is the absolute max."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import item_context

sec = lambda t: [{"title": "x", "lines": [l for l in t.splitlines() if l.strip()]}]


def test_two_minutes_passes_and_fifteen_hundred_words_is_refused():
    assert item_context.too_long(" ".join(["w"] * 300), sec) is None
    assert item_context.too_long(" ".join(["w"] * 750), sec) is None
    msg = item_context.too_long(" ".join(["w"] * 1550), sec)
    assert msg and "1550" in msg and "300 s" in msg
