"""callstamps.py: per-question timing stamps for the live call copilot (spec 005), shared by the server and the copilot.

Stdlib only, so the copilot (a separate process) can import it from this repo's server/ directory.

Prior art: LiveKit Agents metrics (https://docs.livekit.io/agents/build/metrics/): per-turn `transcription_delay`,
`end_of_turn_delay`, LLM `ttft` and `e2e_latency`. We copy those names for the hops that exist here.

One question has these stamps (epoch seconds, `time.time()`), in hop order:
  speech_end        the interviewer stopped talking (STT worker, optional; absent -> stt_final is the start)
  stt_final         the server stored the THEM line as final (server stamps it)
  copilot_request   the copilot picked the question up and began the request
  prompt_sent       the prompt was written to Kimi
  first_token       Kimi's first answer token came back
  first_bullet_sent the first bullet of the answer was POSTed to the server (streamed card)
  card_posted       the server stored the first version of the card (server stamps it)
  card_drawn        the app acked the first version on screen (the first words are readable)
  full_sent         the complete card was POSTed (replaces the streamed one)
  full_drawn        the app acked the complete card on screen
"""
from __future__ import annotations

import time

STAMPS = ("speech_end", "stt_final", "copilot_request", "prompt_sent", "first_token", "first_bullet_sent",
          "card_posted", "card_drawn", "full_sent", "full_drawn")

# hop name -> (from stamp, to stamp). LiveKit names first, ours after.
HOPS = {
    "transcription_delay": ("speech_end", "stt_final"),         # LiveKit: speech end -> final transcript
    "end_of_turn_delay": ("stt_final", "copilot_request"),      # LiveKit: end of turn -> the agent starts its reply
    "llm_ttft": ("prompt_sent", "first_token"),                 # LiveKit: LLM time to first token
    "first_bullet_delay": ("first_token", "first_bullet_sent"),  # first token -> the first bullet is whole and sent
    "post_delay": ("first_bullet_sent", "card_posted"),         # copilot POST -> server stored it
    "draw_delay": ("card_posted", "card_drawn"),                # server stored -> the app drew it
    "e2e_first": ("speech_end", "card_drawn"),                  # LiveKit e2e_latency: question end -> first words on screen (Tyler: p95 under 2 s)
    "e2e_full": ("speech_end", "full_drawn"),                   # question end -> the full answer script on screen
}
# Without a speech_end (an STT worker that does not send it, or a replay) the e2e hops start at stt_final.
E2E_FALLBACK = "stt_final"
TARGET_E2E_FIRST_P95_S = 2.0


def now() -> float:
    return time.time()


class Stamps:
    """The copilot's stamps for one question: `mark(name)` once per name (the first call wins); `data` is what the card POST carries."""

    def __init__(self, **initial: float):
        self.data: dict[str, float] = {k: float(v) for k, v in initial.items() if k in STAMPS and v}

    def mark(self, name: str, t: float | None = None) -> float:
        if name not in STAMPS:
            raise ValueError(f"unknown stamp {name!r}")
        return self.data.setdefault(name, float(t) if t is not None else now())

    def has(self, name: str) -> bool:
        return name in self.data


def clean(d) -> dict[str, float]:
    """A stamps dict from an untrusted POST: known names, positive numbers only."""
    if not isinstance(d, dict):
        return {}
    return {k: float(v) for k, v in d.items() if k in STAMPS and isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0}


def hops(stamps: dict) -> dict[str, float]:
    """The hops (seconds) this question has stamps for. e2e hops fall back to stt_final when there is no speech_end."""
    out = {}
    for name, (a, b) in HOPS.items():
        if name.startswith("e2e") and a not in stamps and E2E_FALLBACK in stamps:
            a = E2E_FALLBACK
        if a in stamps and b in stamps and stamps[b] >= stamps[a]:
            out[name] = round(stamps[b] - stamps[a], 3)
    return out


def percentile(values: list[float], q: float) -> float | None:
    """Linear-interpolated percentile (q in 0..100), the numpy default; None for no values."""
    v = sorted(values)
    if not v:
        return None
    k = (len(v) - 1) * q / 100.0
    lo = int(k)
    hi = min(lo + 1, len(v) - 1)
    return round(v[lo] + (v[hi] - v[lo]) * (k - lo), 3)


def summarize(cards: list[dict]) -> dict:
    """p50/p95 per hop over the cards that carry stamps, plus the per-question rows and whether Tyler's target holds."""
    rows, per = [], {n: [] for n in HOPS}
    for c in cards:
        st = c.get("stamps") if isinstance(c, dict) else None
        if not st:
            continue
        h = hops(st)
        rows.append({"card": c.get("id"), "line_id": c.get("line_id"), "basis": "speech_end" if "speech_end" in st else "stt_final", **h})
        for k, v in h.items():
            per[k].append(v)
    hop_stats = {k: {"n": len(v), "p50": percentile(v, 50), "p95": percentile(v, 95), "max": round(max(v), 3)} for k, v in per.items() if v}
    first = hop_stats.get("e2e_first")
    return {"questions": len(rows), "hops": hop_stats, "rows": rows, "target_e2e_first_p95_s": TARGET_E2E_FIRST_P95_S,
            "target_met": None if not first else first["p95"] <= TARGET_E2E_FIRST_P95_S}


def line_text(summary: dict) -> str:
    """One readable line for the After-call panel."""
    f, full = summary["hops"].get("e2e_first"), summary["hops"].get("e2e_full")
    if not f:
        return ""
    s = f"First words on screen: p50 {f['p50']:.1f} s, p95 {f['p95']:.1f} s over {f['n']} questions"
    if full:
        s += f"; full answer p50 {full['p50']:.1f} s, p95 {full['p95']:.1f} s"
    return s


import json as _json
import re as _re

_ASKED = _re.compile(r'"asked"\s*:\s*"((?:[^"\\]|\\.)*)"')
_SAY = _re.compile(r'"say"\s*:\s*"((?:[^"\\]|\\.)*)')
_END = _re.compile(r"[.?!](?=\s|$)")


def _unjson(s: str) -> str:
    try:
        return _json.loads('"' + s + '"')
    except ValueError:
        return s.replace("\\n", " ").replace('\\"', '"')


def first_bullet(raw: str, min_words: int = 3) -> tuple[str, str] | None:
    """(asked, first bullet) from the Kimi answer streamed so far ({"asked":..,"say":..,"next":..}), once the first sentence of "say" is
    whole; None until then. The copilot POSTs this at once (a partial card) instead of waiting for the full card (spec 005, FR-002)."""
    m = _SAY.search(raw)
    if not m:
        return None
    say = _unjson(m.group(1).rstrip("\\"))
    e = _END.search(say)
    if not e:
        return None
    first = say[:e.end()].strip()
    if len(first.split()) < min_words:
        return None
    a = _ASKED.search(raw)
    return (_unjson(a.group(1)) if a else "", first)
