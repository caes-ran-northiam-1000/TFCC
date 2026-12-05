"""Batch processing: inputs, a resumable manifest, per-domain rate limits, retries, and outputs.

A failed item is recorded with its reason and never stops the batch. Re-running
the same batch skips items already done, so an interrupted run resumes.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.parse
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .model import Document
from .render import (render_markdown, render_text, render_wikipedia,
                     render_youtube_auto2, stable_filename)
from .web_access import PermanentError, TransientError

# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

def plan_inputs(source: str) -> list[str]:
    """A single URL, a URL list (.txt), a sitemap (.xml), or a folder of files."""
    p = Path(source)
    if source.startswith(("http://", "https://")):
        return [source]
    if p.is_dir():
        return sorted(str(f) for f in p.iterdir() if f.is_file() and not f.name.startswith("."))
    text = p.read_text(encoding="utf-8", errors="replace")
    if "<rss" in text or "<feed" in text:
        return feed_links(text)
    if p.suffix.lower() == ".xml" or "<urlset" in text or "<sitemapindex" in text:
        import html as _html
        return [_html.unescape(u) for u in
                re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", text)]
    return [line.strip() for line in text.splitlines()
            if line.strip() and not line.strip().startswith("#")]


def feed_links(xml_text: str) -> list[str]:
    """Item links from an RSS 2.0 or Atom feed, in feed order, without duplicates."""
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml_text.encode("utf-8"))
    links: list[str] = []
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "item":  # RSS
            for child in el:
                if child.tag.rsplit("}", 1)[-1] == "link" and (child.text or "").strip():
                    links.append(child.text.strip())
        elif tag == "entry":  # Atom
            for child in el:
                if child.tag.rsplit("}", 1)[-1] == "link":
                    href = child.get("href", "")
                    if href and child.get("rel", "alternate") == "alternate":
                        links.append(href)
    seen: set[str] = set()
    return [l for l in links if not (l in seen or seen.add(l))]


def domain_of(item: str) -> str:
    if item.startswith(("http://", "https://")):
        return urllib.parse.urlsplit(item).netloc
    return "local"


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------

@dataclass
class Entry:
    input: str
    status: str = "pending"        # pending | done | failed
    doc_id: str = ""
    output: str = ""
    error: str = ""
    attempts: int = 0
    duplicate: bool = False
    finished: str = ""


class Manifest:
    """manifest.json in the corpus folder. Writes are atomic; a corrupt file is moved aside."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.entries: dict[str, Entry] = {}
        self._lock = threading.Lock()
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.entries = {k: Entry(**v) for k, v in raw.get("entries", {}).items()}
        except (json.JSONDecodeError, TypeError, OSError):
            self.path.replace(self.path.with_name(f"manifest.corrupt-{int(time.time())}.json"))
            self.entries = {}

    def ensure(self, inputs: list[str]) -> None:
        with self._lock:
            for item in inputs:
                self.entries.setdefault(item, Entry(input=item))

    def update(self, item: str, **fields) -> None:
        with self._lock:
            entry = self.entries[item]
            for k, v in fields.items():
                setattr(entry, k, v)
            self._save_locked()

    def _save_locked(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        payload = {"entries": {k: vars(v) for k, v in self.entries.items()}}
        tmp.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def save(self) -> None:
        with self._lock:
            self._save_locked()

    def counts(self) -> dict[str, int]:
        out = {"done": 0, "failed": 0, "pending": 0}
        for e in self.entries.values():
            out[e.status] = out.get(e.status, 0) + 1
        return out


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------

class DomainLimiter:
    """Spaces requests to the same domain at least `interval` seconds apart. Thread-safe."""

    def __init__(self, interval: float, clock=time.monotonic, sleep=time.sleep):
        self.interval = interval
        self.clock = clock
        self.sleep = sleep
        self._next: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, domain: str) -> None:
        with self._lock:
            now = self.clock()
            slot = max(now, self._next.get(domain, now))
            self._next[domain] = slot + self.interval
        delay = slot - now
        if delay > 0:
            self.sleep(delay)


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

@dataclass
class RunReport:
    done: int = 0
    failed: int = 0
    skipped: int = 0
    duplicates: int = 0
    failures: list[tuple[str, str]] = field(default_factory=list)


Fetcher = Callable[[str], Document]
Processor = Callable[[Document], Document]


