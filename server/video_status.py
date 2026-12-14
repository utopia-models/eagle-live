"""Per-script video status and production timeline (Tyler 12-14: "when a video is finished, I would like to see it in Eagle Live ... which script videos have now been
rendered with the B-roll to the final cut"). Everything is READ from the pipeline, nothing is typed here: the Universe API (GET 127.0.0.1:8796/api/universe: one row per
script with its final cut, thumbnail, length, QA verdict), the Universe pipe's take records (~/.local/state/eagle-universe/takes/<take>.json: timings, qa_failed, gate checks and the
per-sentence findings of universe_gate.py) and its words files (stages/<take>.words.json: the take's word timings), and the `played` record universe_play.py writes when a passed
render opens on the laptop. A stage with no data says "not tracked yet": nothing is mocked.

  statuses(items)            -> {id: {"status", "length_s"?, "video"?}}   the chip on every script (GET /queue/status)
  timeline(item)             -> one script's stage rows, video and QA findings   (GET /queue/timeline?id=)
  video_file(id) / thumb_file(id)  the local mp4 / jpg the row names (GET /queue/video, /queue/thumb; aiohttp's FileResponse does the Range requests)

Prior art: CI pipeline stage view (GitHub Actions workflow graph, https://docs.github.com/en/actions/concepts/workflows-and-actions/workflows) | copy
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.request
from pathlib import Path

API = os.environ.get("EAGLE_LIVE_UNIVERSE_API", "http://127.0.0.1:8796").rstrip("/")
STATE = Path(os.environ.get("EAGLE_LIVE_UNIVERSE_STATE") or os.path.expanduser("~/.local/state/eagle-universe"))
TTL = 8.0               # seconds a snapshot is reused: a toggle never waits on the pipeline
RENDER_TARGET_MIN = 10  # Tyler 12-13: a take is a finished video 10 minutes later
FILLERS = {"um", "umm", "uh", "uhh", "er", "erm", "hmm"}

# the chip vocabulary, least to most advanced (mobile/src/videoStatus.ts holds the same list, labels and shapes)
STATUSES = ("not_recorded", "recorded", "cut", "broll", "render", "qa_held", "qa_pass", "final", "shown", "kept", "redo")

_lock = threading.Lock()
_snap: dict = {"at": 0.0, "rows": {}, "recs": {}, "played": {}, "words": {}, "ok": False, "error": "not read yet"}


# ---------- reading ----------
def _get_json(url: str, timeout: float = 2.5):
    with urllib.request.urlopen(url, timeout=timeout) as r:   # noqa: S310  a fixed loopback URL
        return json.load(r)


def read_state() -> dict:
    """One fresh read of the pipeline: {rows: {id: row}, recs: {id: [take record, newest last]}, played: {id: record}, ok, error}."""
    out: dict = {"at": time.time(), "rows": {}, "recs": {}, "played": {}, "ok": True, "error": ""}
    try:
        out["rows"] = {r["id"]: r for r in _get_json(API + "/api/universe").get("rows", []) if r.get("id")}
    except Exception as e:  # noqa: BLE001  the pipeline's UI being down is said, and the last good read is kept by the caller
        out.update(ok=False, error=f"the Universe API did not answer ({type(e).__name__})")
    try:
        for f in sorted((STATE / "takes").glob("*.json")):
            try:
                d = json.loads(f.read_text())
            except (OSError, ValueError):
                continue
            if d.get("item_id"):
                out["recs"].setdefault(d["item_id"], []).append(d)
        for v in (json.loads((STATE / "videos.json").read_text()).get("videos") or []):
            if isinstance(v, dict) and v.get("id") and isinstance(v.get("played"), dict):
                out["played"][v["id"]] = v["played"]
    except (OSError, ValueError):
        pass
    for lst in out["recs"].values():
        lst.sort(key=lambda r: r.get("ended_at") or "")
    return out


def snapshot() -> dict:
    """The cached read; a failed refresh keeps the last good rows and says so."""
    with _lock:
        if time.time() - _snap["at"] < TTL:
            return _snap
    new = read_state()
    with _lock:
        if new["ok"] or not _snap["rows"]:
            _snap.update(new)
        else:
            _snap.update(at=new["at"], ok=False, error=new["error"])
        return _snap


def words_of_take(take_id: str) -> list | None:
    try:
        w = json.loads((STATE / "stages" / f"{take_id}.words.json").read_text())
        return w if isinstance(w, list) else None
    except (OSError, ValueError):
        return None


# ---------- pure rules (tested without the pipeline) ----------
def real_takes(recs: list[dict]) -> list[dict]:
    return [r for r in recs if r.get("state") not in ("short", "error") and r.get("stages") is not None]


def _qa(last: dict, row: dict | None) -> str | None:
    """pass only when the render checks AND the AI review pass; held when either held; None before either ran."""
    a = last.get("qa")
    b = (last.get("review") or {}).get("verdict") or ((row or {}).get("verdict") if row and row.get("video_url") else None)
    if "held" in (a, b):
        return "held"
    if a == "pass" or (a is None and b == "pass"):
        return "pass"
    return None


def status_of(item: dict, row: dict | None, recs: list[dict], played: dict | None) -> str:
    """The most advanced stage this script has reached. A redo or a keep is Tyler's verdict and wins; then the laptop showing, the final cut, QA, and so on back."""
    take = item.get("take") or {}
    if item.get("state") == "redo":
        return "redo"
    if (take.get("verdict") or "").lower() in ("keep", "kept"):
        return "kept"
    last = (real_takes(recs) or [{}])[-1]
    qa = _qa(last, row)
    has_video = bool(row and row.get("video_url") and not row.get("error"))
    if played and played.get("played") and has_video:
        return "shown"
    if has_video and qa == "pass":
        return "final"
    if qa == "held":
        return "qa_held"
    if last.get("state") in ("rendered", "reviewed") and qa == "pass":
        return "qa_pass"
    stages = last.get("stages") or {}
    if last.get("state") == "rendering" or "render" in stages:
        return "render"
    if "broll" in stages:
        return "broll"
    if "cut" in stages:
        return "cut"
    if last or item.get("state") == "recorded" or (row or {}).get("takes"):
        return "recorded"
    return "not_recorded"


