"""Tyler 12-04: the green VSL bar reads meta.bar when the producer sends it; the nav row keeps meta.label."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import eagle_live  # noqa: E402


def test_bar_wins_over_label():
    m = {"label": "Upwork one-shot · FULL-CIRCLE-SUB-DEMO", "bar": "#5045 · Senior Shopify Developer for Store Redesign | CRO Expert"}
    assert eagle_live.script_label(m)["label"] == "#5045 · Senior Shopify Developer for Store Redesign | CRO Expert"


def test_no_bar_keeps_the_label():
    assert eagle_live.script_label({"label": "Client VSL · Acme · progress video"})["label"] == "Client VSL · Acme · progress video"
