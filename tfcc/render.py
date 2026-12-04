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


def render_wikipedia(doc: Document) -> str:
    """Wikipedia/encyclopedia template: front matter + ## Content +
    ## References + ## Source attribution (matches the Noted export style)."""
    fm = [
        ("id", doc.id), ("title", doc.title or "Untitled"),
        ("source", doc.source_name or doc.source_type),
        ("source_url", doc.source_url), ("source_type", doc.source_type),
        ("language", getattr(doc, "language", "") or ""),
        ("retrieved_at", (doc.retrieved or "")[:10]),
        ("revision_id", getattr(doc, "revision_id", None)),
        ("license", doc.licence or ""),
        ("topics", list(doc.tags or [])),
    ]
    out = ["---"]
    for key, value in fm:
        if value in ("", [], None):
            continue
        out.append(f"{key}: {_yaml_value(value)}")
    out += ["---", "", f"# {doc.title or 'Untitled'}", "", "## Content", ""]

    in_refs = False
    for b in doc.blocks:
        if b.kind == "heading":
            if not in_refs and b.text.strip().lower().startswith(
                    ("reference", "notes", "further reading")):
                out += ["## References", ""]
                in_refs = True
                continue
            if in_refs:
                continue
            level = min(6, max(3, (b.level or 2)))
            out += [f"{'#' * level} {b.text}", ""]
            continue
        if in_refs:
            out += [b.text, ""]
        else:
            out += [b.text, ""]
    if not in_refs:
        out += ["## References", "", "(none extracted)", ""]

    src = doc.source_name or doc.source_type or "source"
    out += ["## Source attribution", "",
            f"Original source: {src}.",
            f"Article: {doc.title or 'Untitled'}."]
    if doc.source_url:
        out.append(doc.source_url)
    if doc.licence:
        out.append(f"License: {doc.licence}, subject to applicable "
                   "content and media licensing conditions.")
    out.append("Content representation: Normalized Markdown.")
    out.append("Original source revision: Not yet pinned.")
    return "\n".join(out).rstrip() + "\n"


def render_youtube_auto2(doc: Document) -> str:
    """YouTube transcript template (youtube_auto_2): front matter +
    timestamped ## Transcript + ## References + ## Attribution & Notes."""
    import re as _re
    vid = ""
    extra = getattr(doc, "extra", None) or {}
    vid = extra.get("video_id") or ""
    if not vid and doc.source_url:
        m = _re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", doc.source_url)
        vid = m.group(1) if m else ""
    watch = (f"https://www.youtube.com/watch?v={vid}" if vid
             else (doc.source_url or ""))
    channel = doc.source_name or ""
    author = doc.authors[0] if doc.authors else channel
    published = (doc.published or "")[:10]
    retrieved = (doc.retrieved or "")[:10]

    fm = [
        ("id", f"yt-{vid}" if vid else doc.id),
        ("title", doc.title or "Video Title"),
        ("source", "YouTube"), ("url", watch),
        ("channel", channel), ("author", author),
        ("published", published or "YYYY-MM-DD"),
        ("retrieved", retrieved or "YYYY-MM-DD"),
        ("language", getattr(doc, "language", "") or "en"),
        ("content_type", "video_transcript"),
        ("license", "YouTube"),
    ]
    out = ["---"]
    for key, value in fm:
        if value in ("", [], None):
            continue
        out.append(f"{key}: {_yaml_value(value)}")
    out += ["---", "", f"# {doc.title or 'Video Title'}", ""]
    meta = []
    if channel:
        meta.append(f"**Channel:** {channel}  ")
    if published:
        meta.append(f"**Published:** {published}  ")
    if watch:
        meta.append(f"**URL:** {watch}")
    out += meta + ["", "## Transcript", ""]

    for b in doc.blocks:
        if b.kind == "heading":
            continue
        if b.start is not None:
            out.append(f"[{_ts(b.start)}] {b.text}")
        else:
            out.append(b.text)
        out.append("")

    out += ["---", "", "## References", ""]
    if watch:
        out += [f"[1] Original video: [{doc.title or 'Video Title'}]({watch})", ""]
    out += ["## Attribution & Notes", "",
            "- Source: YouTube",
            f"- Creator: {channel or author or 'unknown'}",
            "- Transcript source: YouTube captions",
            "- Transcript completeness: Complete",
            "- Transcript modified: No",
            "- Notes: ", ""]
    return "\n".join(out).rstrip() + "\n"


