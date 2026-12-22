"""state_store.py: Eagle Live's state (queue, calls, packs, prep) behind one interface, off the local disk of one box.

Spec 006 T004. The server reads and writes `queue`, `calls`, `packs` and `prep` only through a Store:

    store.get(ns, key)  -> text | None        store.put(ns, key, text)     (atomic: a reader never sees half a write)
    store.delete(ns, key)                     store.keys(ns) -> [key]      store.mtime(ns, key) -> float | None

Backends (EAGLE_LIVE_STATE_BACKEND):
  local  (default)  files under DATA, byte-for-byte the layout the server used before: queue.json, calls.json, prep/<venue>.json
                    (namespace `packs`: the interview packs); namespace `prep` (spec 004's per-call prep files) is DATA/call-prep/<key>.
  gcs               one object per key in a Cloud Storage bucket (EAGLE_LIVE_STATE_BUCKET, optional EAGLE_LIVE_STATE_PREFIX), through the
                    JSON API with an access token from the metadata server (Cloud Run) or EAGLE_LIVE_GCS_TOKEN. No SDK, stdlib only.
Postgres is the same four methods over a `state(ns, key, body, mtime)` table; add it as a third class when a calendar-free reason appears.

Prior art: the 12-factor "backing services" rule and Cloud Run's stateless-container model (state in Cloud Storage), with the
object-store interface of fsspec/Flask-Caching stores (get/put/delete/keys). Copy, no new design.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Protocol

NAMESPACES = ("queue", "calls", "packs", "prep")
_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _check(ns: str, key: str) -> None:
    if ns not in NAMESPACES:
        raise ValueError(f"unknown namespace {ns!r}")
    if not _KEY.match(key) or ".." in key:
        raise ValueError(f"bad key {key!r}")


class Store(Protocol):
    def get(self, ns: str, key: str) -> str | None: ...
    def put(self, ns: str, key: str, text: str) -> None: ...
    def delete(self, ns: str, key: str) -> None: ...
    def keys(self, ns: str) -> list[str]: ...
    def mtime(self, ns: str, key: str) -> float | None: ...


class LocalStore:
    """Files under `root` (the server's DATA). queue/calls are single files in root; packs and prep are root/<ns>/<key>."""
    SINGLE = {"queue": "queue.json", "calls": "calls.json"}

    def __init__(self, root: Path, dirs: dict[str, Path] | None = None):
        self.root = Path(root)
        # packs keep their old directory, DATA/prep; a namespace the server was told elsewhere (EAGLE_LIVE_PREP_DIR) comes in `dirs`
        self.dirs = {"packs": self.root / "prep", "prep": self.root / "call-prep", **(dirs or {})}

    def path(self, ns: str, key: str) -> Path:
        _check(ns, key)
        if ns in self.SINGLE:
            return self.root / self.SINGLE[ns] if key == "main" else self.root / f"{ns}-{key}.json"
        return self.dirs[ns] / key

    def get(self, ns, key):
        try:
            return self.path(ns, key).read_text()
        except OSError:
            return None

    def put(self, ns, key, text):
        p = self.path(ns, key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
        try:
            mode = p.stat().st_mode & 0o777
        except OSError:
            mode = 0o644
        tmp.write_text(text)
        os.chmod(tmp, mode)
        os.replace(tmp, p)

    def delete(self, ns, key):
        try:
            self.path(ns, key).unlink()
        except OSError:
            pass

    def keys(self, ns):
        if ns in self.SINGLE:
            return ["main"] if self.path(ns, "main").is_file() else []
        d = self.dirs[ns]
        return sorted(p.name for p in d.iterdir() if p.is_file() and not p.name.startswith(".")) if d.is_dir() else []

    def mtime(self, ns, key):
        try:
            return self.path(ns, key).stat().st_mtime
        except OSError:
            return None


class GcsStore:
    """Cloud Storage JSON API, stdlib only. Object name: [prefix/]<ns>/<key>. A write is one atomic object upload."""
    API = "https://storage.googleapis.com"
    META = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"

    def __init__(self, bucket: str, prefix: str = "", token: str | None = None, api: str | None = None, timeout: float = 10.0):
        if not bucket:
            raise ValueError("EAGLE_LIVE_STATE_BUCKET is required for the gcs backend")
        self.bucket, self.prefix, self.timeout = bucket, prefix.strip("/"), timeout
        self.api = (api or self.API).rstrip("/")
        self._token, self._tok_exp = token, (float("inf") if token else 0.0)

    def _auth(self) -> dict:
        if time.time() > self._tok_exp - 60:
            req = urllib.request.Request(self.META, headers={"Metadata-Flavor": "Google"})
            with urllib.request.urlopen(req, timeout=3) as r:
                d = json.load(r)
            self._token, self._tok_exp = d["access_token"], time.time() + int(d.get("expires_in", 300))
        return {"Authorization": f"Bearer {self._token}"} if self._token else {}

    def _name(self, ns, key):
        _check(ns, key)
        return "/".join(x for x in (self.prefix, ns, key) if x)

    def _call(self, method, url, data=None, headers=None):
        req = urllib.request.Request(url, data=data, method=method, headers={**self._auth(), **(headers or {})})
        return urllib.request.urlopen(req, timeout=self.timeout)

    def get(self, ns, key):
        url = f"{self.api}/storage/v1/b/{self.bucket}/o/{urllib.parse.quote(self._name(ns, key), safe='')}?alt=media"
        try:
            with self._call("GET", url) as r:
                return r.read().decode()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise

    def put(self, ns, key, text):
        url = f"{self.api}/upload/storage/v1/b/{self.bucket}/o?uploadType=media&name={urllib.parse.quote(self._name(ns, key), safe='')}"
        with self._call("POST", url, text.encode(), {"Content-Type": "application/json"}):
            pass

    def delete(self, ns, key):
        url = f"{self.api}/storage/v1/b/{self.bucket}/o/{urllib.parse.quote(self._name(ns, key), safe='')}"
        try:
            with self._call("DELETE", url):
                pass
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise

    def keys(self, ns):
        _check(ns, "x")
        pre = "/".join(x for x in (self.prefix, ns) if x) + "/"
        out, tok = [], ""
        while True:
            url = f"{self.api}/storage/v1/b/{self.bucket}/o?prefix={urllib.parse.quote(pre, safe='')}&fields=items(name),nextPageToken" + (f"&pageToken={tok}" if tok else "")
            with self._call("GET", url) as r:
                d = json.load(r)
            out += [i["name"][len(pre):] for i in d.get("items", []) if "/" not in i["name"][len(pre):]]
            tok = d.get("nextPageToken", "")
            if not tok:
                return sorted(out)

    def mtime(self, ns, key):
        url = f"{self.api}/storage/v1/b/{self.bucket}/o/{urllib.parse.quote(self._name(ns, key), safe='')}?fields=updated"
        try:
            with self._call("GET", url) as r:
                u = json.load(r)["updated"]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise
        from datetime import datetime
        return datetime.fromisoformat(u.replace("Z", "+00:00")).timestamp()


def make_store(data: Path, env: dict | None = None, dirs: dict[str, Path] | None = None) -> Store:
    e = os.environ if env is None else env
    kind = (e.get("EAGLE_LIVE_STATE_BACKEND") or "local").lower()
    if kind == "local":
        return LocalStore(data, dirs)
    if kind == "gcs":
        return GcsStore(e.get("EAGLE_LIVE_STATE_BUCKET", ""), e.get("EAGLE_LIVE_STATE_PREFIX", ""), e.get("EAGLE_LIVE_GCS_TOKEN") or None,
                        e.get("EAGLE_LIVE_GCS_API") or None)
    raise ValueError(f"EAGLE_LIVE_STATE_BACKEND={kind!r}: local or gcs")
