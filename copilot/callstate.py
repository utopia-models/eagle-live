"""callstate.py: the call-state layer (L3) of the Eagle Live / Vizier copilot (UTO-17290, ask 10153).

Tyler, 2026-12-10: "if we can master it and basically have it set up where we have context in the background". The copilot
already had the call's brief (L2) and the last few transcript lines (L4); what it lacked was a memory of the call itself
(docs/features/calls-copilot/architecture.md, section 2, rollout step 1). This module derives that memory from the transcript
and the cards, with no model and no network, so it costs nothing on the card's critical path:

  phase           opening | discovery | objection | closing
  said_by_me      the last few things Tyler said (so a card never contradicts or repeats him)
  answered        THEM questions Tyler already answered (ME spoke 4+ words after it)
  open            THEM questions nobody answered yet, oldest first
  objections      THEM pushback lines
  commitments     what THEM said they will do ("I'll send", "we can", "let's schedule")
  goals_done      brief GOAL/ASK/OFFER lines Tyler already covered (>= 50% of their content words in his lines)
  goals_left      the brief lines still to cover

`reduce(transcript, cards, brief)` returns the dict; `text(state)` renders it in under MAX_CHARS for the card prompt.
"""
import re

try:
    import core
except ImportError:   # imported as a package module (tests)
    from . import core

MAX_CHARS = 700
ANSWER_WORDS = 4      # an ME line of 4+ words after a THEM question answers it
SAID_KEEP = 4
STOP = set("a an the and or but so to of in on at for with about is are was were be been it its this that you your i we our "
           "me my do does did can could would will should have has had just like um uh okay ok yeah well really they them their "
           "per as by from not no yes".split())
COMMIT = re.compile(r"\b(i'?ll|i will|we'?ll|we will|we can|let'?s|i can|happy to|we'?d like to|i'?d like to|send (you|over)|"
                    r"set up|schedule|follow up|loop in|get back to you)\b", re.I)
CLOSING = re.compile(r"\b(next steps?|follow up|any (other |more )?questions for (me|us)|wrap (up|things up)|out of time|"
                     r"great talking|thanks for your time|we'?ll be in touch|send (you|over)|schedule)\b", re.I)
LABELS = r"(GOAL|ASKS?|OFFER|PROOF|QUESTIONS TO ASK|POINTS?|STORY|STORIES)"
GOAL_LINE = re.compile(r"^\s*" + LABELS + r"\s*:\s*(.+)$", re.I | re.M)
INLINE_LABEL = re.compile(r"\s+(?=" + LABELS + r"\s*:)")   # 'GOAL: x. OFFER: y' on one line is two goals


def content(text):
    return {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
            for w in core.words(text) if w not in STOP and len(w) > 1}


def _clip(s, n=90):
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def goals(brief):
    """The brief's goal-like lines (GOAL/ASK/OFFER/PROOF/...) as (label, text), split on ';' so one line can carry several points."""
    out = []
    for m in GOAL_LINE.finditer(INLINE_LABEL.sub("\n", brief or "")):
        for part in re.split(r";\s+", m.group(2)):
            if len(content(part)) >= 2:
                out.append((m.group(1).upper(), part.strip()))
    return out


def goal_ref(goal, n=6):
    """A short pointer into the brief ('OFFER: pilot $2,400 for 2 weeks…'): the warm model already holds the brief, so the
    state names the goal instead of sending the brief again."""
    label, t = goal
    w = t.split()
    return f"{label.lower()} \"{' '.join(w[:n])}{'…' if len(w) > n else ''}\""


def reduce(transcript, cards=None, brief=""):
    tr = [l for l in (transcript or []) if (l.get("text") or "").strip()]
    me_words, said, answered, open_q, objections, commitments = set(), [], [], [], [], []
    for i, l in enumerate(tr):
        sp, t = l.get("speaker"), l["text"].strip()
        if sp == "ME":
            me_words |= content(t)
            if len(core.words(t)) >= ANSWER_WORDS:
                said.append(t)
            continue
        if sp != "THEM":
            continue
        kind = core.trigger_kind(t, bool(l.get("final", True)))
        if kind == "objection":
            objections.append(t)
        elif kind == "question":
            later_me = [x for x in tr[i + 1:] if x.get("speaker") == "ME" and len(core.words(x.get("text"))) >= ANSWER_WORDS]
            (answered if later_me else open_q).append(t)
        if COMMIT.search(t) and not kind:
            commitments.append(t)
    done, left = [], []
    for g in goals(brief):
        c = content(g[1])
        (done if c and len(c & me_words) / len(c) >= 0.5 else left).append(goal_ref(g))
    recent = tr[-6:]
    if len(tr) <= 3:
        phase = "opening"
    elif any(CLOSING.search(l["text"]) for l in recent):
        phase = "closing"
    elif any(l.get("speaker") == "THEM" and l["text"].strip() in objections for l in recent):
        phase = "objection"
    else:
        phase = "discovery"
    return {"phase": phase, "said_by_me": said[-SAID_KEEP:], "answered": answered[-4:], "open": open_q[-3:],
            "objections": objections[-3:], "commitments": commitments[-3:], "goals_done": done, "goals_left": left,
            "cards": len(cards or []), "lines": len(tr)}


def text(state, max_chars=MAX_CHARS):
    """The state as labelled lines for the card prompt, longest sections clipped first; '' for an empty call."""
    if not state or not state.get("lines"):
        return ""
    rows = [f"phase: {state['phase']} ({state['lines']} lines, {state['cards']} cards so far)"]

    def sec(label, items, n=90):
        if items:
            rows.append(f"{label}: " + " | ".join(_clip(x, n) for x in items))
    sec("Tyler already said", state["said_by_me"], 80)
    sec("they asked, already answered", state["answered"], 60)
    sec("they asked, still open", state["open"])
    sec("their objections", state["objections"])
    sec("they committed to", state["commitments"])
    sec("brief goals covered", state["goals_done"], 60)
    sec("brief goals still to cover", state["goals_left"], 70)
    out = "\n".join(rows)
    while len(out) > max_chars and len(rows) > 1:   # drop the oldest detail, keep phase + open items
        longest = max(range(1, len(rows)), key=lambda i: len(rows[i]))
        rows[longest] = rows[longest][: max(40, len(rows[longest]) // 2)].rstrip() + "…"
        out = "\n".join(rows)
        if all(len(r) <= 41 for r in rows[1:]):
            break
    return out[:max_chars]