def render_paper(doc: Document) -> str:
    """Research-paper template: front matter + ## Abstract + numbered
    sections + ## References + ## Notes."""
    extra = getattr(doc, "extra", None) or {}
    doi = extra.get("doi") or ""
    year = (doc.published or "")[:4]
    authors = list(doc.authors or [])
    fm = [
        ("id", f"paper-{doi}" if doi else doc.id),
        ("title", doc.title or "Research Paper Title"),
        ("authors", authors),
        ("year", int(year) if year.isdigit() else (year or "")),
        ("source", doc.source_name or ""),
        ("doi", doi), ("url", doc.source_url or ""),
        ("language", getattr(doc, "language", "") or "en"),
        ("type", "research_paper"),
    ]
    out = ["---"]
    for key, value in fm:
        if value in ("", [], None):
            continue
        out.append(f"{key}: {_yaml_value(value)}")
    out += ["---", "", f"# {doc.title or 'Research Paper Title'}", ""]

    blocks = list(doc.blocks)
    first_heading = next(
        (i for i, b in enumerate(blocks) if b.kind == "heading"), len(blocks))
    abstract = "\n\n".join(
        b.text for b in blocks[:first_heading] if b.text.strip()) or "(none extracted)"
    out += ["## Abstract", "", abstract, ""]

    for b in blocks[first_heading:]:
        if b.kind == "heading":
            lvl = "#" * min(3, max(2, (b.level or 2)))
            out += [f"{lvl} {b.text}", ""]
        else:
            out += [b.text, ""]

    out += ["## References", "", "[Original bibliography]", "",
            "## Notes", "",
            "- Publication status:",
            "- Peer reviewed:",
            "- Access type:",
            "- Version:", ""]
    return "\n".join(out).rstrip() + "\n"


def render_web_auto100(doc: Document) -> str:
    """Web-article template (web_auto_100): front matter + ## Content +
    ## References + ## Notes."""
    fm = [
        ("id", f"web-{doc.id}"),
        ("title", doc.title or "Article Title"),
        ("source", doc.source_name or ""),
        ("author", doc.authors[0] if doc.authors else ""),
        ("url", doc.source_url or ""),
        ("published", (doc.published or "")[:10]),
        ("retrieved", (doc.retrieved or "")[:10]),
        ("language", getattr(doc, "language", "") or "en"),
        ("type", "web_article"),
    ]
    out = ["---"]
    for key, value in fm:
        if value in ("", [], None):
            continue
        out.append(f"{key}: {_yaml_value(value)}")
    out += ["---", "", f"# {doc.title or 'Article Title'}", ""]
    meta = []
    if doc.authors:
        meta.append(f"**Author:** {doc.authors[0]}")
    if doc.published:
        meta.append(f"**Published:** {doc.published[:10]}")
    if doc.source_name:
        meta.append(f"**Website:** {doc.source_name}")
    if doc.source_url:
        meta.append(f"**URL:** {doc.source_url}")
    out += meta + ["", "## Content", ""]
    for b in doc.blocks:
        if b.kind == "heading":
            lvl = "#" * min(3, max(2, (b.level or 2)))
            out += [f"{lvl} {b.text}", ""]
        else:
            out += [b.text, ""]
    title = doc.title or "Article Title"
    out += ["## References", "",
            f"- Original article: [{title}]({doc.source_url or ''})",
            "- Sources cited in article:", "",
            "## Notes", "",
            "- Extraction method:",
            "- Content modified:",
            "- Completeness:", ""]
    return "\n".join(out).rstrip() + "\n"


