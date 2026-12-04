"""Polite web access: an HTTP cache with conditional requests, and robots.txt rules.

Both take an injected `opener(url, headers) -> (status, headers, body_bytes)`, so the
network can be replaced in tests. The default opener is urllib.
"""

from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from pathlib import Path

USER_AGENT = "TFCC-Studio/2 (+personal text corpus tool)"


class TransientError(Exception):
    """Worth retrying: timeouts, 429, and 5xx."""


class PermanentError(Exception):
    """Not worth retrying: 4xx (other than 429), robots denial, or no usable text."""


def default_opener(url: str, headers: dict) -> tuple[int, dict, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in exc.headers.items()}, b""
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TransientError(f"network error: {exc}") from exc


def _check_status(url: str, status: int) -> None:
    if status == 429 or status >= 500:
        raise TransientError(f"HTTP {status} from {url}")
    if status in (401, 403):
        raise PermanentError(f"HTTP {status}: access denied (login or paywall?)")
    if status == 404 or status == 410:
        raise PermanentError(f"HTTP {status}: page not found")
    if status >= 400:
        raise PermanentError(f"HTTP {status} from {url}")


class HttpCache:
    """Stores bodies by URL. Revalidates with ETag and Last-Modified, so unchanged pages are not re-downloaded."""

    def __init__(self, directory: str | Path, opener=default_opener):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.opener = opener

    def _paths(self, url: str) -> tuple[Path, Path]:
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.dir / f"{key}.json", self.dir / f"{key}.body"

    def get(self, url: str) -> tuple[bytes, bool]:
        """Return (body, from_cache). Raises TransientError or PermanentError."""
        return self.get_with_meta(url)[:2]

    def get_with_meta(self, url: str) -> tuple[bytes, bool, str]:
        """Like get(), plus the declared charset ("" when unknown)."""
        meta_path, body_path = self._paths(url)
        headers = {}
        cached = None
        if meta_path.exists() and body_path.exists():
            cached = json.loads(meta_path.read_text(encoding="utf-8"))
            if cached.get("etag"):
                headers["If-None-Match"] = cached["etag"]
            if cached.get("last_modified"):
                headers["If-Modified-Since"] = cached["last_modified"]
        status, resp_headers, body = self.opener(url, headers)
        if status == 304 and cached is not None:
            cached_meta = json.loads(meta_path.read_text(encoding="utf-8"))
            return body_path.read_bytes(), True, cached_meta.get("charset", "")
        # Persist the declared charset so callers can decode correctly.
        charset = ""
        ctype = resp_headers.get("content-type", "")
        m = re.search(r"charset=([\w.-]+)", ctype, re.I)
        if m:
            charset = m.group(1)
        _check_status(url, status)
        meta = {"etag": resp_headers.get("etag", ""),
                "last_modified": resp_headers.get("last-modified", ""),
                "charset": charset}
        body_path.write_bytes(body)
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        return body, False, charset


class Robots:
    """robots.txt rules per site. 401/403 on robots.txt means disallowed; 404 means allowed."""

    def __init__(self, opener=default_opener, agent: str = "TFCC-Studio"):
        self.opener = opener
        self.agent = agent
        self._parsers: dict[str, urllib.robotparser.RobotFileParser | str] = {}

    def allowed(self, url: str) -> bool:
        parts = urllib.parse.urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._parsers:
            self._parsers[origin] = self._load(origin)
        rules = self._parsers[origin]
        if rules == "deny":
            return False
        if rules == "allow":
            return True
        return rules.can_fetch(self.agent, url)

    def crawl_delay(self, url: str) -> float:
        """Crawl-delay in seconds declared by robots.txt, or 0."""
        parts = urllib.parse.urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._parsers:
            self._parsers[origin] = self._load(origin)
        rules = self._parsers[origin]
        if rules in ("deny", "allow"):
            return 0.0
        try:
            return float(rules.crawl_delay(self.agent) or 0.0)
        except Exception:  # noqa: BLE001
            return 0.0

    def _load(self, origin: str):
        try:
            status, _, body = self.opener(f"{origin}/robots.txt", {})
        except TransientError:
            return "deny"  # cannot tell, so do not fetch; not cached as a permanent answer
        if status in (401, 403):
            return "deny"
        if status == 404 or status == 410:
            return "allow"
        if status >= 400:
            return "deny"
        parser = urllib.robotparser.RobotFileParser()
        parser.parse(body.decode("utf-8", "replace").splitlines())
        return parser
