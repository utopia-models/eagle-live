#!/usr/bin/env python3
"""thoth_copilot.py: Eagle Live's live-call answer engine on Kimi (flat subscription, zero Claude, zero metered API keys).

- Engine: one warm `kimi acp` stdio process (KIMI_CODE_HOME=~/.kimi-code-copilot, zero tools, short SYSTEM.md).
  The call's compact brief is primed once per call; each question sends only the last 6 lines + top-k BM25 chunks + screen OCR.
- Screen eyes: polls the laptop's existing listener GET /frame (127.0.0.1:18765) every 1.5 s, diffs a 96x54 gray grid locally,
  runs local `tesseract` OCR on Ra when the screen changes, feeds the latest screen text into cards, and posts NEW on-screen
  interview/coding questions as THEM lines so they get answer cards too.
- Triggers ONLY on questions (core via producer.pending_questions): never on a timer, never on monologues.

Prior art (copied from the fleet repo, spec 003): inbound/calls/producer/calls_producer.py (state polling, BM25, card parsing) | https://www.kimi.com/code/docs/en/kimi-code-cli/reference/kimi-acp.html | copy
"""
from __future__ import annotations

import asyncio
import base64
import difflib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import producer as cp  # noqa: E402
import core  # noqa: E402
import rounds  # noqa: E402
import private_profile as profile  # noqa: E402

# Spec 005 (call speed): per-question stamps + the streamed first bullet. callstamps.py lives in the eagle-live repo (server/); without it
# the copilot runs as before (no stamps, one full card).
try:
    sys.path.insert(0, os.environ.get("EAGLE_LIVE_SERVER_DIR", str(HERE.parent / "server")))
    import callstamps  # noqa: E402
except Exception:  # pragma: no cover
    callstamps = None

KIMI_BIN = os.environ.get("THOTH_KIMI_BIN", os.path.expanduser("~/.npm-global/bin/kimi"))
KIMI_HOME = os.environ.get("THOTH_COPILOT_HOME", os.path.expanduser("~/.kimi-code-copilot"))
KIMI_WORK = os.environ.get("THOTH_COPILOT_WORK", os.path.expanduser("~/work/copilot-work"))
KIMI_MODEL = os.environ.get("THOTH_COPILOT_MODEL", "kimi-code/kimi-for-coding-highspeed")
FRAME_URL = os.environ.get("THOTH_SCREEN_FRAME_URL", "http://127.0.0.1:18765/frame")
POLL_S = float(os.environ.get("THOTH_SCREEN_POLL_S", "1.5"))
OCR_MIN_INTERVAL = float(os.environ.get("THOTH_SCREEN_OCR_MIN_S", "2.5"))
CHANGE_PCT = float(os.environ.get("THOTH_SCREEN_CHANGE_PCT", "1.5"))
CARD_GAP = float(os.environ.get("CALLS_CARD_GAP", "1.2"))
SCREEN_ON = os.environ.get("THOTH_SCREEN_WATCH", "1") != "0"

QUESTION_START = re.compile(
    r"^(?:tell me about|walk me through|describe (?:a time|how|your)|write (?:a|an|the) |implement |how would you|"
    r"how do you|why (?:do|did|are|would)|what (?:is|are|was|were|would)|can you (?:explain|write|implement|solve)|"
    r"given (?:an?|the)|design (?:a|an|the))\b", re.I)
NOISE_LINE = re.compile(r"^(continue|continue to atlas|start mock|drill|back|settings|help|privacy|terms|calendar|calls|prep|prompter|session)$", re.I)
SHELL_PROMPT = re.compile(r"^(?:[>$❯#]|>>|ps\b|kimi\b|bash\b|zsh\b|python\b|claude\b|architect\b|thoth\b)\s*", re.I)


def log(**kw):
    cp.log(**kw)


def clean_ocr_lines(raw: str) -> list[str]:
    out = []
    for l in (raw or "").splitlines():
        l = re.sub(r"\s+", " ", l).strip()
        if len(l) < 4 or NOISE_LINE.match(l):
            continue
        letters = sum(c.isalpha() for c in l)
        if letters < max(3, len(l) * 0.45):
            continue
        out.append(l[:220])
    return out


