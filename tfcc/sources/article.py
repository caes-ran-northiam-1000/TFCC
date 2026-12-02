"""Article extraction with fallbacks.

Order: trafilatura (best main-content extraction) -> built-in stdlib parser ->
readability-lxml. Each is optional except the stdlib parser. The first one that
yields enough text wins, and the chosen extractor is recorded in the document's
history, so you can see how any document was extracted.

Only the stdlib parser and the fallback logic are tested against a real page
here. The trafilatura and readability paths are written against their documented
APIs but could not be run in this build, because the package index was unreachable.
"""

from __future__ import annotations

import json
import re
from datetime import date

from ..model import Block, Document, content_hash
from .web import ExtractionError, MIN_MAIN_WORDS, parse_html

DEFAULT_CHAIN = ("trafilatura", "stdlib", "readability")


def _iso(value: str) -> str:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", value or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def _blocks_from_markdown(md: str) -> list[Block]:
    """Markdown body from trafilatura: headings, quotes, list items and paragraphs."""
    blocks: list[Block] = []
    for chunk in re.split(r"\n\s*\n", md):
        chunk = chunk.strip()
        if not chunk:
            continue
        h = re.match(r"^(#{1,6})\s+(.*)$", chunk)
        if h and "\n" not in chunk:
            blocks.append(Block(kind="heading", level=len(h.group(1)), text=h.group(2).strip()))
        elif chunk.startswith(">"):
            blocks.append(Block(kind="quote", text=re.sub(r"^>\s?", "", chunk, flags=re.M).replace("\n", " ")))
        elif re.match(r"^[-*+]\s", chunk):
            items = [re.sub(r"^[-*+]\s+", "", ln).strip() for ln in chunk.split("\n") if ln.strip()]
            blocks.extend(Block(kind="list", text=i) for i in items if i)
        else:
            blocks.append(Block(kind="paragraph", text=" ".join(chunk.split())))
    return blocks


def _from_trafilatura(html: str, url: str, retrieved: str | None) -> Document:
    import trafilatura  # type: ignore  # ImportError means "not installed"

    meta_raw = trafilatura.extract(html, url=url or None, output_format="json",
                                   with_metadata=True, include_comments=False,
                                   include_tables=True)
    if not meta_raw:
        raise ExtractionError("trafilatura found no article text")
    meta = json.loads(meta_raw)
    md = trafilatura.extract(html, url=url or None, output_format="markdown",
                             include_comments=False, include_tables=True) or ""
    blocks = _blocks_from_markdown(md)
    if sum(len(b.text.split()) for b in blocks) < MIN_MAIN_WORDS:
        # Markdown body was empty or unusable: fall back to the plain text from the metadata call.
        blocks = [Block(kind="paragraph", text=p.strip())
                  for p in (meta.get("text") or "").split("\n") if p.strip()]
    text = "\n\n".join(b.text for b in blocks)
    return Document(
        title=str(meta.get("title") or ""),
        authors=[str(meta["author"])] if meta.get("author") else [],
        source_url=url,
        source_type="web",
        source_name=str(meta.get("sitename") or meta.get("hostname") or ""),
        retrieved=retrieved or date.today().isoformat(),
        published=_iso(str(meta.get("date") or "")),
        blocks=blocks,
        raw_hash=content_hash(text),
    )


def _from_readability(html: str, url: str, retrieved: str | None) -> Document:
    from readability import Document as Readable  # type: ignore

    r = Readable(html)
    doc = parse_html(r.summary(), url=url, retrieved=retrieved)
    if not doc.title:
        doc.title = r.short_title() or ""
    return doc


def extract_article(html: str, url: str = "", retrieved: str | None = None,
                    chain: tuple[str, ...] = DEFAULT_CHAIN) -> Document:
    """Return the first extraction that yields enough text. Raises ExtractionError with every reason."""
    reasons: list[str] = []
    for name in chain:
        try:
            if name == "trafilatura":
                doc = _from_trafilatura(html, url, retrieved)
            elif name == "stdlib":
                doc = parse_html(html, url=url, retrieved=retrieved)
            elif name == "readability":
                doc = _from_readability(html, url, retrieved)
            else:
                raise ValueError(f"unknown extractor {name!r}")
        except ImportError:
            reasons.append(f"{name}: not installed")
            continue
        except ExtractionError as exc:
            reasons.append(f"{name}: {exc}")
            continue
        except Exception as exc:  # noqa: BLE001 - a bad page must not stop the batch
            reasons.append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        if doc.word_count >= MIN_MAIN_WORDS:
            doc.extra["extractor"] = name
            doc.history.append({"stage": "extract", "extractor": name})
            return doc
        reasons.append(f"{name}: only {doc.word_count} words")
    raise ExtractionError("no usable article text (" + "; ".join(reasons) + ")")
