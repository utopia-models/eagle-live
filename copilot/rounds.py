"""rounds.py: copilot cards for hands-on interview rounds, read off the user's screen (spec 008, Eagle Live work items).

- Terminal round (an SSH security exercise): when the terminal on screen shows new output and has settled, one card:
  asked = what the output shows, say = the line to say aloud, next = the next command to run.
- Coding round (a timed problem in an editor): when a new problem appears on screen, one card with the approach, the
  complexity and the edge cases; after that, when the code on screen changes and settles, a short review card.

Zero model tokens to watch: the round is detected from local OCR text; only a card costs one Kimi turn.
"""
from __future__ import annotations

import re
import time
import zlib

PROMPT_LINE = re.compile(r"(?:^|\s)(?:[\w.-]+@[\w.-]+:\S*\s*[$#]|[$#])\s+(\S.*)$")
TERMINAL_HINT = re.compile(r"[\w.-]+@[\w.-]+:|\bsudo\b|\bls -l|\bfind /|\bcat /etc|\bssh\b|drwx|-rwx|\broot\b", re.I)
CODING_HINT = re.compile(r"\bdef \w+\(|\bRun tests\b|\breturn\b|\bclass Solution\b|\btests? passed\b|\bExample \d\b|\bConstraints\b", re.I)

TERMINAL_SETTLE_S = 3.0
TERMINAL_GAP_S = 10.0
PROBLEM_SETTLE_S = 2.0
CODE_SETTLE_S = 20.0
CODE_GAP_S = 45.0


def detect_round(text: str) -> str | None:
    """'terminal', 'coding' or None from raw screen text: needs at least two hints, so one stray word never flips it."""
    t = text or ""
    term = len({m.group(0).lower() for m in TERMINAL_HINT.finditer(t)}) + 2 * len(commands(t))
    code = len({m.group(0).lower() for m in CODING_HINT.finditer(t)})
    if term >= 2 and term >= code:
        return "terminal"
    if code >= 2:
        return "coding"
    return None


def commands(text: str) -> list[str]:
    """The shell commands visible on screen, oldest first (the text after each prompt)."""
    out = []
    for line in (text or "").splitlines():
        m = PROMPT_LINE.search(line.strip())
        if m and len(m.group(1)) >= 2:
            out.append(m.group(1).strip()[:200])
    return out


def _fp(text: str) -> int:
    return zlib.crc32(re.sub(r"\W+", "", (text or "").lower()).encode())


TERMINAL_ASK = (
    "HANDS-ON TERMINAL ROUND. The user is SSHed into a server the interviewer prepared with planted security flaws, and is "
    "finding and fixing them while the interviewer watches. Below is the terminal on the user's screen (local OCR, may have "
    "small misreads), with the commands already run.\n\nTERMINAL:\n{screen}\n\nCOMMANDS RUN SO FAR: {cmds}\n\n"
    "Reply with ONLY compact JSON {{\"asked\":\"<what this output shows, under 15 words>\",\"say\":\"<one or two sentences the "
    "user says aloud now: what they found and why it matters, first person, under 40 words>\",\"next\":\"<the single next "
    "command to run, exact and copyable, then ' — ' and why in under 8 words>\",\"confidence\":\"high|medium|low\"}}. "
    "Pick the next command toward the flaws not yet found (SUID binaries, world-writable cron scripts, secrets in history "
    "or .env, weak sshd_config, services listening on 0.0.0.0, sudoers grants). Never repeat a command already run. "
    "If a flaw is confirmed, the next command is the fix."
)

CODING_ASK = (
    "TIMED CODING ROUND in Python. The problem is on the user's screen (local OCR, may have small misreads):\n\n{screen}\n\n"
    "Reply with ONLY compact JSON {{\"asked\":\"<the problem in under 12 words>\",\"say\":\"<what the user says aloud "
    "before coding: the approach in plain words and its time and space complexity, first person, under 50 words>\","
    "\"next\":\"<edge cases to test, comma separated, then the first line of code to write>\",\"confidence\":\"high|medium|low\"}}."
)

CODE_REVIEW_ASK = (
    "TIMED CODING ROUND in Python, the user is writing code. The screen now shows (local OCR):\n\n{screen}\n\n"
    "Reply with ONLY compact JSON {{\"asked\":\"code check\",\"say\":\"<one sentence the user says aloud about where the code "
    "is and its complexity, first person, under 30 words>\",\"next\":\"<the single most important bug or missing edge case "
    "and the exact fix, under 25 words; if the code looks right, the test to run next>\",\"confidence\":\"high|medium|low\"}}."
)


class RoundCoach:
    """Decides when a screen change in a hands-on round is worth a card, and builds that card's prompt."""

    def __init__(self):
        self.round: str | None = None
        self._pending: tuple[int, float] | None = None   # (fingerprint, first seen) of a change waiting to settle
        self._carded: set[int] = set()
        self._last_card = float("-inf")
        self._problem_fp: int | None = None

    def reset(self):
        self.__init__()

    def next_prompt(self, screen: str, now: float | None = None) -> tuple[str, str] | None:
        """(kind, prompt) when a card is due, else None. kind is 'terminal' or 'coding'."""
        now = time.time() if now is None else now
        rnd = detect_round(screen)
        if rnd and rnd != self.round:
            self.reset()
            self.round = rnd
        if not rnd or not (screen or "").strip():   # the screen left the round (back to the call view): no card on it, the round stays for when it returns
            return None
        if self.round == "terminal":
            key = _fp("\n".join(screen.splitlines()[-12:]))
            if not self._settled(key, now, TERMINAL_SETTLE_S) or now - self._last_card < TERMINAL_GAP_S:
                return None
            self._mark(key, now)
            cmds = " ; ".join(commands(screen)[-12:]) or "(none yet)"
            return "terminal", TERMINAL_ASK.format(screen=screen[-1500:], cmds=cmds)
        key = _fp(screen)
        first = self._problem_fp is None
        if not self._settled(key, now, PROBLEM_SETTLE_S if first else CODE_SETTLE_S):
            return None
        if first:
            self._problem_fp = key
            self._mark(key, now)
            return "coding", CODING_ASK.format(screen=screen[-1800:])
        if now - self._last_card < CODE_GAP_S:
            return None
        self._mark(key, now)
        return "coding", CODE_REVIEW_ASK.format(screen=screen[-1800:])

    def _settled(self, key: int, now: float, settle: float) -> bool:
        if key in self._carded:
            return False
        if not self._pending or self._pending[0] != key:
            self._pending = (key, now)
            return False
        return now - self._pending[1] >= settle

    def _mark(self, key: int, now: float):
        self._carded.add(key)
        self._last_card = now
        self._pending = None
