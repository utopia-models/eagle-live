"""UTO-17290 (ask 10153, "context in the background"): the call-state layer and the practice mode."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import callstate  # noqa: E402
import producer as cp  # noqa: E402

BRIEF = "GOAL: book a paid pilot for the sales team\nOFFER: pilot $2,400 for 2 weeks; then $49 per seat per month"


def tr(*rows):
    return [{"id": i, "speaker": s, "text": t, "final": True} for i, (s, t) in enumerate(rows, 1)]


def test_answered_open_objection_commitment_and_goals():
    t = tr(("THEM", "Hi Tyler, thanks for making the time."),
           ("ME", "Thanks for having me."),
           ("THEM", "How does the copilot work on a live call?"),
           ("ME", "It listens to both sides and shows a card for every question in about two seconds."),
           ("THEM", "Honestly that sounds too expensive for us."),
           ("THEM", "I'll loop in our ops lead after this."),
           ("ME", "The pilot is $2,400 for 2 weeks, then $49 per seat per month."),
           ("THEM", "Does it sync with HubSpot?"))
    s = callstate.reduce(t, [], BRIEF)
    assert s["answered"] == ["How does the copilot work on a live call?"]
    assert s["open"] == ["Does it sync with HubSpot?"]
    assert s["objections"] == ["Honestly that sounds too expensive for us."]
    assert s["commitments"] == ["I'll loop in our ops lead after this."]
    assert s["goals_done"] == ['offer "pilot $2,400 for 2 weeks"', 'offer "then $49 per seat per month"'] and s["goals_left"][0].startswith('goal "book a paid pilot')
    assert s["phase"] == "objection"


def test_phases_and_empty():
    assert callstate.text(callstate.reduce([], [], BRIEF)) == ""
    assert callstate.reduce(tr(("THEM", "Hello there Tyler")), [], "")["phase"] == "opening"
    closing = tr(*[("THEM", "Tell me about your stack please?")] * 4, ("THEM", "Great, we'll be in touch with next steps."))
    assert callstate.reduce(closing, [], "")["phase"] == "closing"


def test_text_is_bounded():
    long = tr(*[("ME", "word " * 60), ("THEM", "What about the " + "very " * 40 + "long question?")] * 10)
    assert 0 < len(callstate.text(callstate.reduce(long, [], BRIEF))) <= callstate.MAX_CHARS


def test_card_prompt_carries_state_only_when_on(monkeypatch):
    t = tr(("THEM", "How does it work?"), ("ME", "It shows a card for each question they ask."), ("THEM", "Does it sync with HubSpot?"))
    st = {"title": "x", "brief": BRIEF, "transcript": t, "cards": []}
    assert "CALL STATE SO FAR" in cp.card_prompt(st, t[-1], with_context=False)
    monkeypatch.setattr(cp, "CALL_STATE", False)
    assert "CALL STATE SO FAR" not in cp.card_prompt(st, t[-1], with_context=False)


