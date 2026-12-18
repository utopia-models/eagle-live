"""Public web access for the company-first prep stages (UTO-23053): search and page fetch, each cached on disk.
Injected (`Web`) so tests run offline. Search = DuckDuckGo's HTML endpoint (no key); a fetch strips tags to plain text.
Nothing here sends the user's profile anywhere: queries carry only the company, role and question text."""
from __future__ import annotations

import hashlib
import html
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

TTL = 7 * 86400
UA = "Mozilla/5.0 (compatible; eagle-live-prep/1.0)"


def plain(raw: str) -> str:
    t = re.sub(r"(?is)<(script|style|noscript|svg|header|footer|nav)\b.*?</\1>", " ", raw)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


class Web:
    def __init__(self, cache: Path | None = None, ttl: int = TTL):
        self.cache, self.ttl = cache, ttl

    def _get(self, key: str):
        if not self.cache:
            return None
        f = self.cache / (hashlib.sha1(key.encode()).hexdigest() + ".json")
        try:
            d = json.loads(f.read_text())
            return d["v"] if time.time() - d["t"] < self.ttl else None
        except (OSError, ValueError, KeyError):
            return None

    def _put(self, key: str, v) -> None:
        if not self.cache:
            return
        self.cache.mkdir(parents=True, exist_ok=True)
        (self.cache / (hashlib.sha1(key.encode()).hexdigest() + ".json")).write_text(json.dumps({"t": time.time(), "v": v}))

    def search(self, query: str, n: int = 4) -> list[dict]:
        """-> [{url, title}] for a web query, [] on any failure (a missing source is reported as missing, never invented)."""
        if (c := self._get("s:" + query)) is not None:
            return c[:n]
        out = self._ddg(query) or self._bing(query)
        if out:
            self._put("s:" + query, out)
        return out[:n]

    def github_search(self, query: str, n: int = 3) -> list[dict]:
        """GitHub repositories matching the query (interview-answer repos), most starred first, via the public API."""
        if (c := self._get("g:" + query)) is not None:
            return c[:n]
        try:
            d = json.loads(self._read("https://api.github.com/search/repositories?per_page=%d&sort=stars&q=%s" % (n, urllib.parse.quote(query))))
        except Exception:  # noqa: BLE001
            return []
        out = [{"url": i["html_url"], "title": i.get("description") or i["full_name"]} for i in d.get("items", []) if i.get("html_url")]
        if out:
            self._put("g:" + query, out)
        return out[:n]

    @staticmethod
    def _read(url: str) -> str:
        return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=12).read().decode("utf-8", "replace")

    def _ddg(self, query: str) -> list[dict]:
        try:
            raw = self._read("https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query))
        except Exception:  # noqa: BLE001
            return []
        out = []
        for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', raw, re.S):
            u = html.unescape(m.group(1))
            q = urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get("uddg")
            u = q[0] if q else u
            if u.startswith("http") and not any(o["url"] == u for o in out):
                out.append({"url": u, "title": plain(m.group(2))[:160]})
        return out

    def _bing(self, query: str) -> list[dict]:
        try:
            raw = self._read("https://www.bing.com/search?q=" + urllib.parse.quote(query))
        except Exception:  # noqa: BLE001
            return []
        out = []
        for m in re.finditer(r'<li class="b_algo"[^>]*>.*?<h2[^>]*><a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', raw, re.S):
            u = html.unescape(m.group(1))
            q = urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get("u")
            if q and q[0].startswith("a1"):   # bing's redirect wraps the real url as base64 after 'a1'
                import base64
                try:
                    u = base64.urlsafe_b64decode(q[0][2:] + "=" * (-len(q[0][2:]) % 4)).decode()
                except Exception:  # noqa: BLE001
                    continue
            if u.startswith("http") and not any(o["url"] == u for o in out):
                out.append({"url": u, "title": plain(m.group(2))[:160]})
        return out

    def fetch(self, url: str, limit: int = 6000) -> str:
        """-> the page as plain text ('' on failure). Reddit threads are read through their public .json."""
        if (c := self._get("f:" + url)) is not None:
            return c[:limit]
        try:
            if re.match(r"https?://(?:www\.|old\.)?reddit\.com/r/[^/]+/comments/", url):
                try:
                    d = json.loads(self._read(url.split("?")[0].rstrip("/") + ".json"))
                except Exception:  # noqa: BLE001 - reddit refuses some hosts' .json: read the old.reddit page instead
                    return self.fetch(re.sub(r"//(?:www\.)?reddit\.com", "//old.reddit.com", url).replace("old.old.", "old."), limit) if "old.reddit" not in url else ""
                parts = []

                def walk(x):
                    if isinstance(x, dict):
                        for k in ("title", "selftext", "body"):
                            if isinstance(x.get(k), str) and x[k]:
                                parts.append(x[k])
                        for v in x.values():
                            walk(v)
                    elif isinstance(x, list):
                        for v in x:
                            walk(v)
                walk(d)
                text = re.sub(r"\s+", " ", " ".join(parts))
            elif (g := re.match(r"https://github\.com/([\w.-]+/[\w.-]+)/?$", url)):
                req = urllib.request.Request("https://api.github.com/repos/%s/readme" % g.group(1), headers={"User-Agent": UA, "Accept": "application/vnd.github.raw"})
                text = re.sub(r"<[^>]+>|[#*`>|]+", " ", urllib.request.urlopen(req, timeout=15).read(600_000).decode("utf-8", "replace"))
                text = re.sub(r"\s+", " ", text).strip()
            else:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                resp = urllib.request.urlopen(req, timeout=15)
                text = plain(resp.read(600_000).decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001
            return ""
        if text:
            self._put("f:" + url, text[:20000])
        return text[:limit]
