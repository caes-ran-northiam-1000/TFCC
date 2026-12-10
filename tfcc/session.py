"""Studio session helpers: fetch, clean, store and render documents for the GUI.

Qt-free, so the same calls can be tested headlessly and reused outside the app.
The GUI (studio.py) and the CLI both go through these functions.
"""

from __future__ import annotations

import copy
import json
import re
from datetime import date
from pathlib import Path

from . import citations, config, diffview, exporters, quality
from . import render as _render
from . import rama_schema
from . import summarize, topics
from .cli import load_source
from .corpus_tools import to_jsonl
from .library import Library
from .model import Block, Document, content_hash
from .pipeline import PRESETS, clean_document
from .sources import files

QUARANTINE_COLLECTION = "needs-review"

HTTP_CACHE = Path.home() / ".tfcc" / "http"


def settings(path: str | Path | None = None) -> dict:
    """Merged tfcc settings (defaults + ~/.tfcc/config.toml)."""
    return config.load(path)


def library_path(cfg: dict | None = None) -> Path:
    return Path((cfg or settings())["library_path"])


def open_library(path: str | Path | None = None, cfg: dict | None = None) -> Library:
    return Library(path or library_path(cfg))


# -- fetch and clean ---------------------------------------------------------

def fetch_document(source: str, *, cache_dir: str | Path | None = None,
                    attach_rama: bool = True) -> Document:
    """Fetch a URL, file, feed item or folder through the source registry.

    Returns the raw Document; call clean_document (or clean_copy) to clean it.

    Args:
        source: The URL, file path, or other source identifier
        cache_dir: Optional cache directory for HTTP requests
        attach_rama: If True, attach Rama schema metadata to the document
    """
    doc = load_source(source, Path(cache_dir) if cache_dir else HTTP_CACHE)
    if attach_rama:
        rama_schema.attach_rama_schema_to_document(doc)
    return doc


_ENVELOPE_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)
_TS_RE = re.compile(r"^\[(\d{1,2}):(\d{2})(?::(\d{2}))?\]\s?(.*)$")


def _envelope_meta(doc: Document) -> dict:
    """All provenance fields a re-clean needs, as a flat dict."""
    return {
        "tfcc_raw": 1,
        "title": doc.title,
        "authors": doc.authors,
        "source_url": doc.source_url,
        "source_type": doc.source_type,
        "source_name": doc.source_name,
        "retrieved": doc.retrieved,
        "published": doc.published,
        "licence": doc.licence,
        "language": doc.language,
        "transcript_type": doc.transcript_type,
        "tags": doc.tags,
    }