def find_screen_question(lines: list[str], already: set[str]) -> str | None:
    """The longest new line on screen that reads as an interview/coding question (never a button or a short label)."""
    best = None
    for l in lines:
        key = l.lower()
        if key in already or len(l) < 18 or SHELL_PROMPT.match(l):
            continue
        if (l.endswith("?") and len(l.split()) >= 5) or QUESTION_START.match(l):
            if best is None or len(l) > len(best):
                best = l
    return best


PREP_PACK = Path(os.environ.get("THOTH_PREP_PACK", os.path.expanduser("~/.local/state/calls/prep_pack.json")))

def employer_rules() -> str:
    """The hard rules for every card: private text from the profile file (private_profile.py), never in this repo."""
    return profile.get("employer_safe_rules")


def pack_brief(path: Path | None = None) -> str:
    """Compact brief from the stamped Eagle Live prep pack (questions + spoken answers + rules), never the legacy raw-markdown dump."""
    path = path or PREP_PACK
    try:
        d = json.loads(path.read_text())
    except (OSError, ValueError):
        return ""
    iv = d.get("interview") or {}
    lines = [employer_rules(), f"ROLE: {iv.get('role', '')}", f"FORMAT: {iv.get('format', '')}", f"RULES: {iv.get('rules', '')}"]
    for q in d.get("questions") or []:
        qt, a = q.get("q") or q.get("question") or "", q.get("a") or q.get("answer_star_60_90s") or ""
        if qt and a:
            lines.append(f"Q: {qt}\nA: {a}")
    for x in d.get("ask_them") or []:
        lines.append("ASK THEM: " + (x.get("q") if isinstance(x, dict) else str(x)))
    return "\n\n".join(lines)[:9000]


def compact_brief(st: dict) -> str:
    """The stamped prep pack first, then a hand-set live brief, then the interview brief."""
    pb = pack_brief()
    if pb:
        return pb
    live = (st.get("brief") or "").strip()
    if live:
        return live[:6000]
    it = cp.interview_text()
    return it[:6000] if it else cp.profile_text()[:4000]



RESOURCE_KIT_DIR = Path(os.environ.get("THOTH_RESOURCE_KIT", "/srv/resource-kit/interview"))
META_ME = re.compile(
    r"\b(?:feedback (?:for|on|to)|your end of turn|you (?:interrupted|cut me off)|"
    r"go and get (?:some )?(?:coffee|water)|get (?:some )?(?:coffee|water)|"
    r"repeat (?:that|the) question|re-?ask|didn'?t come through|not all of it came through)\b", re.I)
ACK_ONLY = re.compile(
    r"^(?:understood|thank you|thanks|please go ahead|take a moment|okay|got it|sure|of course)"
    r"[.! ]*(?:take a moment.*|please go ahead.*|let me know.*|we'?d now like.*)?$", re.I)


def load_resource_kit():
    """Index the curated resource-kit interview playbooks (scoring criteria, timed beats, templates, anti-patterns).
    Generic corpus/*.jsonl sample answers are deliberately excluded so no fake example employer ever leaks in."""
    chunks = []
    for f in sorted(RESOURCE_KIT_DIR.glob("interview-*.yaml")):
        try:
            d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError):
            continue
        parts = [f"PLAYBOOK: {d.get('title', f.stem)}"]
        if d.get("question_variants"):
            parts.append("VARIANTS: " + " | ".join(str(x) for x in d["question_variants"][:6]))
        if d.get("what_interviewer_scores"):
            parts.append("SCORED ON: " + str(d["what_interviewer_scores"]))
        if d.get("structure"):
            beats = "; ".join(f"{b.get('step')} ({b.get('seconds', '?')}s): {b.get('say')}" for b in d["structure"] if isinstance(b, dict))
            parts.append("TIMED BEATS: " + beats)
        if d.get("template"):
            parts.append("TEMPLATE: " + str(d["template"]))
        if d.get("anti_patterns"):
            parts.append("AVOID: " + " | ".join(str(x) for x in d["anti_patterns"][:4]))
        text = "\n".join(parts)[:3200]
        vtext = " ".join([str(d.get("title", ""))] + [str(x) for x in (d.get("question_variants") or [])])
        chunks.append({"tag": f"resource-kit:{d.get('id', f.stem)}", "text": text, "_v": (vtext + " ") * 3})
    return chunks, core.BM25([c["_v"] for c in chunks]), core.BM25([c["text"] for c in chunks])


