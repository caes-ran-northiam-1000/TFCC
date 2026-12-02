"""Renderers: one Document to Markdown (with front matter) or plain text."""

from __future__ import annotations

import json
import textwrap

from .citations import format_citation
from .model import Document, slugify

TOC_MIN_WORDS = 1500
TOC_MIN_HEADINGS = 2


def stable_filename(doc: Document, ext: str = "md") -> str:
    """YYYY-MM-DD_channel_title-slug.ext. Undated items use the retrieval date."""
    date = (doc.published or doc.retrieved or "undated")[:10]
    name = doc.source_name or doc.source_type or "source"
    if doc.source_type in ("file", "docx", "pdf"):
        name = name.rsplit(".", 1)[0]  # "essay.md" -> "essay"
    channel = slugify(name, max_len=40)
    return f"{date}_{channel}_{slugify(doc.title or doc.id, max_len=60)}.{ext}"


def _ts(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _yaml_value(value) -> str:
    # JSON strings and arrays are valid YAML, so this avoids a YAML dependency.
    return json.dumps(value, ensure_ascii=False)


def front_matter(doc: Document) -> str:
    fields = [
        ("title", doc.title or "Untitled"),
        ("author", doc.authors[0] if doc.authors else ""),
        ("source", doc.source_url or doc.source_name),
        ("published", doc.published),
        ("retrieved", doc.retrieved),
        ("licence", doc.licence),
        ("tags", doc.tags),
        ("word_count", doc.word_count),
        ("reading_time", f"{doc.reading_time} min"),
    ]
    lines = ["---"]
    for key, value in fields:
        if value in ("", [], None):
            continue
        lines.append(f"{key}: {_yaml_value(value)}")
    lines.append("---")
    return "\n".join(lines)


def render_markdown(doc: Document, *, citation_style: str | None = "apa", toc: bool | None = None,
                    timestamps: bool = True) -> str:
    headings = [b for b in doc.blocks if b.kind == "heading"]
    want_toc = toc if toc is not None else (
        doc.word_count >= TOC_MIN_WORDS and len(headings) >= TOC_MIN_HEADINGS)
    out: list[str] = [front_matter(doc), ""]
    if doc.title:
        out += [f"# {doc.title}", ""]
    if want_toc and headings:
        out += ["## Contents", ""]
        out += [f"- [{h.text}](#{slugify(h.text)})" for h in headings]
        out.append("")

    footnotes: list[str] = []
    for b in doc.blocks:
        if b.kind == "heading":
            out += [f"{'#' * min(6, max(2, b.level))} {b.text}", ""]
            continue
        text = b.text
        if b.speaker:
            text = f"**{b.speaker}:** {text}"
        if timestamps and b.start is not None and doc.source_url and doc.source_type == "youtube":
            n = len(footnotes) + 1
            link = f"{doc.source_url}?t={int(b.start)}"
            footnotes.append(f"[^{n}]: [{_ts(b.start)}]({link})")
            text = f"[^{n}] {text}"
        out += [text, ""]

    if footnotes:
        out += ["## Timestamps", ""] + footnotes + [""]
    if citation_style:
        cite, _ = format_citation(doc, citation_style, markdown=True)
        out += ["## Citation", "", cite, ""]
    return "\n".join(out).rstrip() + "\n"


def render_text(doc: Document, *, width: int = 0, citation_style: str | None = "apa",
                timestamps: bool = False) -> str:
    """Plain text: no Markdown syntax, front matter as a header block, optional hard wrap."""
    header = [
        f"Title: {doc.title or 'Untitled'}",
    ]
    if doc.authors:
        header.append(f"Author: {doc.authors[0]}")
    if doc.source_url or doc.source_name:
        header.append(f"Source: {doc.source_url or doc.source_name}")
    if doc.published:
        header.append(f"Published: {doc.published}")
    if doc.retrieved:
        header.append(f"Retrieved: {doc.retrieved}")
    if doc.licence:
        header.append(f"Licence: {doc.licence}")
    header.append(f"Words: {doc.word_count}  Reading time: {doc.reading_time} min")
    out = ["\n".join(header), "=" * 60, ""]

    for b in doc.blocks:
        if b.kind == "heading":
            out += [b.text, ""]
            continue
        prefix = f"[{_ts(b.start)}] " if timestamps and b.start is not None else ""
        speaker = f"{b.speaker}: " if b.speaker else ""
        body = f"{prefix}{speaker}{b.text}"
        if width and width > 10:
            body = textwrap.fill(body, width=width, break_long_words=False, break_on_hyphens=False)
        out += [body, ""]
    if citation_style:
        cite, _ = format_citation(doc, citation_style, markdown=False)
        out += ["-" * 60, "Citation", cite, ""]
    return "\n".join(out).rstrip() + "\n"
