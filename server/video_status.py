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
import urllib.parse
import urllib.request
from pathlib import Path

API = os.environ.get("EAGLE_LIVE_UNIVERSE_API", "http://127.0.0.1:8796").rstrip("/")
STATE = Path(os.environ.get("EAGLE_LIVE_UNIVERSE_STATE") or os.path.expanduser("~/.local/state/eagle-universe"))
TTL = 8.0               # seconds a snapshot is reused: a toggle never waits on the pipeline
RENDER_TARGET_MIN = 10  # Tyler 12-13: a take is a finished video 10 minutes later
FILLERS = {"um", "umm", "uh", "uhh", "er", "erm", "hmm"}

# the ONE chip vocabulary (mobile/src/videoStatus.ts holds the same list, labels and shapes): where the take is on its way from Tyler's recording to a video.
# Tyler 12-20: "does QA held mean I recorded it and now it's up to the fleet?" Yes, so the chip says where the fleet has it (Rendering, In Review), never a hold:
# a failed check, a stale preview or a missing B-roll is the fleet's to fix and is never a state Tyler sees. `stopped` is the one that asks him (finish the script).
STATUSES = ("not_recorded", "stopped", "uploading", "rendering", "in_review", "ready", "sent", "redo")

_lock = threading.Lock()
_snap: dict = {"at": 0.0, "rows": {}, "recs": {}, "played": {}, "words": {}, "ok": False, "error": "not read yet"}


# ---------- reading ----------
def _get_json(url: str, timeout: float = 2.5):
    with urllib.request.urlopen(url, timeout=timeout) as r:   # noqa: S310  a fixed loopback URL
        return json.load(r)


def read_state() -> dict:
    """One fresh read of the pipeline: {rows: {id: row}, recs: {id: [take record, newest last]}, played: {id: record}, ok, error}."""
    out: dict = {"at": time.time(), "rows": {}, "recs": {}, "played": {}, "setmap": {}, "store": set(), "sent": set(), "ok": True, "error": ""}
    try:
        u = _get_json(API + "/api/universe")
        out["rows"] = {r["id"]: r for r in u.get("rows", []) if r.get("id")}
        out["setmap"] = set_map(u)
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
            if isinstance(v, dict) and v.get("id"):
                out["store"].add(v["id"])
                if isinstance(v.get("send"), dict) and v["send"].get("state") == "Sent":
                    out["sent"].add(v["id"])
                if isinstance(v.get("played"), dict):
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


BROLL_SETS = Path(os.environ.get("EAGLE_LIVE_BROLL_SETS", "/srv/utopia-fleet/eagle/video/broll_sets.json"))


def broll_registry(item_id: str, path: Path | None = None) -> dict:
    """What the real B-roll registry (eagle/video/broll_sets.json) holds for this item: {"set": name|None, "clips": [ids], "known": bool}. A course intro looks up
    courses.course-intro (null = no B-roll registered); a setup video uses the set registered under its own id (eagle-course-s02). Nothing registered = none, never "done"."""
    try:
        reg = json.loads((path or BROLL_SETS).read_text())
    except (OSError, ValueError):
        return {"set": None, "clips": [], "known": False}
    courses, sets = reg.get("courses") or {}, reg.get("sets") or {}
    m = re.search(r"(eagle-course-s\d+)", item_id)
    name = m.group(1) if m and m.group(1) in sets else (courses.get("course-intro") if "course-intro" in item_id or re.search(r"eagle-course-1-", item_id) else None)
    if name and name in sets:
        return {"set": name, "clips": list(sets[name].get("clips") or []), "known": True}
    return {"set": None, "clips": [], "known": True}


def live_recs(recs: list[dict]) -> list[dict]:
    """The take records as they stand NOW: when the newest real take's render file is gone (a deleted render), its render, QA, review, gate and played results are
    stale and are dropped, so no stage reads the old verdict."""
    real = real_takes(recs)
    if not real:
        return recs
    last = real[-1]
    f = ((last.get("stages") or {}).get("render") or {}).get("file")
    if not f or (STATE / "files" / f).is_file():
        return recs
    stale = ("qa", "qa_failed", "review", "gate", "rendered_at", "render_key")
    t = {k: v for k, v in (last.get("t") or {}).items() if k in ("download_raw_s",)}
    gone = {**{k: v for k, v in last.items() if k not in stale and k != "stages"}, "state": "recorded", "stages": {k: v for k, v in (last.get("stages") or {}).items() if k != "render"}, "t": t, "render_gone": f}
    return [r for r in recs if r is not last] + [gone]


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


