"""The Session tab's data (Tyler 12-11): ONE header line and a newest-first log, computed from the real stores, never a hand-written title.

  header  "B-20261211-1313 · 13:15-18:30 Cairo · 2 sent · 4 recorded · 9 PRs · 3 cards · next: Kyle 18:00"
  events  sends (the fleet ledger: matrix_sms_result ok rows and contact_outbound sent rows), takes recorded (the take hub's take.recorded
          events), PRs merged for this session (fleet-whatchanged, PRs that name a number the block carries), cards answered (bin/cards).
The window and the block id come from Eagle's block files (~/.claude/state/session.json + session.md, written by eagle-block).
Every source is a function that can fail on its own: a failed one is named in `errors`, the rest still render. GET /api/eagle-live/session -> "data".
EAGLE_LIVE_SESSION_DATA_CMD: when this server runs on a machine without those stores, the command that prints build()'s JSON from the one that has them.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shlex
import subprocess
import threading
import time
from pathlib import Path
from zoneinfo import ZoneInfo

CAIRO = ZoneInfo("Africa/Cairo")
STATE = Path(os.environ.get("EAGLE_STATE") or "/home/eagle/.claude/state")
LEDGER = os.environ.get("EAGLE_LIVE_LEDGER_DSN") or "dbname=fleet host=/var/run/postgresql"
TTL = {"ledger": 15, "prs": 120, "cards": 90, "next": 60}
_cache: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()


def _cached(key: str, fn):
    now = time.time()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < TTL[key.split(":")[0]]:
            return hit[1]
    val = fn()
    with _lock:
        _cache[key] = (now, val)
    return val


def _run(cmd: list[str], timeout: int = 25) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:200] or f"{cmd[0]} rc {r.returncode}")
    return r.stdout


def hm(t: float) -> str:
    return dt.datetime.fromtimestamp(t, CAIRO).strftime("%H:%M")


def _epoch(s: str) -> float:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


# ---- the block: id, window ----

def block() -> dict:
    """{"id", "start": epoch, "end_hm", "start_hm", "numbers": set of UTO/fleet numbers the block carries} from session.json + session.md."""
    j = {}
    try:
        j = json.loads((STATE / "session.json").read_text())
    except (OSError, ValueError):
        pass
    md = ""
    try:
        md = (STATE / "session.md").read_text()
    except OSError:
        pass
    m = re.search(r"SESSION (\d{1,2}:\d{2})-(\d{1,2}:\d{2}) Cairo", md)
    bid = j.get("block") or (re.search(r"^block: (B-\d{8}-\d{4})", md, re.M) or [None, ""])[1]
    start = _epoch(j["opened"]) if j.get("opened") else 0.0
    sec = re.search(r"## Open Feature and UTO numbers\n(.*?)\n## ", md, re.S)
    nums = set(re.findall(r"\b(\d{4,5})\b", (sec.group(1) if sec else "") + " " + " ".join(map(str, j.get("items") or []))))
    return {"id": bid or "", "start": start, "start_hm": m.group(1) if m else (hm(start) if start else ""), "end_hm": m.group(2) if m else "", "numbers": nums,
            "open": j.get("status") == "open"}


# ---- the live status strip: DOING NOW / NEXT / BLOCKED (Tyler 12-11 card) ----
# Eagle sets it on every action (POST /session/status, MCP set_session_status) -> $EAGLE_LIVE_DATA/session-status.json. When nothing was set in the
# last STATUS_FRESH seconds it is derived from Eagle's block file (session.md): NEXT = the open Tyler-present items, DOING = the first of them
# (else the newest open line that carries a number), BLOCKED = open lines that say blocked / held / waits. `source` says which one you are reading.

STATUS_FRESH = 600
STATUS_PATH = Path(os.environ.get("EAGLE_LIVE_SESSION_STATUS") or (Path(os.environ.get("EAGLE_LIVE_DATA") or Path.home() / ".eagle-live") / "session-status.json"))
UTO_URL = os.environ.get("EAGLE_LIVE_UTO_URL") or "http://100.127.249.81:3100/UTO/issues/UTO-{n}"   # Paperclip's issue page on Ra (tailnet)
PR_URL = os.environ.get("EAGLE_LIVE_PR_URL") or "https://github.com/utopia-models/fleet/pull/{n}"
_REF = re.compile(r"\b(?:UTO-(\d{3,6})|(?:PR ?#|fleet#|#)(\d{3,6}))\b")


def ref_of(text: str) -> dict:
    """{"ref": "UTO-14097" | "PR #13640", "link": url} for the first UTO or PR number in the text, else {}."""
    m = _REF.search(text or "")
    if not m:
        return {}
    if m.group(1):
        return {"ref": f"UTO-{m.group(1)}", "link": UTO_URL.format(n=m.group(1))}
    return {"ref": f"PR #{m.group(2)}", "link": PR_URL.format(n=m.group(2))}


def day_label(t: float, now: float) -> str:
    d = dt.datetime.fromtimestamp(t, CAIRO).date()
    today = dt.datetime.fromtimestamp(now, CAIRO).date()
    return "Today" if d == today else "Yesterday" if (today - d).days == 1 else d.strftime("%a %d %b")


def status_item(x) -> dict | None:
    """A status line: a plain string, or {"text", "ref"?, "link"?}; the ref and link come from the first UTO/PR number in the text when not given."""
    if isinstance(x, dict):
        text, ref, link = str(x.get("text") or "").strip(), str(x.get("ref") or "").strip(), str(x.get("link") or "").strip()
    else:
        text, ref, link = str(x or "").strip(), "", ""
    if not text:
        return None
    found = ref_of(ref or text)
    return {"text": text[:200], "ref": ref or found.get("ref", ""), "link": link or found.get("link", "")}


def status_norm(b: dict) -> dict:
    nxt = [i for i in (status_item(x) for x in (b.get("next") or [])[:12]) if i]
    blk = [i for i in (status_item(x) for x in (b.get("blocked") or [])[:12]) if i]
    return {"doing": status_item(b.get("doing")), "next": nxt, "blocked": blk}


def _section(md: str, name: str) -> list[str]:
    m = re.search(r"^## " + re.escape(name) + r"[^\n]*\n(.*?)(?=^## |\Z)", md, re.S | re.M)
    return [l[2:].strip() for l in (m.group(1) if m else "").splitlines() if l.startswith("- ")]


def derive_status() -> dict:
    try:
        md = (STATE / "session.md").read_text()
    except OSError:
        return {"doing": None, "next": [], "blocked": []}
    todo = []
    for l in _section(md, "Tyler-present items"):
        if l.startswith("[ ]"):
            t = re.sub(r"\s*<[^>]*>\s*$", "", l[3:]).strip()
            m = re.match(r"(UTO-\d+)\s+(\S+)\s+due\s+(.*?),\s*\w+,\s*~?[\w ]+:\s*(.*)$", t)
            todo.append(f"{m.group(1)} {m.group(4)} (due {m.group(3)})" if m else t)
    opn = [l for l in _section(md, "Open Feature and UTO numbers") if len(l) > 24 and "flushed at compaction" not in l]
    blocked = [l for l in opn if re.search(r"\b(blocked|held|waits?|waiting)\b", l, re.I)][-3:]
    doing = todo[0] if todo else next((l for l in reversed(opn) if l not in blocked and ref_of(l)), None)
    return {"doing": status_item(doing), "next": [i for i in map(status_item, todo[1:5]) if i], "blocked": [i for i in map(status_item, blocked) if i]}


def status_view(now: float) -> dict:
    try:
        j = json.loads(STATUS_PATH.read_text())
        if isinstance(j, dict) and now - float(j.get("t") or 0) < STATUS_FRESH:
            return {**{k: j.get(k) for k in ("doing", "next", "blocked")}, "source": "set by Eagle", "at": j["t"]}
    except (OSError, ValueError, TypeError):
        pass
    return {**derive_status(), "source": "from the session file", "at": now}


# ---- the ledger: sends and takes ----

SQL = r"""
select coalesce(json_agg(r order by r.id desc), '[]'::json) from (
  select e.id, extract(epoch from e.at) t, e.kind, e.payload,
    coalesce((select p.name from fleet.handle h join fleet.person p on p.id = h.person_id where h.value = e.payload->>'to' limit 1),
             (select p.name from fleet.thread th join fleet.person p on p.id = th.person_id where th.id = nullif(e.payload->>'thread','')::bigint)) as name
  from fleet.account_events e
  where e.at >= to_timestamp(%(since)s) and e.kind in ('matrix_sms_result','contact_outbound','take.recorded')
) r
"""


def ledger_rows(since: float) -> list[dict]:
    def go():
        out = _run(["psql", LEDGER, "-At", "-v", "ON_ERROR_STOP=1", "-c", SQL.replace("%(since)s", repr(float(since)))])
        return json.loads(out.strip() or "[]")
    return _cached(f"ledger:{int(since)}", go)


def person_first(name: str | None, to: str = "") -> str:
    return (name or to or "someone").split()[0]


def send_events(rows: list[dict]) -> list[dict]:
    out, seen = [], set()
    outb = [r for r in rows if r["kind"] == "contact_outbound"]
    for r in rows:
        p = r["payload"]
        if r["kind"] == "matrix_sms_result" and p.get("ok"):
            ids = p.get("event_ids") or [p.get("event_id")]
            seen.update(ids)
            if not r.get("name"):
                r["name"] = next((o.get("name") for o in outb if o["payload"].get("to") == p.get("to") and o.get("name")), None)
            line = next((o["payload"].get("line") for o in outb if o["payload"].get("to") == p.get("to") and abs(o["t"] - r["t"]) < 180), "")
            files, n = int(p.get("files") or 0), len(ids)
            what = "link + video" if files and n >= 2 else "video" if files else "text"
            out.append({"t": r["t"], "kind": "send", "text": f"{person_first(r.get('name'), p.get('to'))}: {what} sent" + (f" ({line})" if line else "")})
    for r in rows:
        p = r["payload"]
        if r["kind"] == "contact_outbound" and p.get("ok") and p.get("status") == "sent" and p.get("send_id") not in seen:
            out.append({"t": r["t"], "kind": "send", "text": f"{person_first(r.get('name'), p.get('to'))}: text sent ({p.get('line') or 'line'})"})
    out.sort(key=lambda e: e["t"])   # one send is one event: a retry of the same text to the same person within 3 min is the same send
    keep: list[dict] = []
    for e in out:
        if keep and keep[-1]["text"] == e["text"] and e["t"] - keep[-1]["t"] < 180:
            continue
        keep.append(e)
    return keep


def take_events(rows: list[dict]) -> list[dict]:
    out, seen = [], set()
    for r in rows:
        p = r["payload"]
        if r["kind"] != "take.recorded" or p.get("take_id") in seen:
            continue
        seen.add(p.get("take_id"))
        item = str(p.get("item_id") or "")
        label = item.split(":", 1)[-1] if item else "unpinned"
        out.append({"t": r["t"], "kind": "take", "text": f"Take recorded: {label}"})
    return out


# ---- PRs merged for this session ----

LANE = ("eagle/", "oneshot/")   # Eagle's own lane (Eagle Eye, VSL, one-shots); any other PR counts only when it names a number this block carries


def pr_events(since: float, numbers: set[str]) -> list[dict]:
    def go():
        iso = dt.datetime.fromtimestamp(since, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return json.loads(_run(["/home/eagle/.local/bin/fleet-whatchanged", "--since", iso, "--json"], 60))["merged_prs"]
    out = []
    for p in _cached(f"prs:{int(since)}", go):
        title = str(p.get("title") or "")
        named = (set(re.findall(r"(?:UTO-|fleet#)(\d{4,5})", title))) & numbers
        lane = any(f.startswith(LANE) for f in p.get("files") or [])
        if not (named or lane):
            continue
        title = re.sub(r"\s*\(#\d+\)\s*$", "", title)
        out.append({"t": _epoch(p["merged"]), "kind": "pr", "text": f"PR #{p['pr']} merged: {title[:110]}", "full": f"PR #{p['pr']} merged: {title}"})
    return out


# ---- cards answered ----

CARDS_PY = r"""
import importlib.machinery, importlib.util, json, sys
l = importlib.machinery.SourceFileLoader("cardsmod", "/usr/local/bin/cards")
s = importlib.util.spec_from_loader("cardsmod", l); m = importlib.util.module_from_spec(s); l.exec_module(m)
since = float(sys.argv[1]); out = []
for c in m.all_cards("todo,in_progress,in_review,done,cancelled,blocked,backlog"):
    a = c.get("answer")
    if isinstance(a, dict) and float(a.get("at") or 0) >= since:
        out.append({"t": a["at"], "title": c.get("title"), "label": a.get("label"), "owner": c.get("owner"), "by": a.get("by")})
