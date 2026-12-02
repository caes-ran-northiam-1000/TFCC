"""Web article adapter (standard library only).

Extracts the main article text from HTML. If the page has an <article> or <main>
element with enough text, only that is used. Otherwise the body is used, minus
navigation, scripts and forms. For higher-accuracy extraction on messy pages,
install trafilatura and use from_trafilatura() (not tested in this build).
"""

from __future__ import annotations

import re
from datetime import date
from html.parser import HTMLParser

from ..model import Block, Document, content_hash


class ExtractionError(Exception):
    """The page has no usable article text (blocked, paywalled, or not an article)."""


SKIP_TAGS = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form",
             "button", "svg", "iframe", "template", "select", "option", "label", "figure"}
TEXT_BLOCKS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "blockquote", "pre"}
MAIN_TAGS = {"article", "main"}
MIN_MAIN_WORDS = 50

BOILERPLATE_RE = re.compile(
    r"cookie|subscribe|newsletter|share this|related (articles|posts|stories)|sign up|"
    r"advertisement|follow us|read more|all rights reserved|privacy policy|log in|"
    r"create account|skip to (main )?content",
    re.I,
)


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.meta: dict[str, str] = {}
        self.main_blocks: list[tuple[str, int, str]] = []
        self.all_blocks: list[tuple[str, int, str]] = []
        self._skip = 0
        self._main_depth = 0
        self._in_title = False
        self._block: str | None = None
        self._level = 0
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key and a.get("content"):
                self.meta.setdefault(key, a["content"])
        elif tag == "time" and a.get("datetime") and "published" not in self.meta:
            self.meta["published"] = a["datetime"]
        if tag in SKIP_TAGS:
            self._skip += 1
        if tag in MAIN_TAGS:
            self._main_depth += 1
        if tag in TEXT_BLOCKS:
            self._flush()
            self._block = tag
            self._level = int(tag[1]) if tag[0] == "h" and tag[1:].isdigit() else 0
        elif tag == "blockquote":
            self._flush()

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in SKIP_TAGS and self._skip:
            self._skip -= 1
        if tag in MAIN_TAGS and self._main_depth:
            self._main_depth -= 1
        if tag in TEXT_BLOCKS:
            self._flush()

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self._skip or self._block is None:
            return
        self._buf.append(data)

    def _flush(self) -> None:
        if self._block is None:
            return
        text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
        kind = "heading" if self._block.startswith("h") else (
            "quote" if self._block == "blockquote" else "paragraph")
        if text:
            entry = (kind, self._level, text)
            self.all_blocks.append(entry)
            if self._main_depth:
                self.main_blocks.append(entry)
        self._buf = []
        self._block = None
        self._level = 0


def _words(blocks) -> int:
    return sum(len(text.split()) for _, _, text in blocks)


def parse_html(html: str, url: str = "", retrieved: str | None = None) -> Document:
    """HTML to a Document with heading, paragraph and quote blocks. Raises ExtractionError."""
    p = _Extractor()
    p.feed(html)
    p.close()
    chosen = p.main_blocks if _words(p.main_blocks) >= MIN_MAIN_WORDS else p.all_blocks
    blocks = [
        Block(kind=k, text=t, level=lvl, anchor=i)
        for i, (k, lvl, t) in enumerate(chosen)
        if not BOILERPLATE_RE.search(t) or len(t.split()) > 15
    ]
    if sum(len(b.text.split()) for b in blocks) < MIN_MAIN_WORDS:
        raise ExtractionError("no article text found (the page may be blocked, paywalled, or not an article)")

    meta = p.meta
    title = meta.get("og:title") or meta.get("twitter:title") or p.title.strip()
    author = meta.get("author") or meta.get("article:author") or meta.get("citation_author") or ""
    published = (meta.get("article:published_time") or meta.get("datepublished")
                 or meta.get("published") or meta.get("citation_publication_date") or "")
    site = meta.get("og:site_name") or ""
    text = "\n\n".join(b.text for b in blocks)
    return Document(
        title=title.strip(),
        authors=[author] if author else [],
        source_url=url,
        source_type="web",
        source_name=site or _host(url),
        retrieved=retrieved or date.today().isoformat(),
        published=_iso_date(published),
        blocks=blocks,
        raw_hash=content_hash(text),
    )


def _host(url: str) -> str:
    m = re.match(r"https?://([^/]+)", url)
    return m.group(1).removeprefix("www.") if m else ""


def _iso_date(value: str) -> str:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", value or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def from_trafilatura(html: str, url: str = "") -> Document:  # pragma: no cover - needs trafilatura
    import trafilatura  # type: ignore

    md = trafilatura.extract(html, url=url, output_format="markdown") or ""
    blocks = [Block(kind="paragraph", text=p.strip()) for p in md.split("\n\n") if p.strip()]
    if not blocks:
        raise ExtractionError("trafilatura found no article text")
    return Document(source_url=url, source_type="web", blocks=blocks,
                    raw_hash=content_hash("\n".join(b.text for b in blocks)),
                    retrieved=date.today().isoformat())