def _blocks_body(doc: Document) -> str:
    """Human-readable raw body: [HH:MM:SS] prefixes keep timestamps editable."""
    lines: list[str] = []
    for b in doc.blocks:
        text = (b.text or "").strip("\n")
        if not text:
            continue
        if b.start is not None:
            h = int(b.start // 3600)
            m = int((b.start % 3600) // 60)
            sec = int(b.start % 60)
            stamp = f"[{h:02d}:{m:02d}:{sec:02d}]" if h else f"[{m:02d}:{sec:02d}]"
            text = f"{stamp} {text}"
        lines.append(text)
    return "\n".join(lines)


def raw_envelope(doc: Document) -> str:
    """Self-contained raw text: YAML metadata + timestamped body.

    paste_document() parses this back into a full Document, so re-cleaning
    with any preset regenerates the complete output — titles, links,
    channel/author, citations — without refetching.
    """
    import yaml
    meta = {k: v for k, v in _envelope_meta(doc).items() if v not in ("", [], None)}
    body = _blocks_body(doc) or doc.text
    return "---\n" + yaml.safe_dump(meta, sort_keys=False,
                                   allow_unicode=True).rstrip() + "\n---\n" + body


def _parse_envelope(text: str) -> tuple[dict, str] | None:
    m = _ENVELOPE_RE.match(text)
    if not m:
        return None
    try:
        import yaml
        meta = yaml.safe_load(m.group(1))
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(meta, dict):
        return None
    # strict envelope, or a previously rendered doc's front matter
    # (title/source/...) — lets cleaned markdown be re-cleaned cleanly
    if meta.get("tfcc_raw") != 1 and not (
            meta.get("title") or meta.get("source")):
        return None
    body = m.group(2).strip()
    # drop a leading "# <title>" heading so it isn't duplicated downstream
    t = str(meta.get("title") or "").strip()
    if t:
        body = re.sub(r"^#\s+" + re.escape(t) + r"\s*\n+", "", body, count=1)
    # drop our own rendered "## Citation" tail — it's regenerated, not content
    body = re.split(r"\n##\s+Citation\b", body, maxsplit=1)[0].rstrip()
    return meta, body


def _blocks_from_body(body: str) -> list[Block]:
    """Rebuild blocks from the envelope body, restoring [M:SS]/[H:MM:SS] starts."""
    blocks: list[Block] = []
    current: Block | None = None
    for line in body.splitlines():
        ts = _TS_RE.match(line)
        if ts:
            a, b, c, rest = ts.groups()
            # [M:SS] -> a=minutes b=seconds; [H:MM:SS] -> a=h b=m c=s
            if c is None:
                start = int(a) * 60 + int(b)
            else:
                start = int(a) * 3600 + int(b) * 60 + int(c)
            current = Block(kind="caption", text=rest.strip(), start=float(start))
            blocks.append(current)
        elif line.strip():
            if current is not None:
                current.text += "\n" + line.rstrip()
            else:
                current = Block(kind="caption", text=line.strip())
                blocks.append(current)
        else:
            current = None
    return blocks or [Block(kind="caption", text=body.strip())]


def paste_document(text: str, name: str = "pasted") -> Document:
    """Pasted text as a Document. A tfcc raw envelope restores full
    provenance (title, url, channel, timestamps); plain text becomes one
    caption block so the caption pipeline applies."""
    text = (text or "").strip()
    if not text:
        raise ValueError("nothing to clean")
    env = _parse_envelope(text)
    if env is not None:
        meta, body = env
        if not body:
            raise ValueError("nothing to clean")
        doc = Document(
            title=str(meta.get("title") or name),
            authors=list(meta.get("authors") or
                         ([meta["author"]] if meta.get("author") else [])),
            source_url=str(meta.get("source_url") or meta.get("url") or ""),
            source_type=str(meta.get("source_type") or "text"),
            source_name=str(meta.get("source_name") or meta.get("source") or ""),
            retrieved=str(meta.get("retrieved") or date.today().isoformat()),
            published=str(meta.get("published") or ""),
            licence=str(meta.get("licence") or ""),
            language=str(meta.get("language") or ""),
            transcript_type=str(meta.get("transcript_type") or ""),
            tags=list(meta.get("tags") or []),
            blocks=_blocks_from_body(body),
        )
        doc.raw_hash = content_hash(body)
        doc.extra["raw_text"] = body
        doc.extra["raw_envelope"] = text
        return doc
    return Document(
        title=name,
        source_type="text",
        source_name=name,
        retrieved=date.today().isoformat(),
        blocks=[Block(kind="caption", text=text)],
        raw_hash=content_hash(text),
    )


def mark_raw(doc: Document) -> Document:
    """Remember the pre-cleaning text so the diff view can show what cleaning removed."""
    doc.extra["raw_text"] = doc.text
    return doc


def clean_copy(doc: Document, preset: str = "default", attach_rama: bool = True) -> tuple[Document, str]:
    """Return (cleaned copy, raw text). The input document is not modified.

    Args:
        doc: The Document to clean
        preset: The cleaning preset to use
        attach_rama: If True, attach Rama schema metadata to the cleaned document
    """
    work = copy.deepcopy(doc)
    raw = work.text
    work.extra["raw_text"] = raw
    clean_document(work, preset=preset)
    if attach_rama:
        rama_schema.attach_rama_schema_to_document(work)
    return work, raw


def clean_in_place(doc: Document, preset: str = "default", attach_rama: bool = True) -> Document:
    """Clean a Document and keep its raw text for the diff view. Returns doc.

    Args:
        doc: The Document to clean
        preset: The cleaning preset to use
        attach_rama: If True, attach Rama schema metadata to the cleaned document
    """
    mark_raw(doc)
    clean_document(doc, preset=preset)
    if attach_rama:
        rama_schema.attach_rama_schema_to_document(doc)
    return doc


def clean_processor(preset: str = "default"):
    """corpus.run_batch processor: clean and keep raw text for diffs."""
    def process(doc: Document) -> Document:
        return clean_in_place(doc, preset=preset)
    return process


# -- render, cite, inspect ----------------------------------------------------

def render(doc: Document, *, style: str | None = "apa", markdown: bool = True) -> str:
    if markdown:
        return _render.render_markdown(doc, citation_style=style)
    return _render.render_text(doc, citation_style=style)


def citation(doc: Document, style: str = "apa") -> tuple[str, list[str]]:
    """(citation text, missing fields)."""
    return citations.format_citation(doc, style)


def citation_export(doc: Document, fmt: str) -> str:
    out = citations.export(doc, fmt)
    if isinstance(out, str):
        return out
    return json.dumps(out, indent=2, ensure_ascii=False) + "\n"


def diff_html(doc: Document) -> str | None:
    """Standalone HTML diff of raw vs cleaned text, or None when no raw text was kept."""
    raw = doc.extra.get("raw_text")
    if not raw:
        return None
    return diffview.to_html(raw, doc.text)


def quality_text(doc: Document) -> str:
    return quality.to_text(quality.assess(doc))


def history_text(doc: Document) -> str:
    lines = []
    for entry in doc.history:
        parts = [f"{k}={v}" for k, v in entry.items() if k != "stage"]
        lines.append(f"- {entry.get('stage', '?')}" + (f"  ({', '.join(parts)})" if parts else ""))
    return "\n".join(lines) + ("\n" if lines else "")


# -- export --------------------------------------------------------------------

def export_document(doc: Document, path: str | Path, fmt: str = "md",
                    style: str = "apa") -> Path:
    """Write a library document as md, txt, jsonl, epub or docx."""
    path = Path(path)
    if fmt == "epub":
        exporters.to_epub(doc, path)
    elif fmt == "docx":
        exporters.to_docx(doc, path)
    elif fmt == "jsonl":
        path.write_text(to_jsonl([doc]), encoding="utf-8")
    else:
        text = render(doc, style=style, markdown=(fmt == "md"))
        path.write_text(text, encoding="utf-8")
    return path


def preset_names() -> list[str]:
    return sorted(PRESETS)


# -- annotate, store, review -------------------------------------------------

def annotate(doc: Document, *, summarize_doc: bool = True) -> Document:
    """Add summary, key phrases, topics and entities to doc.extra. Returns doc."""
    if summarize_doc:
        summarize.annotate(doc)
    topics.annotate(doc)
    return doc


def store_document(doc: Document, lib: Library, *, tags: list[str] | None = None,
                   quarantine: bool = True) -> tuple[str, bool, list[str]]:
    """Annotate and store a document. Returns (id, added, quality flags).

    With quarantine=True a document whose quality report has flags lands in the
    "needs-review" collection so bad cleans surface instead of hiding.
    """
    annotate(doc)
    flags = quality.assess(doc).flags
    severe = any("low word retention" in f or "empty document" in f for f in flags)
    doc_id, added = lib.add(doc)
    if added and tags:
        lib.tag(doc_id, *tags)
    if added and quarantine and severe:
        lib.add_to_collection(QUARANTINE_COLLECTION, doc_id)
    return doc_id, added, flags


def review_queue(lib: Library, days: int = 30, limit: int = 50) -> list[dict]:
    return lib.review_queue(days=days, limit=limit)


def record_read(lib: Library, doc_id: str) -> None:
    lib.record_read(doc_id)


# -- Rama schema export -------------------------------------------------------

def export_rama_schema(doc: Document, path: str | Path, **kwargs) -> Path:
    """Export a Document as Rama universal base schema JSON.

    Args:
        doc: The Document to export
        path: The output file path
        **kwargs: Additional arguments passed to document_to_rama_schema
                  (collection, kind, parent_record_id, extensions)

    Returns:
        The output path
    """
    path = Path(path)
    text = rama_schema.rama_schema_to_json(doc, **kwargs)
    path.write_text(text, encoding="utf-8")
    return path