print(json.dumps(out))
"""


def card_events(since: float) -> list[dict]:
    rows = _cached(f"cards:{int(since)}", lambda: json.loads(_run(["python3", "-c", CARDS_PY, repr(float(since))], 60)))
    rows = [r for r in rows if r.get("owner") == "eagle"]   # Tyler's own-lane queue for this session (D-037)
    return [{"t": r["t"], "kind": "card", "text": f"Card answered: {str(r.get('title') or '')[:80]} -> {str(r.get('label') or '')[:40]}"} for r in rows]


# ---- next ----

def next_label(now: float) -> str:
    """The next call or interview that is still ahead (tyler-present's own queue), as 'Kyle 18:00'."""
    def go():
        return json.loads(_run(["/home/eagle/.local/bin/tyler-present", "next", "--n", "30", "--all", "--json"]))
    best = None
    for it in _cached("next", go):
        if it.get("kind") not in ("call", "interview"):
            continue
        w = it.get("window") or {}
        try:
            t = _epoch(w.get("start") or it["due_at"])
        except (KeyError, ValueError):
            continue
        if t >= now - 600 and (best is None or t < best[0]):
            best = (t, it)
    if not best:
        return ""
    title = str(best[1].get("title") or "")
    who = re.sub(r"^.*?(?:call|screen|interview|study)\s*:\s*", "", title, flags=re.I) if ":" in title else title
    who = re.split(r"[,(]", who)[0].strip()
    who = " ".join(who.split()[:2]) or title[:20]
    return f"{who} {hm(best[0])}"


# ---- assemble ----

REMOTE_TTL, REMOTE_TIMEOUT = 15, 12      # the tab polls every 15 s: a read ends before the next poll
_remote: dict = {"at": float("-inf"), "cmd": None, "v": None, "err": ""}
_remote_lock = threading.Lock()


def read_remote(cmd: str) -> tuple[dict | None, str]:
    """(the other machine's list, "") or (None, error type). One read at a time: callers wait for it and share its answer, a failure too, for REMOTE_TTL s."""
    with _remote_lock:
        if _remote["cmd"] != cmd or time.monotonic() - _remote["at"] >= REMOTE_TTL:
            v, err = None, ""
            try:
                v = json.loads(_run(shlex.split(cmd), REMOTE_TIMEOUT))
                if not isinstance(v, dict) or not isinstance(v.get("events"), list):
                    raise ValueError("not a session list")
            except Exception as e:  # noqa: BLE001  the tab still renders, and says the list could not be read
                v, err = None, type(e).__name__
            _remote.update(at=time.monotonic(), cmd=cmd, v=v, err=err)
        return _remote["v"], _remote["err"]


def build_remote(cmd: str, now: float) -> dict:
    """build()'s answer from the machine that has the stores; a status set on this server in the last STATUS_FRESH s wins over that machine's."""
    d, err = read_remote(cmd)
    if d is None:
        return {"header": "session list not readable", "events": [], "since": now - 6 * 3600, "errors": {"remote": err}, "at": now,
                "status": status_view(now)}
    here = status_view(now)
    return {**d, "status": here if here["source"] == "set by Eagle" or not d.get("status") else d["status"]}


def build(now: float | None = None) -> dict:
    now = now or time.time()
    cmd = os.environ.get("EAGLE_LIVE_SESSION_DATA_CMD")
    if cmd:
        return build_remote(cmd, now)
    b = block()
    since = b["start"] or now - 6 * 3600
    errors: dict[str, str] = {}
    events: list[dict] = []
    res: dict[str, object] = {}

    def part(name, fn):
        try:
            res[name] = fn()
        except Exception as e:  # noqa: BLE001  one source failing never hides the others
            errors[name] = str(e)[:160]
            res[name] = []

    ts = [threading.Thread(target=part, args=(n, f)) for n, f in (
        ("ledger", lambda: ledger_rows(since)), ("prs", lambda: pr_events(since, b["numbers"])),
        ("cards", lambda: card_events(since)), ("next", lambda: next_label(now)))]
    [t.start() for t in ts]
    [t.join(70) for t in ts]
    rows = res.get("ledger") or []
    sends, takes = send_events(rows), take_events(rows)
    prs, cards = res.get("prs") or [], res.get("cards") or []
    events = sorted(sends + takes + prs + cards, key=lambda e: -e["t"])
    for e in events:
        e["hm"] = hm(e["t"])
        e["day"] = day_label(e["t"], now)
        e.update(ref_of(e.get("full") or e["text"]))
    parts = [b["id"] or "no block", f"{b['start_hm']}-{b['end_hm']} Cairo" if b["end_hm"] else f"{b['start_hm']} Cairo", f"{len(sends)} sent", f"{len(takes)} recorded",
             f"{len(prs)} PRs", f"{len(cards)} cards"]
    if res.get("next"):
        parts.append(f"next: {res['next']}")
    return {"header": " · ".join(p for p in parts if p), "events": events[:80], "since": since, "errors": errors, "at": now,
            "status": status_view(now)}