def stopped_of(last: dict) -> dict | None:
    """{"line": N, "of": M} when the newest take left lines of the script unread: the first line missing from every take (universe_pipe's multitake merge writes
    missing_lines and multitake.n_lines); the older records said stopped_at {line, of} or first_missing_line with coverage.n_lines. None for a complete take."""
    n = (last.get("multitake") or {}).get("n_lines") or (last.get("coverage") or {}).get("n_lines")
    ml = [x for x in (last.get("missing_lines") or []) if isinstance(x, int)]
    if ml:
        return {"line": min(ml), "of": n}
    sa = last.get("stopped_at")
    if isinstance(sa, dict) and sa.get("line"):
        return {"line": int(sa["line"]), "of": sa.get("of") or n}
    if last.get("state") == "incomplete" and last.get("first_missing_line"):
        return {"line": int(last["first_missing_line"]), "of": n}
    return None


def status_of(item: dict, row: dict | None, recs: list[dict], has_file: bool | None = None, sent: bool = False) -> str:
    """The one status: Tyler's own marks first (Sent, Redo, Kept), then an incomplete take, then how far the newest take has got through the fleet:
    uploading (recorded, not in the pipeline yet) -> rendering -> in_review (rendered; the fleet's checks and review have not passed, whatever they found) -> ready."""
    take = item.get("take") or {}
    if sent:
        return "sent"
    if item.get("state") == "redo":
        return "redo"
    if (take.get("verdict") or "").lower() in ("keep", "kept"):
        return "ready"
    last = (real_takes(recs) or [{}])[-1]
    if last and stopped_of(last):
        return "stopped"
    gone = bool(last.get("render_gone"))   # the render file was deleted: nothing it produced counts, the fleet renders it again
    qa = None if gone else _qa(last, row if has_file is not False else None)
    has_video = bool(row and row.get("video_url") and not row.get("error")) and has_file is not False and not gone
    if last:
        stages = last.get("stages") or {}
        if gone or last.get("state") == "rendering" or ({"cut", "broll"} & set(stages) and "render" not in stages):
            return "rendering"
        if last.get("state") in ("rendered", "reviewed") or "render" in stages:
            return "ready" if has_video and qa == "pass" else "in_review"
        return "uploading"
    if has_video:      # a video Universe holds with no take of Tyler's here (an agent-made cut): the same two states
        return "ready" if qa == "pass" else "in_review"
    if item.get("state") == "recorded" or (row or {}).get("takes"):
        return "uploading"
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


