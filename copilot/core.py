"""copilot_core.py: the pure parts of the Calls Copilot (UTO-14019): the question gate, own-voice check, BM25 retriever,
the context pack reader and the stage-timing math. No network, no model, no clock: every function is testable offline.

Gate (design C4): a THEM line gets a card only when it is a question or an objection, has >= 4 words, is not a backchannel, and
is not Tyler's own voice mis-scored as THEM (its words are, nearly all, a recent ME line). A non-question never gets a card;
the old "every 10 s during a monologue" path is gone (the 12-11 rant produced cards for lines that asked nothing).
Retriever (C5): local BM25 over the pack chunks, no dependency, well under 50 ms for a pack of a few hundred chunks.
"""
import json, math, os, re

WORD = re.compile(r"[a-z0-9']+")
FILLER = {"so", "okay", "ok", "and", "well", "great", "alright", "all", "right", "now", "then", "yeah", "yes", "um", "uh", "hey", "hi",
          "hello", "thanks", "thank", "you", "tyler", "just", "actually", "also", "but", "like", "sure", "cool", "nice", "good", "perfect"}
INTERROG = {"what", "what's", "whats", "how", "how's", "why", "who", "who's", "where", "when", "which", "whose"}
# a question phrase that is one wherever it sits in a sentence (no punctuation from the call STT)
PHRASES = re.compile(r"\b(tell me|walk me|talk me|take me through|describe|explain|can you|could you|would you|will you|do you|did you|"
                     r"have you|are you|were you|is there|is it|give me an example|i'?m curious|i was wondering|wondering (if|whether)|"
                     r"what('?s| is| are| was| were| do| does| did| would| about)|how (do|does|did|would|many|much|long|often|old)|"
                     r"why (do|does|did|would|are|is)|when (do|does|did|can|could|would|are|is)|where (do|does|did|are|is)|"
                     r"who (is|are|was|were|will|would|do|does))\b", re.I)
BACKCHANNEL = re.compile(r"^(okay|ok|yeah|yes|right|sure|got it|sounds good|great|cool|nice|perfect|mm+ ?hm+|uh huh|i see|makes sense|"
                         r"of course|absolutely|exactly|alright|thanks|thank you)\b[\s,.!]*$", re.I)


def words(text):
    return WORD.findall((text or "").lower())


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if s.strip()]


def _lead(sentence):
    """The first three words after the filler lead-ins ('okay great so what is ...' -> what is ...)."""
    w = words(sentence)
    i = 0
    while i < len(w) and w[i] in FILLER:
        i += 1
    return w[i:i + 3]


def _sentence_is_question(s):
    if s.rstrip().endswith("?"):
        return True
    lead = _lead(s)
    if lead and lead[0] in INTERROG:
        return True
    # a phrase anywhere, but a bare interrogative word in the middle of a statement ("each one shows who quoted") does not count:
    # only the multi-word forms in PHRASES, found within the first 8 words of the sentence or after a lead-in
    w = " ".join(words(s)[:9])
    return bool(PHRASES.search(w)) and not _is_statement_about(s)


def _is_statement_about(s):
    # "what" / "how" forms inside a clause that starts as a statement: "that's what I do", "this is how it works"
    return bool(re.match(r"^\s*(that'?s|this is|it'?s|here'?s|which is|and that'?s|and this is)\b", s, re.I)) and not re.search(r"\b(can|could|would|do|did|tell|walk) (you|me)\b", s, re.I)


def is_question(text, final=True):
    """A THEM line that asks something (sentence by sentence). An interim (final=False) counts only when it is long enough
    to hold a complete question (>= 8 words) or already ends in '?'; the final line then confirms (the repeat check drops it)."""
    n = len(words(text))
    t = (text or "").strip()
    if not final and not (t.endswith("?") or n >= EARLY_WORDS):
        return False
    if t.endswith("?") and n >= 1 and final:
        return True
    return n >= 4 and any(_sentence_is_question(s) for s in _sentences(t))


EARLY_WORDS = int(os.environ.get("CALLS_EARLY_WORDS", "8"))
OBJECTS = re.compile(r"\b(too (expensive|much|high|pricey|slow|early|late)|expensive|over (our|the) budget|no budget|not sure (about|if|that)|"
                     r"(i'?m|we'?re|i am|we are) (concerned|worried|skeptical|not convinced)|concern(ed)? (is|about)|"
                     r"already (use|have|work with|using)|cheaper|why (should|would) (we|i)|(don'?t|do not) (think|see|need)|"
                     r"(doesn'?t|does not|won'?t|will not) (work|fit|scale)|not a (fit|priority|good time)|we tried|"
                     r"no time|bad timing|hard to justify|sounds risky|what'?s the catch)\b", re.I)