def render_book_auto100(doc: Document) -> str:
    """Book template (book_auto_100): front matter + chapter sections +
    ## References + ## Notes."""
    extra = getattr(doc, "extra", None) or {}
    isbn = extra.get("isbn") or ""
    year = (doc.published or "")[:4]
    fm = [
        ("id", f"book-{isbn}" if isbn else doc.id),
        ("title", doc.title or "Book Title"),
        ("author", doc.authors[0] if doc.authors else ""),
        ("publisher", doc.source_name or ""),
        ("year", int(year) if year.isdigit() else (year or "")),
        ("isbn", isbn),
        ("language", getattr(doc, "language", "") or "en"),
        ("type", "book"),
    ]
    out = ["---"]
    for key, value in fm:
        if value in ("", [], None):
            continue
        out.append(f"{key}: {_yaml_value(value)}")
    out += ["---", "", f"# {doc.title or 'Book Title'}", ""]
    meta = []
    if doc.authors:
        meta.append(f"**Author:** {doc.authors[0]}")
    if doc.source_name:
        meta.append(f"**Publisher:** {doc.source_name}")
    if year:
        meta.append(f"**Year:** {year}")
    if isbn:
        meta.append(f"**ISBN:** {isbn}")
    out += meta + [""]
    for b in doc.blocks:
        if b.kind == "heading":
            lvl = "#" * min(3, max(2, (b.level or 2)))
            out += [f"{lvl} {b.text}", ""]
        else:
            out += [b.text, ""]
    out += ["## References", "",
            "- Original book:",
            "- Edition:",
            "- Page range:", "",
            "## Notes", "",
            "- Digitization source:",
            "- OCR corrections:",
            "- Completeness:", ""]
    return "\n".join(out).rstrip() + "\n"


def render_podcast_auto100(doc: Document) -> str:
    """Podcast-episode template (podcast_auto_100): front matter +
    timestamped ## Transcript + ## References + ## Notes."""
    extra = getattr(doc, "extra", None) or {}
    ep_id = extra.get("episode_id") or extra.get("video_id") or doc.id
    url = doc.source_url or ""
    guests = list(extra.get("guests") or doc.tags or [])
    fm = [
        ("id", f"podcast-{ep_id}"),
        ("title", doc.title or "Episode Title"),
        ("podcast", doc.source_name or ""),
        ("host", doc.authors[0] if doc.authors else ""),
        ("guests", guests),
        ("published", (doc.published or "")[:10] or "YYYY-MM-DD"),
        ("url", url),
        ("language", getattr(doc, "language", "") or "en"),
        ("type", "podcast_transcript"),
    ]
    out = ["---"]
    for key, value in fm:
        if value in ("", [], None):
            continue
        out.append(f"{key}: {_yaml_value(value)}")
    out += ["---", "", f"# {doc.title or 'Episode Title'}", ""]
    meta = []
    if doc.source_name:
        meta.append(f"**Podcast:** {doc.source_name}")
    if doc.authors:
        meta.append(f"**Host:** {doc.authors[0]}")
    if guests:
        meta.append(f"**Guests:** {', '.join(guests)}")
    if doc.published:
        meta.append(f"**Published:** {doc.published[:10]}")
    out += meta + ["", "## Transcript", ""]
    for b in doc.blocks:
        if b.kind == "heading":
            continue
        if b.start is not None:
            out.append(f"[{_ts(b.start)}] {b.text}")
        else:
            out.append(b.text)
        out.append("")
    out += ["## References", "",
            f"- Original episode: [{doc.title or 'Episode Title'}]({url})",
            "- Materials mentioned:", "",
            "## Notes", "",
            "- Transcript source:",
            "- Completeness:", ""]
    return "\n".join(out).rstrip() + "\n"


def render_report_auto100(doc: Document) -> str:
    """Institutional-report template (report_auto_100): front matter +
    ## Executive Summary + ## Main Content + ## Findings + ## References
    + ## Notes."""
    extra = getattr(doc, "extra", None) or {}
    report_id = extra.get("report_id") or doc.id
    fm = [
        ("id", f"report-{report_id}"),
        ("title", doc.title or "Report Title"),
        ("institution", doc.source_name or ""),
        ("authors", list(doc.authors or [])),
        ("published", (doc.published or "")[:10] or "YYYY-MM-DD"),
        ("url", doc.source_url or ""),
        ("language", getattr(doc, "language", "") or "en"),
        ("type", "institutional_report"),
    ]
    out = ["---"]
    for key, value in fm:
        if value in ("", [], None):
            continue
        out.append(f"{key}: {_yaml_value(value)}")
    out += ["---", "", f"# {doc.title or 'Report Title'}", ""]
    meta = []
    if doc.source_name:
        meta.append(f"**Institution:** {doc.source_name}")
    if doc.published:
        meta.append(f"**Publication date:** {doc.published[:10]}")
    meta.append("**Report number:** ")
    out += meta + [""]

    blocks = list(doc.blocks)
    # executive summary = text before first heading; rest = main content
    first_heading = next(
        (i for i, b in enumerate(blocks) if b.kind == "heading"), len(blocks))
    summary = "\n\n".join(
        b.text for b in blocks[:first_heading] if b.text.strip()) or "Original text..."
    out += ["## Executive Summary", "", summary, "", "## Main Content", ""]
    for b in blocks[first_heading:]:
        if b.kind == "heading":
            lvl = "#" * min(3, max(2, (b.level or 2)))
            out += [f"{lvl} {b.text}", ""]
        else:
            out += [b.text, ""]
    out += ["## Findings", "", "Original findings...", "",
            "## References", "", "[Original bibliography]", "",
            "## Notes", "",
            "- Report version:",
            "- Data sources:",
            "- Completeness:", ""]
    return "\n".join(out).rstrip() + "\n"