def stage_rows(item: dict, row: dict | None, recs: list[dict], played: dict | None, words: list | None, script_info: dict, broll: dict | None = None) -> list[dict]:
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
    # 4 B-roll: the registry says what footage exists for this video; the render says what it used
    t = (last or {}).get("t") or {}
    gone = bool((last or {}).get("render_gone"))
    gate = (last or {}).get("gate") or {}
    reg = broll if broll is not None else {"set": None, "clips": [], "known": False}
    if not reg["known"]:
        rows.append(_stage("broll", "B-roll", "untracked", "the B-roll registry could not be read"))
    elif not reg["set"]:
        rows.append(_stage("broll", "B-roll", "pending", "none: no B-roll registered for this video (the render uses a plain card)", shots=None))
    else:
        used = [c for c in (t.get("screen_clips") or []) if str(c.get("id")) in reg["clips"]] if last and not gone else []
        total = len(reg["clips"])
        bits = [f"set {reg['set']}", f"shots {len(used)} of {total}" if last and not gone else f"{total} clips registered, none rendered yet"]
        if t.get("look") and not gone:
            bits.insert(0, f"look {t['look']}")
        rows.append(_stage("broll", "B-roll", "done" if used and len(used) >= total else "pending", " · ".join(bits), shots=[len(used), total]))
    # 5 render
    if gone:
        rows.append(_stage("render", "Render", "pending", "no render yet (the last render file is gone)"))
    elif last and isinstance(t.get("take_to_tab_s"), (int, float)):
        mins = round(t["take_to_tab_s"] / 60, 1)
        over = mins > RENDER_TARGET_MIN
        sb = f" · sandbox {round(t['remote_s'])} s" if isinstance(t.get("remote_s"), (int, float)) else ""
        rows.append(_stage("render", "Render", "done", f"{mins} min from the take to the video (target {RENDER_TARGET_MIN}){' · over target' if over else ''}{sb}", minutes=mins, target=RENDER_TARGET_MIN))
    elif last and last.get("state") == "rendering":
        rows.append(_stage("render", "Render", "pending", "rendering now"))
    else:
        rows.append(_stage("render", "Render", "untracked" if last else "pending", UNTRACKED if last else "waits for a take"))
    # 6 review: the fleet's checks and AI review. A failing check is the fleet's to fix and reads "in review", never a hold (Tyler 12-20)
    qa = None if gone else _qa(last or {}, row)
    rv = (last or {}).get("review") or ({} if gone else (row or {}).get("review")) or {}
    if gone:
        rows.append(_stage("qa", "Review", "pending", "no render yet"))
    elif qa == "pass":
        rows.append(_stage("qa", "Review", "done", "passed" + (f" · review {rv['score']}/10" if rv.get("score") is not None else "")))
    elif last or (row and row.get("verdict")):
        rows.append(_stage("qa", "Review", "pending", "in review: the fleet is checking the video"))
    else:
        rows.append(_stage("qa", "Review", "pending", "waits for a render"))
    # 7 played on the laptop
    if gone:
        rows.append(_stage("played", "Played on laptop", "pending", "no render yet"))
    elif played and played.get("played"):
        rows.append(_stage("played", "Played on laptop", "done", f"opened on the laptop {played.get('at', '')}".strip()))
    else:
        rows.append(_stage("played", "Played on laptop", "pending", "not played yet (a passed render opens on the laptop by itself)" if qa == "pass" else "waits for a passing render"))
    # 8 verdict
    v = (take.get("verdict") or "").lower()
    if item.get("state") == "redo":
        rows.append(_stage("verdict", "Verdict", "done", "redo" + (f": {item['redo']}" if item.get("redo") else "")))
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


UNIVERSE_SITE = os.environ.get("EAGLE_LIVE_UNIVERSE_SITE", "https://universe.utopiamodels.ai").rstrip("/")
FINISHED = ("ready", "sent")   # a rendered cut that passed (or that Tyler kept) and what went out: Universe owns it from here, the queue keeps only what is still to record


def canon_id(item_id: str) -> str:
    """One id scheme, universe:<script-id>: a bare script id gains the prefix and a variant (`::A`) maps to its script."""
    i = str(item_id or "").split("::", 1)[0]
    return i if i.startswith("universe:") or not i or ":" in i else "universe:" + i


def set_map(u: dict) -> dict:
    """{script id: set id} exactly as Universe's own `sets[].id` / `rows[].set.id` say (a set id comes from the module identity, never from the course number)."""
    m = {}
    for r in u.get("rows") or []:
        if isinstance(r.get("set"), dict) and r["set"].get("id") and r.get("id"):
            m[r["id"]] = r["set"]["id"]
            for sc in r["set"].get("scripts") or []:
                m[sc] = r["set"]["id"]
    for st in u.get("sets") or []:
        for sc in st.get("scripts") or []:
            if st.get("id"):
                m[sc] = st["id"]
    return m


def resolve_set(item_id: str, setmap: dict | None = None, meta: dict | None = None, store=None) -> str:
    """The Universe store id of a script's page: the item's own meta.set, else the setmap, else the id. When that id is not a Universe item (`store`: the ids
    of videos.json and the setmap's sets) a reel resolves by its code: universe:reel-<code> -> eagle-reel-<code> (the store's name for an Instagram reel)."""
    m = setmap or {}
    cid = canon_id(item_id)
    ms = (meta or {}).get("set")
    sid = (ms if isinstance(ms, str) and ms else "") or m.get(item_id) or m.get(cid) or cid
    if store is None:
        return sid
    known = set(store) | set(m.values())
    if sid in known:
        return sid
    for cand in (sid, cid):
        code = cand.split(":", 1)[-1]
        if code.startswith("reel-") and "eagle-" + code in known:
            return "eagle-" + code
    return sid