def retrieve_rk(rk, query, k=2):
    chunks, vbm, fbm = rk
    vs, fs = vbm.scores(query), fbm.scores(query)
    order = sorted(range(len(chunks)), key=lambda i: -(vs[i] * 2.0 + fs[i] * 0.3))
    return [chunks[i] for i in order[:k] if (vs[i] * 2.0 + fs[i] * 0.3) > 0.5]


CARD_WORD_CAP = 60


def cap_say(say: str, cap: int = CARD_WORD_CAP) -> str:
    """Keep a card speakable on camera: <=cap words, cut at a sentence boundary when possible."""
    words = (say or "").split()
    if len(words) <= cap:
        return say
    cut = " ".join(words[:cap])
    for sep in (". ", "! ", "? ", "; ", ", "):
        pos = cut.rfind(sep)
        if pos >= int(cap * 2.2):
            return cut[: pos + (1 if sep != ", " else 0)].rstrip(" ,;:")
    return cut.rstrip(" ,;:") + "…"


def _norm_words(t):
    return set(re.findall(r"[a-z0-9]+", (t or "").lower()))


def is_duplicate_text(cand, existing_texts, thresh=0.55):
    """OCR-jitter-tolerant match against recent transcript lines (tesseract misreads 1-2 chars per frame)."""
    cw = _norm_words(cand)
    cflat = re.sub(r"\W+", "", (cand or "").lower())
    for et in existing_texts:
        ew = _norm_words(et)
        if len(cw) >= 4 and len(ew) >= 4 and len(cw & ew) / min(len(cw), len(ew)) >= thresh:
            return True
        eflat = re.sub(r"\W+", "", (et or "").lower())
        if len(cflat) >= 25 and (cflat in eflat or eflat in cflat):
            return True
        if len(cflat) >= 20 and len(eflat) >= 20 and difflib.SequenceMatcher(None, cflat, eflat).ratio() >= 0.62:
            return True
    return False

