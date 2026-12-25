"""The one store of per-call prep (spec 004, Tyler 12-22: "each call, each interview to have its own set of files").

  <root>/<event-id>/prep.json        the pack the display shows: questions (technical first), answer and source URL per question
  <root>/<event-id>/company.md       who the company is
  <root>/<event-id>/posting.md       the job posting text
  <root>/<event-id>/reported-qa.md   what engineers report being asked and answered, with links
  <root>/<event-id>/notes.md         the call itself (time, people, link, what was assumed)

Every reader (prep display, copilot pack, Eagle Eye card) goes through this module; nothing else opens these files.
Root: $EAGLE_LIVE_PREP_DIR, else $EAGLE_LIVE_DATA/prep (the display's prep folder). prep.json carries the generator's stamp
(server/prepgen/stamp.py), so the display serves it like any generated pack. Prior art: Eagle Live's own pack folder."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ("prep.json", "company.md", "posting.md", "reported-qa.md", "notes.md")
_ID = re.compile(r"[A-Za-z0-9_-]{3,200}")


def root() -> Path:
    if os.environ.get("EAGLE_LIVE_PREP_DIR"):
        return Path(os.environ["EAGLE_LIVE_PREP_DIR"]).expanduser()
    return Path(os.environ.get("EAGLE_LIVE_DATA", Path.home() / ".eagle-live")) / "prep"


def safe_id(event_id: str) -> str:
    """The calendar event id as a folder name; a calendar id is letters, digits, _ and -; anything else is refused."""
    s = str(event_id or "")
    if not _ID.fullmatch(s):
        raise ValueError(f"not a calendar event id: {s[:40]!r}")
    return s


def folder(event_id: str, base: Path | None = None) -> Path:
    """<base>/<event-id>; base defaults to root(). The server passes its own PREP_DIR so a pushed pack lands where GET /prep lists it."""
    return Path(base or root()) / safe_id(event_id)


def _stamp():
    sys.path.insert(0, str(ROOT / "server"))
    from prepgen import stamp  # noqa: PLC0415
    return stamp


def _atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write(event_id: str, prep: dict, company: str = "", posting: str = "", reported_qa: str = "", notes: str = "",
          base: Path | None = None) -> Path:
    """Write the whole folder (the stamped prep.json last, so a reader never sees a pack without its files)."""
    d = folder(event_id, base)
    for name, text in (("company.md", company), ("posting.md", posting), ("reported-qa.md", reported_qa), ("notes.md", notes)):
        _atomic(d / name, text if text.endswith("\n") or not text else text + "\n")
    pack = _stamp().stamp({**prep, "event_id": event_id})
    _atomic(d / "prep.json", json.dumps(pack, indent=1, ensure_ascii=False))
    return d


def read(event_id: str) -> dict | None:
    """prep.json of one call, or None (missing, unreadable, or without a valid stamp)."""
    try:
        p = json.loads((folder(event_id) / "prep.json").read_text())
    except (OSError, ValueError):
        return None
    return p if isinstance(p, dict) and not _stamp().problem(p) else None


def read_file(event_id: str, name: str) -> str:
    if name not in FILES or name == "prep.json":
        raise ValueError(f"not a prep file: {name}")
    try:
        return (folder(event_id) / name).read_text()
    except OSError:
        return ""


def event_ids() -> list[str]:
    r = root()
    return sorted(p.name for p in r.iterdir() if p.is_dir() and (p / "prep.json").is_file() and _ID.fullmatch(p.name)) if r.is_dir() else []


def pack_files(base: Path | None = None) -> dict[str, list[Path]]:
    """venue slug -> prep.json paths, for the display's pack list (the venue is the one inside the file, the newest event first)."""
    r = base or root()
    found = []
    for p in (r.glob("*/prep.json") if r.is_dir() else []):
        try:
            d = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(d, dict) and d.get("venue"):
            found.append((str(d.get("built") or ""), str(d["venue"]), p))
    out: dict[str, list[Path]] = {}
    for _, v, p in sorted(found, reverse=True):
        out.setdefault(v, []).append(p)
    return out


def context(event_id: str, limit: int = 60000) -> str:
    """The whole folder as one text, for the copilot pack (spec 004 FR-001): company, posting, reported Q&A, notes, then the answers."""
    parts = []
    for name in ("notes.md", "company.md", "posting.md", "reported-qa.md"):
        t = read_file(event_id, name).strip()
        if t:
            parts.append(f"## {name}\n{t}")
    p = read(event_id)
    if p:
        parts.append("## prep.json answers (technical first)\n" + "\n".join(
            f"Q ({q.get('kind', '')}): {q.get('q', '')}\nA: {q.get('a', '')}\nSource: {q.get('source', '')}" for q in p.get("questions") or []))
    return "\n\n".join(parts)[:limit]


def card(event_id: str) -> dict | None:
    """The Eagle Eye card format (docs/prep-folder.md): what the Architect's page reads."""
    p = read(event_id)
    if not p:
        return None
    return {"event_id": event_id, "venue": p.get("venue"), "title": p.get("title"), "when": (p.get("interview") or {}).get("when"),
            "built": p.get("built"), "refreshed": p.get("refreshed"),
            "questions": [{"q": q.get("q"), "a": q.get("a"), "kind": q.get("kind"), "source": q.get("source")} for q in p.get("questions") or []]}


def delete(event_id: str) -> None:
    import shutil
    shutil.rmtree(folder(event_id), ignore_errors=True)