def set_url(item_id: str, setmap: dict | None = None, meta: dict | None = None, store=None) -> str:
    """The Universe set page of a script (universe.utopiamodels.ai/set/<id>); /module/<id> redirects to it."""
    return f"{UNIVERSE_SITE}/set/{urllib.parse.quote(resolve_set(item_id, setmap, meta, store), safe=':')}"


def _row_of(rows: dict, item_id: str) -> dict | None:
    """The script's own row; else, when Universe groups scripts into one set row (`row.set.scripts`), the set row if THIS script is the set's current cut; else its newest
    rendered variant row (a ::A cut is the script's cut until the base is rendered). A script that is not the set's current cut keeps only its own take records."""
    cid = canon_id(item_id)
    row = rows.get(item_id) or rows.get(cid)
    if row and row.get("video_url"):
        return row
    for r in rows.values():
        st = r.get("set") or {}
        if r.get("video_url") and (st.get("current") in (item_id, cid) or (cid in (st.get("scripts") or []) and len(st.get("scripts") or []) == 1)):
            return r
    vs = [r for k, r in rows.items() if k.startswith(cid + "::") and r.get("video_url")]
    return vs[-1] if vs else row


def statuses(items: list[dict], snap: dict | None = None) -> dict:
    s = snap or snapshot()
    out = {}
    for it in items:
        row = _row_of(s["rows"], it["id"])
        st = status_of(it, row, live_recs(s["recs"].get(it["id"], [])), _media(row, "file") is not None, canon_id(it["id"]) in s.get("sent", set()) or it["id"] in s.get("sent", set()))
        e: dict = {"status": st, "finished": st in FINISHED, "url": None}
        if st == "stopped":
            e.update(stopped_of((real_takes(live_recs(s["recs"].get(it["id"], []))) or [{}])[-1]) or {})
        own = s["rows"].get(it["id"]) or s["rows"].get(canon_id(it["id"])) or {}
        if own.get("for_page"):      # the FOR page Universe resolved for this script (eagle/universe/for_pages.py): read from its row, never a field typed on the queue item
            e["for_page"] = own["for_page"]
        sid = resolve_set(it["id"], s.get("setmap"), it.get("meta"), s.get("store") or set())
        if row or canon_id(it["id"]) in (s.get("setmap") or {}) or sid in (s.get("store") or set()):
            e["url"] = set_url(it["id"], s.get("setmap"), it.get("meta"), s.get("store") or set())
        if st in FINISHED and _media(row, "file"):
            e.update(length_s=row.get("length_s"), video=True, thumb=bool(_media(row, "thumb")))
        out[it["id"]] = e
    return {"ok": True, "now": time.time(), "statuses": out, "fresh": s["ok"], **({"error": s["error"]} if not s["ok"] else {}), "read_at": s["at"]}


def timeline(item: dict, script_info: dict, snap: dict | None = None) -> dict:
    s = snap or snapshot()
    row, recs, played = _row_of(s["rows"], item["id"]), live_recs(s["recs"].get(item["id"], [])), s["played"].get(item["id"])
    last = (real_takes(recs) or [{}])[-1]
    words = words_of_take(last["take_id"]) if last.get("take_id") else None
    has_file = bool(_media(row, "file"))
    st = status_of(item, row, recs, has_file, canon_id(item["id"]) in s.get("sent", set()) or item["id"] in s.get("sent", set()))
    video = None
    if has_file and st in FINISHED:
        video = {"length_s": row.get("length_s"), "thumb": bool(_media(row, "thumb")), "score": row.get("score")}
    return {"ok": True, "id": item["id"], "status": st, "video": video, "stages": stage_rows(item, row, recs, played, words, script_info, broll_registry(item["id"])),
            "findings": findings_of(recs), "fresh": s["ok"], **({"error": s["error"]} if not s["ok"] else {}), "read_at": s["at"]}
