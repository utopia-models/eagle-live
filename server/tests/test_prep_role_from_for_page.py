"""Prep role (12-22): an invite with no "Role:" takes the role of our FOR page for that company (content/for/<slug>.md)."""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def test_role_comes_from_the_for_page(tmp_path, monkeypatch):
    (tmp_path / "acmevision.md").write_text("---\nkind: lead\ncompany: Acmevision\nrole: Security Engineer\n---\nbody\n")
    (tmp_path / "steer.md").write_text("---\ncompany: 'Steer'\nrole: Principal Engineer\n---\n")
    monkeypatch.setenv("EAGLE_LIVE_FOR_PAGES", str(tmp_path))
    import prep.build as b
    b = importlib.reload(b)
    assert b.for_page_role("Acmevision") == "Security Engineer"
    assert b.for_page_role("acmevision inc") == ""
    assert b.for_page_role("Steer") == "Principal Engineer"
    assert b.for_page_role("") == ""