def render_primary_auto100(doc: Document) -> str:
    """Primary-source template (primary_auto_100): front matter +
    ## Original Text + ## Editorial Notes + ## References + ## Notes."""
    extra = getattr(doc, "extra", None) or {}
    src_id = extra.get("source_id") or doc.id
    archive = doc.source_name or ""
    fm = [
        ("id", f"primary-{src_id}"),
        ("title", doc.title or "Original Document Title"),
        ("author", doc.authors[0] if doc.authors else ""),
        ("date_created", (doc.published or "")[:10] or "YYYY-MM-DD"),
        ("archive", archive),
        ("url", doc.source_url or ""),
        ("language", getattr(doc, "language", "") or "en"),
        ("type", "primary_source"),
    ]
    out = ["---"]
    for key, value in fm:
        if value in ("", [], None):
            continue
        out.append(f"{key}: {_yaml_value(value)}")
    out += ["---", "", f"# {doc.title or 'Original Document Title'}", ""]
    meta = []
    if doc.authors:
        meta.append(f"**Author:** {doc.authors[0]}")
    if doc.published:
        meta.append(f"**Date:** {doc.published[:10]}")
    if archive:
        meta.append(f"**Archive:** {archive}")
    out += meta + ["", "## Original Text", ""]
    for b in doc.blocks:
        if b.kind == "heading":
            lvl = "#" * min(3, max(2, (b.level or 2)))
            out += [f"{lvl} {b.text}", ""]
        else:
            out += [b.text, ""]
    out += ["## Editorial Notes", "",
            "[Transcription notes, annotations and uncertain passages.]", "",
            "## References", "",
            "- Archive record:",
            "- Collection:",
            "- Edition:", "",
            "## Notes", "",
            "- Original or reproduction:",
            "- Transcription method:",
            "- OCR corrections:", ""]
    return "\n".join(out).rstrip() + "\n"


def render_universal_auto100(doc: Document) -> str:
    """Universal document template (universal_auto_100): generic front
    matter + ## Content + ## References + ## Source Notes."""
    fm = [
        ("id", doc.id),
        ("title", doc.title or "Document Title"),
        ("source", doc.source_name or ""),
        ("source_type", doc.source_type or ""),
        ("author", doc.authors[0] if doc.authors else ""),
        ("url", doc.source_url or ""),
        ("published", (doc.published or "")[:10]),
        ("retrieved", (doc.retrieved or "")[:10]),
        ("language", getattr(doc, "language", "") or "en"),
        ("type", "text"),
        ("topics", list(doc.tags or [])),
    ]
    out = ["---"]
    for key, value in fm:
        if value in ("", [], None):
            continue
        out.append(f"{key}: {_yaml_value(value)}")
    out += ["---", "", f"# {doc.title or 'Document Title'}", "", "## Content", ""]
    for b in doc.blocks:
        if b.kind == "heading":
            lvl = "#" * min(3, max(2, (b.level or 2)))
            out += [f"{lvl} {b.text}", ""]
        else:
            out += [b.text, ""]
    out += ["## References", "", "[1] Reference...", "[2] Reference...", "",
            "## Source Notes", "",
            f"- Original source: {doc.source_name or doc.source_type or ''}",
            "- Content completeness:",
            "- Extraction method:",
            "- Modifications:",
            f"- License: {doc.licence or ''}", ""]
    return "\n".join(out).rstrip() + "\n"