class KimiACP:
    """One persistent `kimi acp` process speaking JSON-RPC over stdio -> ~2 s per answer card on the flat Kimi subscription."""

    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.session_id: str | None = None
        self.next_id = 1
        self.brief_key: str | None = None
        self.lock = asyncio.Lock()

    def _send(self, obj: dict):
        self.proc.stdin.write((json.dumps(obj) + "\n").encode())
        self.proc.stdin.flush()

    def _read_msg(self, timeout: float) -> dict:
        fd = self.proc.stdout.fileno()
        import select
        r, _, _ = select.select([fd], [], [], timeout)
        if not r:
            raise TimeoutError("kimi acp read timeout")
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("kimi acp exited")
        return json.loads(line)

    def _call(self, method: str, params: dict, timeout: float = 30, on_chunk=None) -> tuple[dict, str]:
        rid = self.next_id
        self.next_id += 1
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        chunks = []
        deadline = time.monotonic() + timeout
        while True:
            m = self._read_msg(max(0.1, deadline - time.monotonic()))
            if m.get("method") == "session/update":
                u = (m.get("params") or {}).get("update") or {}
                if u.get("sessionUpdate") == "agent_message_chunk":
                    c = u.get("content") or {}
                    if c.get("type") == "text":
                        chunks.append(c.get("text") or "")
                        if on_chunk:
                            try:
                                on_chunk("".join(chunks))
                            except Exception:
                                pass
            if m.get("id") == rid:
                if "error" in m:
                    raise RuntimeError(f"kimi acp {method}: {str(m['error'])[:200]}")
                return m.get("result") or {}, "".join(chunks)

    def is_warm(self, brief: str) -> bool:
        return (self.proc is not None and self.proc.poll() is None and bool(self.session_id)
                and self.brief_key == "%08x" % __import__("zlib").crc32(brief.encode()))

    async def ensure(self, brief: str):
        async with self.lock:
            key = "%08x" % __import__("zlib").crc32(brief.encode())
            if self.proc is not None and self.proc.poll() is None and self.session_id and self.brief_key == key:
                return
            await self._stop()
            t_warm = time.time()
            env = {**os.environ, "KIMI_CODE_HOME": KIMI_HOME, "PATH": os.path.expanduser("~/.npm-global/bin") + ":" + os.environ.get("PATH", "")}
            Path(KIMI_WORK).mkdir(parents=True, exist_ok=True)
            self.proc = subprocess.Popen(
                [KIMI_BIN, "acp"], cwd=KIMI_WORK, env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
            await asyncio.to_thread(self._call, "initialize", {"protocolVersion": 1, "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}}}, 30)
            res, _ = await asyncio.to_thread(self._call, "session/new", {"cwd": KIMI_WORK, "mcpServers": []}, 30)
            if brief:
                prime = ("CALL BRIEF (reference for every answer in this call; use only these facts and the candidate facts, "
                         "never invent numbers or employers):\n" + brief + "\n\nReply with ONLY compact JSON {\"asked\":\"primed\",\"say\":\"ready\",\"next\":\"ready\"}.")
                await asyncio.to_thread(self._call, "session/prompt", {"sessionId": res["sessionId"], "prompt": [{"type": "text", "text": prime}]}, 45)
            self.session_id, self.brief_key = res["sessionId"], key   # warm only once primed
            log(ev="kimi_acp_up", pid=self.proc.pid, session=self.session_id, brief_chars=len(brief), warm_s=round(time.time() - t_warm, 2))

    async def ask(self, prompt: str, timeout: float = 30, on_chunk=None) -> str:
        async with self.lock:
            _, text = await asyncio.to_thread(self._call, "session/prompt", {"sessionId": self.session_id, "prompt": [{"type": "text", "text": prompt}]}, timeout, on_chunk)
            return text

    async def _stop(self):
        p, self.proc, self.session_id = self.proc, None, None
        if p is not None and p.poll() is None:
            p.kill()
            try:
                p.wait(timeout=2)
            except Exception:
                pass


class ScreenWatcher:
    """Local frame diff + tesseract OCR on Ra: zero model tokens to watch the user's screen."""

    def __init__(self):
        self.text = ""
        self.raw = ""   # unfiltered OCR (shell lines, code) for the hands-on rounds (rounds.py)
        self.ts = 0.0
        self.seq = 0
        self._ref: np.ndarray | None = None
        self._last_ocr = 0.0
        self._seen_q: set[str] = set()
        self._errors = 0

    @staticmethod
    def _grid(jpeg: bytes) -> np.ndarray:
        im = Image.open(io.BytesIO(jpeg)).convert("L").resize((96, 54), Image.BILINEAR)
        return np.asarray(im, dtype=np.int16)

    @staticmethod
    def _ocr(jpeg: bytes) -> tuple[list[str], str]:
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
            f.write(jpeg)
            name = f.name
        try:
            r = subprocess.run(["tesseract", name, "stdout", "--psm", "3"], capture_output=True, text=True, timeout=6)
            raw = "\n".join(l.rstrip() for l in r.stdout.splitlines() if l.strip())
            return clean_ocr_lines(r.stdout), raw
        except Exception:
            return [], ""
        finally:
            try:
                os.unlink(name)
            except OSError:
                pass

    async def run(self):
        while True:
            try:
                raw = await asyncio.to_thread(lambda: urllib.request.urlopen(FRAME_URL, timeout=4).read())
                jpeg = base64.b64decode(json.loads(raw)["jpeg"])
                g = self._grid(jpeg)
                pct = 100.0 if self._ref is None else float((np.abs(g - self._ref) > 16).mean() * 100)
                now = time.time()
                if pct >= CHANGE_PCT and now - self._last_ocr >= OCR_MIN_INTERVAL:
                    self._last_ocr = now
                    lines, raw = await asyncio.to_thread(self._ocr, jpeg)
                    self.text = "\n".join(lines)[-1800:]
                    self.raw = raw[-2400:]
                    self.ts = now
                    self.seq += 1
                    self._errors = 0
                elif self._ref is None:
                    self._ref = g
                self._ref = g
            except Exception as e:
                self._errors += 1
                log(ev="screen_error", err=f"{type(e).__name__}: {e}"[:160])
            await asyncio.sleep(min(12.0, POLL_S * (2 ** min(self._errors, 3))) if self._errors else POLL_S)


async def round_card(kimi: KimiACP, due: tuple[str, str]) -> float | None:
    """One hands-on round card (terminal: next command; coding: approach or code check) from a settled screen change."""
    kind, prompt = due
    t0 = time.time()
    try:
        raw = await kimi.ask(employer_rules() + "\n\n" + prompt, timeout=30)
    except Exception as e:
        log(ev="kimi_error", err=str(e)[:200], where="round_card")
        await kimi._stop()
        return None
    card = cp.parse_card(raw)
    if not card:
        log(ev="card_unparsed", raw=raw[:240], where="round_card")
        return None
    card["say"] = cap_say(card["say"])
    card.update(kind=kind, source="kimi-acp+screen:" + kind, ms={"answer": int((time.time() - t0) * 1000), "engine": "kimi-acp"})
    await cp.apost("/calls/card", card)
    log(ev="card", engine="kimi-acp", kind=kind, s=round(time.time() - t0, 2), asked=card.get("asked", "")[:100])
    return time.time()


async def copilot_loop():
    kimi = KimiACP()
    watcher = ScreenWatcher()
    coach = rounds.RoundCoach()
    tasks = [asyncio.create_task(watcher.run())] if SCREEN_ON else []
    answered, recent = set(), []
    answered_ids = set()
    last_card_t, seen = 0.0, 0.0
    warm_task = None
    started_at = time.time()
    rk = await asyncio.to_thread(load_resource_kit)
    log(ev="rk_loaded", n=len(rk[0]))
    try:
        while True:
            try:
                st = await asyncio.to_thread(cp.wait_state, seen, 1.0)
                seen = st.get("updated_at") or seen
            except Exception as e:
                log(ev="state_error", err=str(e)[:160])
                await asyncio.sleep(1)
                continue
            if not st.get("active"):
                answered.clear()
                answered_ids.clear()
                coach.reset()
                continue
            if warm_task and warm_task.done() and warm_task.exception():
                log(ev="kimi_start_error", err=str(warm_task.exception())[:200])
                warm_task = None
                await asyncio.sleep(2)
                continue
            if not kimi.is_warm(compact_brief(st)):   # warm Kimi at /calls/start, not on the first THEM line (UTO-24264: 28 s -> ~3 s)
                if not warm_task or warm_task.done():
                    warm_task = asyncio.create_task(kimi.ensure(compact_brief(st)))
                continue
            if st.get("mode") == "listen":
                continue
            tr = st.get("transcript") or []
            if not tr:
                answered.clear()
            todo = [ln for ln in cp.pending_questions(tr, answered)
                    if ln.get("id") not in answered_ids and ln.get("final")]
            stale = [ln for ln in todo if float(ln.get("t") or 0) < started_at - 45]
            if stale:
                for ln in stale:
                    answered.add((ln.get("id"), ln.get("text")))
                    answered_ids.add(ln.get("id"))
                log(ev="startup_skip_stale", n=len(stale))
                todo = [ln for ln in todo if ln not in stale]
            if not todo:
                if SCREEN_ON and watcher.raw and time.time() - watcher.ts < 120:
                    due = coach.next_prompt(watcher.raw)
                    if due:
                        last_card_t = await round_card(kimi, due) or last_card_t
                continue
            brief = compact_brief(st)
            try:
                await kimi.ensure(brief)
            except Exception as e:
                log(ev="kimi_start_error", err=str(e)[:200])
                await asyncio.sleep(2)
                continue
            if len(todo) > 1:
                for old_ln in todo[:-1]:
                    answered.add((old_ln.get("id"), old_ln.get("text")))
                    answered_ids.add(old_ln.get("id"))
                log(ev="superseded_chunks", n=len(todo) - 1)
            line = todo[-1]
            if True:
                key = (line.get("id"), line.get("text"))
                if cp.is_repeat(line.get("text"), recent):
                    answered.add(key)
                    answered_ids.add(line.get("id"))
                    continue
                idx = next((i for i in range(len(tr) - 1, -1, -1) if tr[i].get("id") == line.get("id")), len(tr) - 1)
                prior = tr[max(0, idx - 6):idx]
                recent_me = [l for l in prior if l.get("speaker") == "ME"]
                last_me_t = max((float(l.get("t") or 0) for l in recent_me), default=0.0)
                is_followup = bool(recent_me) and 0 <= float(line.get("t") or time.time()) - last_me_t < 20
                meta_recent = any(META_ME.search(l.get("text") or "") for l in prior[-4:] if l.get("speaker") == "ME")
                if meta_recent and ACK_ONLY.match((line.get("text") or "").strip()):
                    answered.add(key)
                    answered_ids.add(line.get("id"))
                    log(ev="meta_ack_skip", line=line.get("id"))
                    await cp.apost("/calls/card", {
                        "asked": "interviewer acknowledgment", "say": "Thank you — I'm ready when you are.",
                        "next": "Say 'I'm ready for the next question' when you want to continue.",
                        "kind": "meta", "source": "rule:meta-ack", "confidence": "high"})
                    continue
                gap = CARD_GAP - (time.time() - last_card_t)
                if gap > 0:
                    await asyncio.sleep(gap)
                t0 = time.time()
                stamps = callstamps.Stamps(copilot_request=t0) if callstamps else None
                if stamps and line.get("final_t"):
                    stamps.data["stt_final"] = float(line["final_t"])
                if stamps and line.get("speech_end"):
                    stamps.data["speech_end"] = float(line["speech_end"])
                notes, _ = cp.pack_notes(st, line)
                prompt = employer_rules() + "\n\n" + cp.card_prompt(st, line, with_context=False, notes=notes)
                them_ctx = " ".join(l.get("text") or "" for l in tr[max(0, idx - 3):idx] if l.get("speaker") == "THEM")
                rk_hits = retrieve_rk(rk, (line.get("text") or "") + " " + them_ctx, k=2)
                if rk_hits:
                    prompt += ("\n\nRESOURCE KIT PLAYBOOK (follow its scoring criteria and timed beats; fill ONLY with the user's real "
                               "history from the brief — never copy example companies or invent metrics):\n" + core.chunks_text(rk_hits)[:2200])
                if is_followup:
                    prompt += ("\n\nFOLLOW-UP INTERRUPTION: the user was mid-answer when the interviewer asked this narrower follow-up. "
                               "Answer ONLY this specific sub-question first in 2-3 short spoken sentences (under 55 words for 'say'); "
                               "no re-introduction, no repeating the earlier setup.")
                if meta_recent:
                    prompt += ("\n\nMETA CONTEXT: the user just addressed the interview itself (feedback, a pause, or audio). "
                               "If the latest THEM line asks a real domain question, answer it directly; otherwise give a 1-sentence "
                               "professional acknowledgment and bridge back.")
                if coach.round and watcher.raw:
                    prompt += (f"\n\nHANDS-ON {coach.round.upper()} ROUND: the user's screen is PRIMARY context; the question is about "
                               f"what is on it. Put the exact command or code line to use in 'next'.\nSCREEN (local OCR):\n{watcher.raw[-1500:]}")
                elif watcher.text and time.time() - watcher.ts < 20:
                    prompt += f"\n\nON THE USER'S SCREEN RIGHT NOW (local OCR, SECONDARY context only — the THEM spoken-audio lines are what the interviewer actually just asked; use screen text only when the question refers to code/text on screen):\n{watcher.text}"
                loop = asyncio.get_running_loop()
                early = {"fut": None}

                def on_chunk(text):   # runs in the ACP reader thread: first token stamp, then the first bullet goes out at once
                    if not stamps:
                        return
                    stamps.mark("first_token")
                    if early["fut"] is None:
                        fb = callstamps.first_bullet(text)
                        if fb:
                            stamps.mark("first_bullet_sent")
                            part = {"asked": fb[0] or "…", "say": fb[1], "next": "", "kind": ("followup" if is_followup else cp.trigger_kind(line.get("text")) or "point"),
                                    "line_id": line.get("id"), "partial": True, "source": "kimi-acp", "stamps": dict(stamps.data)}
                            if is_followup:
                                prev_open = [c for c in (st.get("cards") or []) if not c.get("used") and not c.get("superseded")]
                                if prev_open:
                                    part["supersedes"] = prev_open[-1]["id"]
                            early["fut"] = asyncio.run_coroutine_threadsafe(cp.apost("/calls/card", part), loop)
                try:
                    if stamps:
                        stamps.mark("prompt_sent")
                    raw = await kimi.ask(prompt, timeout=30, on_chunk=on_chunk)
                except Exception as e:
                    log(ev="kimi_error", err=str(e)[:200])
                    await kimi._stop()
                    break
                try:
                    st_now = await asyncio.to_thread(cp.get_state)
                    newer = [l for l in (st_now.get("transcript") or [])
                             if l.get("speaker") == "THEM" and (l.get("id") or 0) > (line.get("id") or 0)
                             and cp.trigger_kind(l.get("text") or "", bool(l.get("final")))]
                    if newer:
                        answered.add(key)
                        answered_ids.add(line.get("id"))
                        log(ev="card_superseded", line=line.get("id"), by=newer[-1].get("id"))
                        break
                except Exception:
                    pass
                card = cp.parse_card(raw)
                if not card:
                    log(ev="card_unparsed", raw=raw[:240])
                    answered.add(key)
                    answered_ids.add(line.get("id"))
                    continue
                card = cp.fix_say(card)
                card["say"] = cap_say(card["say"])
                card["kind"] = ("followup" if is_followup else cp.trigger_kind(line.get("text")) or "point")
                card["line_id"] = line.get("id")
                if is_followup:
                    prev_open = [c for c in (st.get("cards") or []) if not c.get("used") and not c.get("superseded")]
                    if prev_open:
                        card["supersedes"] = prev_open[-1]["id"]
                card["source"] = "kimi-acp" + ("+screen" if watcher.text else "")
                card["ms"] = {"answer": int((time.time() - t0) * 1000), "engine": "kimi-acp"}
                if stamps:
                    stamps.mark("full_sent")
                    card["stamps"] = dict(stamps.data)
                    if early["fut"] is not None:   # the first bullet is already on screen: complete that card in place
                        try:
                            part = await asyncio.wrap_future(early["fut"])
                            if isinstance(part, dict) and isinstance(part.get("id"), int):
                                card["update"] = part["id"]
                                card.pop("supersedes", None)
                        except Exception as e:
                            log(ev="partial_card_error", err=str(e)[:160])
                answered.add(key)
                answered_ids.add(line.get("id"))
                recent.append((time.time(), cp.content_words(line.get("text"))))
                recent = recent[-30:]
                await cp.apost("/calls/card", card)
                last_card_t = time.time()
                log(ev="card", engine="kimi-acp", s=round(time.time() - t0, 2), line=line.get("id"), asked=card.get("asked", "")[:100])
    finally:
        for t in tasks:
            t.cancel()
        await kimi._stop()


if __name__ == "__main__":
    try:
        asyncio.run(copilot_loop())
    except KeyboardInterrupt:
        pass