def run_batch(inputs: list[str], *, manifest: Manifest, fetcher: Fetcher, out_dir: str | Path,
              processor: Processor | None = None, library=None, fmt: str = "md",
              citation_style: str = "apa", workers: int = 4, interval: float = 1.0,
              retries: int = 3, backoff: float = 2.0, force: bool = False,
              storer=None, cancel=None,
              on_saved: Callable[[str, Document], None] | None = None,
              sleep=time.sleep, clock=time.monotonic) -> RunReport:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    manifest.ensure(inputs)
    limiter = DomainLimiter(interval, clock=clock, sleep=sleep)
    report = RunReport()
    report_lock = threading.Lock()

    todo = [i for i in inputs if force or manifest.entries[i].status != "done"]
    report.skipped = len(inputs) - len(todo)

    def process(item: str) -> None:
        if cancel is not None and cancel():
            return  # leave the item pending for a later run
        limiter.wait(domain_of(item))
        attempts = 0
        while True:
            attempts += 1
            try:
                doc = fetcher(item)
                break
            except TransientError as exc:
                if attempts > retries:
                    _fail(item, f"gave up after {attempts} attempts: {exc}")
                    return
                if "429" in str(exc):
                    # rate-limit window: wait minutes, not seconds
                    sleep(min(60.0 * (2 ** (attempts - 1)), 300.0))
                else:
                    sleep(backoff * (2 ** (attempts - 1)))
            except PermanentError as exc:
                _fail(item, str(exc), attempts)
                return
            except Exception as exc:  # noqa: BLE001 - one bad item must not stop the batch
                _fail(item, f"{type(exc).__name__}: {exc}", attempts)
                return
        try:
            if processor:
                doc = processor(doc)
            if storer:
                doc_id, is_new = storer(doc)
            else:
                doc_id, is_new = (library.add(doc) if library else (doc.id, True))
            if fmt == "wiki":
                name = stable_filename(doc, "md")
                text = render_wikipedia(doc)
            elif fmt == "youtube_auto_2":
                name = stable_filename(doc, "md")
                text = render_youtube_auto2(doc)
            elif fmt == "paper":
                name = stable_filename(doc, "md")
                text = render_paper(doc)
            elif fmt == "web_auto_100":
                name = stable_filename(doc, "md")
                text = render_web_auto100(doc)
            elif fmt == "book_auto_100":
                name = stable_filename(doc, "md")
                text = render_book_auto100(doc)
            elif fmt == "podcast_auto_100":
                name = stable_filename(doc, "md")
                text = render_podcast_auto100(doc)
            elif fmt == "report_auto_100":
                name = stable_filename(doc, "md")
                text = render_report_auto100(doc)
            elif fmt == "primary_auto_100":
                name = stable_filename(doc, "md")
                text = render_primary_auto100(doc)
            elif fmt == "universal_auto_100":
                name = stable_filename(doc, "md")
                text = render_universal_auto100(doc)
            else:
                name = stable_filename(doc, "md" if fmt == "md" else "txt")
                text = (render_markdown(doc, citation_style=citation_style)
                        if fmt == "md"
                        else render_text(doc, citation_style=citation_style))
            (out / name).write_text(text, encoding="utf-8")
            manifest.update(item, status="done", doc_id=doc_id, output=name, error="",
                            attempts=attempts, duplicate=not is_new,
                            finished=time.strftime("%Y-%m-%dT%H:%M:%S"))
            with report_lock:
                report.done += 1
                report.duplicates += 0 if is_new else 1
            if on_saved:
                on_saved(item, doc)
        except Exception as exc:  # noqa: BLE001
            _fail(item, f"could not save: {type(exc).__name__}: {exc}", attempts)

    def _fail(item: str, reason: str, attempts: int = 0) -> None:
        manifest.update(item, status="failed", error=reason, attempts=attempts,
                        finished=time.strftime("%Y-%m-%dT%H:%M:%S"))
        with report_lock:
            report.failed += 1
            report.failures.append((item, reason))

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        list(pool.map(process, todo))
    manifest.save()
    write_index(out, manifest, inputs)
    return report


def write_index(out: str | Path, manifest: Manifest, inputs: list[str]) -> Path:
    """index.md linking every produced note, then the failures with their reasons."""
    out = Path(out)
    lines = ["# Corpus index", "", f"Items: {len(inputs)}", ""]
    ok = [manifest.entries[i] for i in inputs if manifest.entries[i].status == "done"]
    bad = [manifest.entries[i] for i in inputs if manifest.entries[i].status == "failed"]
    lines += ["## Documents", ""]
    for e in ok:
        dup = " (already in library)" if e.duplicate else ""
        lines.append(f"- [{e.output}]({urllib.parse.quote(e.output)}) — {e.input}{dup}")
    if not ok:
        lines.append("None.")
    lines += ["", "## Failed", ""]
    for e in bad:
        lines.append(f"- {e.input}: {e.error}")
    if not bad:
        lines.append("None.")
    path = out / "index.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def export_zip(out_dir: str | Path, zip_path: str | Path) -> Path:
    out = Path(out_dir)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file() and f.suffix != ".tmp" \
                    and not any(part.startswith(".") for part in f.relative_to(out).parts):
                z.write(f, f.relative_to(out))
    return Path(zip_path)