def stumbles(words: list) -> dict:
    """wpm and stumbles from a take's word timings [{w, s, e}]: stumbles = a word said twice in a row + filler words (um, uh)."""
    ws = [x for x in words if isinstance(x, dict) and isinstance(x.get("w"), str) and isinstance(x.get("s"), (int, float)) and isinstance(x.get("e"), (int, float))]
    if len(ws) < 2:
        return {"words": len(ws), "wpm": None, "stumbles": None}
    norm = [re.sub(r"[^a-z0-9']", "", x["w"].lower()) for x in ws]
    rep = sum(1 for a, b in zip(norm, norm[1:]) if a and a == b)
    fill = sum(1 for a in norm if a in FILLERS)
    span = max(0.1, ws[-1]["e"] - ws[0]["s"])
    return {"words": len(ws), "wpm": round(len(ws) / span * 60), "stumbles": rep + fill, "repeats": rep, "fillers": fill, "spoken_s": round(span, 1)}


def _stage(key: str, label: str, state: str, text: str, **more) -> dict:
    return {"key": key, "label": label, "state": state, "text": text, **more}


UNTRACKED = "not tracked yet"


def stage_rows(item: dict, row: dict | None, recs: list[dict], played: dict | None, words: list | None, script_info: dict) -> list[dict]:
    """The timeline: one row per stage. state: done | held | pending | untracked. Only what the pipeline wrote is stated."""
    rows: list[dict] = []
    take = item.get("take") or {}
    real = real_takes(recs)
    last = real[-1] if real else None
    skipped = len([r for r in recs if r.get("state") == "short"])
    # 1 script versions
    ver = script_info.get("script_version")
    sv = [f"version {ver}" if ver not in (None, "") else "version number not tracked yet", f"text {script_info.get('sha', '')[:7]}"]
    if script_info.get("words"):
        sv.append(f"{script_info['words']} words, ~{script_info.get('seconds', 0)} s at the script pace")
    rows.append(_stage("script", "Script versions", "done", " · ".join(sv)))
    # 2 take
    if last or item.get("state") == "recorded" or take:
        bits = []
        st = stumbles(words) if words else None
        if st and st.get("wpm") is not None:
            bits += [f"{st['spoken_s']} s spoken", f"{st['wpm']} wpm", f"{st['stumbles']} stumbles ({st['repeats']} repeats, {st['fillers']} fillers)"]
        elif last and row and row.get("length_s"):
            bits += [f"{row['length_s']} s", "pace and stumbles not tracked yet (no word timings for this take)"]
        else:
            bits.append("length, pace and stumbles not tracked yet")
        if skipped:
            bits.append(f"{skipped} short take{'s' if skipped != 1 else ''} skipped")
        if len(real) > 1:
            bits.append(f"{len(real)} takes rendered")
        rows.append(_stage("take", "Take", "done", " · ".join(bits), stats=st))
    else:
        rows.append(_stage("take", "Take", "pending", "not recorded yet"))
    # 3 raw cuts
    sg = (last or {}).get("stages") or {}
    rows.append(_stage("cut", "Raw cuts", "done" if "cut" in sg else "untracked", f"cut at {sg['cut'].get('at')}" if isinstance(sg.get("cut"), dict) else UNTRACKED))
    # 4 B-roll
    t = (last or {}).get("t") or {}
    gate = (last or {}).get("gate") or {}
    br = next((c for c in gate.get("checks") or [] if c.get("name") == "broll_matches_video_type"), None)
    shots = re.search(r"(\d+)/(\d+) beats", (br or {}).get("detail", ""))
    if last and (t.get("look") or t.get("engine_diagram") or t.get("screen_clips") is not None):
        bits = [x for x in (f"look {t['look']}" if t.get("look") else "", f"diagram {t['engine_diagram']}" if t.get("engine_diagram") else "") if x]
        clips = t.get("screen_clips") or []
        bits.append(f"{len(clips)} screen clip{'s' if len(clips) != 1 else ''}")
        bits.append(f"shots {shots.group(1)} of {shots.group(2)}" if shots else "shots done and total not tracked yet")
        rows.append(_stage("broll", "B-roll", "held" if br and br.get("ok") is False else "done", " · ".join(bits), shots=[int(shots.group(1)), int(shots.group(2))] if shots else None))
    else:
        rows.append(_stage("broll", "B-roll", "untracked", UNTRACKED))
    # 5 render
    if last and isinstance(t.get("take_to_tab_s"), (int, float)):
        mins = round(t["take_to_tab_s"] / 60, 1)
        over = mins > RENDER_TARGET_MIN
        sb = f" · sandbox {round(t['remote_s'])} s" if isinstance(t.get("remote_s"), (int, float)) else ""
        rows.append(_stage("render", "Render", "held" if over else "done", f"{mins} min from the take to the video (target {RENDER_TARGET_MIN}){' · over target' if over else ''}{sb}", minutes=mins, target=RENDER_TARGET_MIN))
    elif last and last.get("state") == "rendering":
        rows.append(_stage("render", "Render", "pending", "rendering now"))
    else:
        rows.append(_stage("render", "Render", "untracked" if last else "pending", UNTRACKED if last else "waits for a take"))
    # 6 QA
    qa = _qa(last or {}, row)
    rv = (last or {}).get("review") or (row or {}).get("review") or {}
    reasons = list(rv.get("reasons") or (row or {}).get("review_notes") or [])
    failed = list((last or {}).get("qa_failed") or [])
    if qa in ("pass", "held"):
        bits = [f"QA {qa}"]
        if failed:
            bits.append("failing: " + "; ".join(failed)[:400])
        if rv.get("score") is not None:
            bits.append(f"review {rv['score']}/10" + (f" ({rv.get('verdict')})" if rv.get("verdict") else ""))
        if reasons and not failed:
            bits.append("notes: " + "; ".join(dict.fromkeys(reasons))[:300])
        rows.append(_stage("qa", "QA", "done" if qa == "pass" else "held", " · ".join(bits), failed=failed, notes=reasons))
    elif row and row.get("verdict") in ("pass", "held"):
        rows.append(_stage("qa", "QA", "done" if row["verdict"] == "pass" else "held", f"review {row['verdict']}" + (f" {row['score']}/10" if row.get("score") is not None else "") + (" · " + "; ".join(dict.fromkeys(reasons))[:300] if reasons else ""), failed=failed, notes=reasons))
    else:
        rows.append(_stage("qa", "QA", "untracked" if last else "pending", UNTRACKED if last else "waits for a render"))
    # 7 played on the laptop
    if played and played.get("played"):
        rows.append(_stage("played", "Played on laptop", "done", f"opened on the laptop {played.get('at', '')}".strip()))
    elif played:
        rows.append(_stage("played", "Played on laptop", "held", f"tried {played.get('at', '')}, did not open: {str(played.get('error') or 'no proof')[:120]}"))
    else:
        rows.append(_stage("played", "Played on laptop", "pending", "not played yet (a passed render opens on the laptop by itself)" if qa == "pass" else "waits for a passing render"))
    # 8 verdict
    v = (take.get("verdict") or "").lower()
    if item.get("state") == "redo":
        rows.append(_stage("verdict", "Verdict", "held", "redo" + (f": {item['redo']}" if item.get("redo") else "")))
    elif v in ("keep", "kept"):
        rows.append(_stage("verdict", "Verdict", "done", "kept"))
    else:
        rows.append(_stage("verdict", "Verdict", "pending", "no keep or redo yet"))
    return rows