def trigger_kind(text, final=True):
    """'question' or 'objection' for a THEM line that deserves a card, else None. Lines under 4 words and backchannel get none
    (a bare 'Why?' is the one short line that still counts). An objection needs the final line."""
    t = (text or "").strip()
    n = len(words(t))
    if t.endswith("?") and n >= 1:
        return "question" if final else None if n < EARLY_WORDS else "question"
    if n < 4 or BACKCHANNEL.match(t):
        return None
    if is_question(t, final):
        return "question"
    if final and OBJECTS.search(t):
        return "objection"
    return None


def is_own_voice(text, recent_me, now, window=25.0, min_overlap=0.6):
    """A THEM line that repeats a recent ME line is Tyler's voice scored as THEM (speakerphone CAM++ mis-score): no card.
    recent_me: [(t, set_of_words)]; either order in time counts (the two streams land a second apart)."""
    w = set(words(text))
    if len(w) < 3:
        return False
    for t, other in recent_me:
        if abs(now - t) <= window and other and len(w & other) / min(len(w), len(other)) >= min_overlap:
            return True
    return False


# ---------------------------------------------------------------- BM25 (Okapi), no dependency
STOPS = set("a an the and or but so to of in on at for with about is are was were be been it its this that you your i we our me my do does "
            "did can could would will should have has had just like um uh okay ok yeah well really what how why who when where which".split())


def tokens(text):
    out = []
    for w in WORD.findall((text or "").lower()):
        if w in STOPS or len(w) < 2:
            continue
        out.append(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


class BM25:
    def __init__(self, docs, k1=1.5, b=0.75):
        self.docs = [tokens(d) for d in docs]
        self.k1, self.b = k1, b
        self.n = len(self.docs)
        self.avg = (sum(len(d) for d in self.docs) / self.n) if self.n else 0.0
        df = {}
        for d in self.docs:
            for t in set(d):
                df[t] = df.get(t, 0) + 1
        self.idf = {t: math.log(1 + (self.n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
        self.tf = []
        for d in self.docs:
            m = {}
            for t in d:
                m[t] = m.get(t, 0) + 1
            self.tf.append(m)

    def scores(self, query):
        q = tokens(query)
        out = []
        for i, m in enumerate(self.tf):
            ln = len(self.docs[i]) or 1
            s = 0.0
            for t in q:
                f = m.get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * ln / (self.avg or 1)))
            out.append(s)
        return out


def retrieve(chunks, query, k=4, bm=None):
    """Top-k chunks (score > 0) for the query, best first. `bm` may be a prebuilt BM25 over the chunk texts."""
    if not chunks:
        return []
    bm = bm or BM25([c.get("text", "") for c in chunks])
    sc = bm.scores(query)
    order = sorted(range(len(chunks)), key=lambda i: -sc[i])
    return [chunks[i] for i in order[:k] if sc[i] > 0]


def chunks_text(chunks):
    return "\n".join(f"[{c.get('tag', c.get('type', ''))}] {c.get('text', '')}" for c in chunks)


# ---------------------------------------------------------------- the pack
def pack_dirs():
    return [d for d in os.environ.get("CALLS_PACKS_DIR", os.path.expanduser("~/.local/state/calls/packs")).split(":") if d]


def slug(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(s))[:120]


def load_pack(event_id, dirs=None):
    """packs/<event>.json from the first directory that has it, or None. event_id may be 'cal:<id>' (the brief id)."""
    eid = str(event_id or "").split(":", 1)[-1]
    if not eid:
        return None
    for d in dirs or pack_dirs():
        try:
            return json.load(open(os.path.join(d, slug(eid) + ".json")))
        except (OSError, ValueError):
            continue
    return None


# ---------------------------------------------------------------- stage timings
def percentile(vals, p):
    s = sorted(vals)
    if not s:
        return None
    return s[min(len(s) - 1, max(0, int(math.ceil(p / 100.0 * len(s))) - 1))]


def timing_summary(rows, key="line_to_card"):
    """p50 / p90 / max of ms[key] over the card rows of calls.jsonl (rows are dicts with an 'ms' dict)."""
    v = [r["ms"][key] for r in rows if isinstance(r.get("ms"), dict) and isinstance(r["ms"].get(key), (int, float))]
    return {"n": len(v), "p50": percentile(v, 50), "p90": percentile(v, 90), "max": max(v) if v else None}