def findings_of(recs: list[dict]) -> list[dict]:
    """The vision review's per-sentence findings of the newest take that has them (universe_gate.rubric_review): n, t, says, picture, matches, why."""
    for r in reversed(real_takes(recs)):
        f = (r.get("gate") or {}).get("findings")
        if f:
            return [{k: s.get(k) for k in ("n", "t", "says", "picture", "matches", "why")} for s in f if isinstance(s, dict)]
    return []


# ---------- the two answers the endpoints send ----------
def _media(row: dict | None, kind: str) -> Path | None:
    """The local file a row's /api/universe/{file,thumb}/<name> URL names (the pipeline's own dirs; a name never leaves them)."""
    url = (row or {}).get("video_url" if kind == "file" else "thumb_url") or ""
    m = re.match(r"^/api/universe/(file|thumb)/([^/?#]+)$", url)
    if not m or m.group(1) != kind:
        return None
    p = STATE / ("files" if kind == "file" else "thumbs") / m.group(2)
    return p if p.is_file() else None


def video_file(item_id: str) -> Path | None:
    return _media(snapshot()["rows"].get(item_id), "file")


def thumb_file(item_id: str) -> Path | None:
    return _media(snapshot()["rows"].get(item_id), "thumb")


def statuses(items: list[dict], snap: dict | None = None) -> dict:
    s = snap or snapshot()
    out = {}
    for it in items:
        row = s["rows"].get(it["id"])
        st = status_of(it, row, s["recs"].get(it["id"], []), s["played"].get(it["id"]))
        e: dict = {"status": st}
        if st in ("final", "shown", "kept") and _media(row, "file"):
            e.update(length_s=row.get("length_s"), video=True, thumb=bool(_media(row, "thumb")))
        out[it["id"]] = e
    return {"ok": True, "now": time.time(), "statuses": out, "fresh": s["ok"], **({"error": s["error"]} if not s["ok"] else {}), "read_at": s["at"]}


def timeline(item: dict, script_info: dict, snap: dict | None = None) -> dict:
    s = snap or snapshot()
    row, recs, played = s["rows"].get(item["id"]), s["recs"].get(item["id"], []), s["played"].get(item["id"])
    last = (real_takes(recs) or [{}])[-1]
    words = words_of_take(last["take_id"]) if last.get("take_id") else None
    st = status_of(item, row, recs, played)
    has_file = bool(_media(row, "file"))
    video = None
    if has_file and st in ("final", "shown", "kept"):
        video = {"length_s": row.get("length_s"), "thumb": bool(_media(row, "thumb")), "score": row.get("score")}
    return {"ok": True, "id": item["id"], "status": st, "video": video, "stages": stage_rows(item, row, recs, played, words, script_info),
            "findings": findings_of(recs), "fresh": s["ok"], **({"error": s["error"]} if not s["ok"] else {}), "read_at": s["at"]}
