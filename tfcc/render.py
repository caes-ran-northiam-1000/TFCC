"""Renderers: one Document to Markdown (with front matter) or plain text."""

from __future__ import annotations

import json
import textwrap

from .citations import format_citation
from .model import Document, slugify
from . import rama_schema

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
    """Generate YAML front matter with Rama schema fields at top level.

    Rama schema fields (schema, schema_version, record_id, collection, kind, tags, etc.)
    appear at the top level. All other TFCC fields go into extensions.
    """
    from datetime import datetime, timezone

    extra = getattr(doc, "extra", None) or {}
    rama_schema = extra.get("rama_schema", {})

    # Build extensions dict with all TFCC metadata (except title - it's at top level)
    extensions = {}
    if doc.authors:
        extensions["author"] = doc.authors[0] if doc.authors else ""
    if doc.source_url or doc.source_name:
        extensions["source"] = doc.source_url or doc.source_name
    if doc.published:
        extensions["published"] = doc.published
    if doc.retrieved:
        extensions["retrieved"] = doc.retrieved
    if doc.licence:
        extensions["licence"] = doc.licence
    if doc.tags:
        extensions["tags"] = list(doc.tags)
    extensions["word_count"] = doc.word_count
    extensions["reading_time"] = f"{doc.reading_time} min"
    if extra.get("preset"):
        extensions["preset"] = extra.get("preset")
    if extra.get("citation_style"):
        extensions["citation_style"] = extra.get("citation_style")

    # Add non-TFCC-internal extra fields to extensions
    tfcc_internal_keys = {
        "raw_text", "raw_envelope", "preset", "citation_style",
        "video_id", "revision_id", "doi", "isbn", "episode_id",
        "report_id", "source_id", "guests", "rama_schema"
    }
    for key, value in extra.items():
        if key not in tfcc_internal_keys and value not in ("", [], None):
            extensions[key] = value

    # Build front matter with Rama schema at top level
    lines = ["---"]

    # Rama schema required fields at top level
    lines.append(f"schema: {_yaml_value('rama_universal_base_schema')}")
    lines.append(f"schema_version: {_yaml_value('1.0')}")
    lines.append(f"record_id: {_yaml_value(rama_schema.get('record_id', doc.id or ''))}")
    lines.append(f"parent_record_id: {_yaml_value('')}")
    lines.append(f"collection: {_yaml_value(rama_schema.get('collection', doc.source_type or ''))}")
    lines.append(f"kind: {_yaml_value(rama_schema.get('kind', doc.source_type or ''))}")
    lines.append(f"tags: {_yaml_value(list(doc.tags or []))}")

    # Timestamps
    created_at = doc.retrieved or datetime.now(timezone.utc).isoformat()
    updated_at = datetime.now(timezone.utc).isoformat()
    lines.append(f"created_at: {_yaml_value(created_at)}")
    lines.append(f"updated_at: {_yaml_value(updated_at)}")

    # Extensions block with all TFCC metadata
    if extensions:
        lines.append("extensions:")
        for key, value in sorted(extensions.items()):
            if value not in ("", [], None):
                lines.append(f"  {key}: {_yaml_value(value)}")

    # Rama schema title and text at end
    lines.append(f"title: {_yaml_value(doc.title or 'Untitled')}")
    lines.append(f"text: {_yaml_value(doc.text or '')}")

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

    # Add Rama schema fields if present
    extra = getattr(doc, "extra", None) or {}
    rama_schema = extra.get("rama_schema")
    if rama_schema:
        header.append(f"Rama Schema: {rama_schema.get('schema', 'rama_universal_base_schema')}")
        header.append(f"Rama Schema Version: {rama_schema.get('schema_version', '1.0')}")
        header.append(f"Rama Record ID: {rama_schema.get('record_id', '')}")
        if rama_schema.get("parent_record_id"):
            header.append(f"Rama Parent Record ID: {rama_schema.get('parent_record_id')}")
        header.append(f"Rama Collection: {rama_schema.get('collection', '')}")
        header.append(f"Rama Kind: {rama_schema.get('kind', '')}")
        if rama_schema.get("tags"):
            header.append(f"Rama Tags: {', '.join(rama_schema.get('tags', []))}")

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
    from datetime import datetime, timezone

    extra = getattr(doc, "extra", None) or {}
    rama_schema = extra.get("rama_schema", {})

    # Build extensions with all TFCC metadata (except title - it's at top level)
    extensions = {}
    extensions["id"] = doc.id
    extensions["source"] = doc.source_name or doc.source_type
    extensions["source_url"] = doc.source_url
    extensions["source_type"] = doc.source_type
    extensions["language"] = getattr(doc, "language", "") or ""
    extensions["retrieved_at"] = (doc.retrieved or "")[:10]
    if getattr(doc, "revision_id", None):
        extensions["revision_id"] = getattr(doc, "revision_id", None)
    extensions["license"] = doc.licence or ""
    extensions["topics"] = list(doc.tags or [])

    # Add non-TFCC-internal extra fields
    tfcc_internal_keys = {"raw_text", "raw_envelope", "rama_schema"}
    for key, value in extra.items():
        if key not in tfcc_internal_keys and value not in ("", [], None):
            extensions[key] = value

    # Build front matter with Rama schema at top level
    out = ["---"]
    out.append(f"schema: {_yaml_value('rama_universal_base_schema')}")
    out.append(f"schema_version: {_yaml_value('1.0')}")
    out.append(f"record_id: {_yaml_value(rama_schema.get('record_id', doc.id or ''))}")
    out.append(f"parent_record_id: {_yaml_value('')}")
    out.append(f"collection: {_yaml_value(rama_schema.get('collection', doc.source_type or ''))}")
    out.append(f"kind: {_yaml_value(rama_schema.get('kind', doc.source_type or ''))}")
    out.append(f"tags: {_yaml_value(list(doc.tags or []))}")
    created_at = doc.retrieved or datetime.now(timezone.utc).isoformat()
    updated_at = datetime.now(timezone.utc).isoformat()
    out.append(f"created_at: {_yaml_value(created_at)}")
    out.append(f"updated_at: {_yaml_value(updated_at)}")

    if extensions:
        out.append("extensions:")
        for key, value in sorted(extensions.items()):
            if value not in ("", [], None):
                out.append(f"  {key}: {_yaml_value(value)}")

    out.append(f"title: {_yaml_value(doc.title or 'Untitled')}")
    out.append(f"text: {_yaml_value(doc.text or '')}")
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
    from datetime import datetime, timezone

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

    # Build extensions with all TFCC metadata (except title - it's at top level)
    extensions = {}
    extensions["id"] = f"yt-{vid}" if vid else doc.id
    extensions["source"] = "YouTube"
    extensions["url"] = watch
    extensions["channel"] = channel
    extensions["author"] = author
    extensions["published"] = published or "YYYY-MM-DD"
    extensions["retrieved"] = retrieved or "YYYY-MM-DD"
    extensions["language"] = getattr(doc, "language", "") or "en"
    extensions["content_type"] = "video_transcript"
    extensions["license"] = "YouTube"

    # Add non-TFCC-internal extra fields
    tfcc_internal_keys = {"raw_text", "raw_envelope", "video_id", "rama_schema"}
    for key, value in extra.items():
        if key not in tfcc_internal_keys and value not in ("", [], None):
            extensions[key] = value

    rama_schema = extra.get("rama_schema", {})

    # Build front matter with Rama schema at top level
    out = ["---"]
    out.append(f"schema: {_yaml_value('rama_universal_base_schema')}")
    out.append(f"schema_version: {_yaml_value('1.0')}")
    out.append(f"record_id: {_yaml_value(rama_schema.get('record_id', doc.id or ''))}")
    out.append(f"parent_record_id: {_yaml_value('')}")
    out.append(f"collection: {_yaml_value(rama_schema.get('collection', doc.source_type or ''))}")
    out.append(f"kind: {_yaml_value(rama_schema.get('kind', doc.source_type or ''))}")
    out.append(f"tags: {_yaml_value(list(doc.tags or []))}")
    created_at = doc.retrieved or datetime.now(timezone.utc).isoformat()
    updated_at = datetime.now(timezone.utc).isoformat()
    out.append(f"created_at: {_yaml_value(created_at)}")
    out.append(f"updated_at: {_yaml_value(updated_at)}")

    if extensions:
        out.append("extensions:")
        for key, value in sorted(extensions.items()):
            if value not in ("", [], None):
                out.append(f"  {key}: {_yaml_value(value)}")

    out.append(f"title: {_yaml_value(doc.title or 'Video Title')}")
    out.append(f"text: {_yaml_value(doc.text or '')}")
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
    from datetime import datetime, timezone

    extra = getattr(doc, "extra", None) or {}
    doi = extra.get("doi") or ""
    year = (doc.published or "")[:4]
    authors = list(doc.authors or [])

    # Build extensions with all TFCC metadata (except title - it's at top level)
    extensions = {}
    extensions["id"] = f"paper-{doi}" if doi else doc.id
    extensions["authors"] = authors
    extensions["year"] = int(year) if year.isdigit() else (year or "")
    extensions["source"] = doc.source_name or ""
    extensions["doi"] = doi
    extensions["url"] = doc.source_url or ""
    extensions["language"] = getattr(doc, "language", "") or "en"
    extensions["type"] = "research_paper"

    # Add non-TFCC-internal extra fields
    tfcc_internal_keys = {"raw_text", "raw_envelope", "doi", "rama_schema"}
    for key, value in extra.items():
        if key not in tfcc_internal_keys and value not in ("", [], None):
            extensions[key] = value

    rama_schema = extra.get("rama_schema", {})

    # Build front matter with Rama schema at top level
    out = ["---"]
    out.append(f"schema: {_yaml_value('rama_universal_base_schema')}")
    out.append(f"schema_version: {_yaml_value('1.0')}")
    out.append(f"record_id: {_yaml_value(rama_schema.get('record_id', doc.id or ''))}")
    out.append(f"parent_record_id: {_yaml_value('')}")
    out.append(f"collection: {_yaml_value(rama_schema.get('collection', doc.source_type or ''))}")
    out.append(f"kind: {_yaml_value(rama_schema.get('kind', doc.source_type or ''))}")
    out.append(f"tags: {_yaml_value(list(doc.tags or []))}")
    created_at = doc.retrieved or datetime.now(timezone.utc).isoformat()
    updated_at = datetime.now(timezone.utc).isoformat()
    out.append(f"created_at: {_yaml_value(created_at)}")
    out.append(f"updated_at: {_yaml_value(updated_at)}")

    if extensions:
        out.append("extensions:")
        for key, value in sorted(extensions.items()):
            if value not in ("", [], None):
                out.append(f"  {key}: {_yaml_value(value)}")

    out.append(f"title: {_yaml_value(doc.title or 'Research Paper Title')}")
    out.append(f"text: {_yaml_value(doc.text or '')}")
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
    from datetime import datetime, timezone

    extra = getattr(doc, "extra", None) or {}

    # Build extensions with all TFCC metadata (except title - it's at top level)
    extensions = {}
    extensions["id"] = f"web-{doc.id}"
    extensions["source"] = doc.source_name or ""
    extensions["author"] = doc.authors[0] if doc.authors else ""
    extensions["url"] = doc.source_url or ""
    extensions["published"] = (doc.published or "")[:10]
    extensions["retrieved"] = (doc.retrieved or "")[:10]
    extensions["language"] = getattr(doc, "language", "") or "en"
    extensions["type"] = "web_article"

    # Add non-TFCC-internal extra fields
    tfcc_internal_keys = {"raw_text", "raw_envelope", "rama_schema"}
    for key, value in extra.items():
        if key not in tfcc_internal_keys and value not in ("", [], None):
            extensions[key] = value

    rama_schema = extra.get("rama_schema", {})

    # Build front matter with Rama schema at top level
    out = ["---"]
    out.append(f"schema: {_yaml_value('rama_universal_base_schema')}")
    out.append(f"schema_version: {_yaml_value('1.0')}")
    out.append(f"record_id: {_yaml_value(rama_schema.get('record_id', doc.id or ''))}")
    out.append(f"parent_record_id: {_yaml_value('')}")
    out.append(f"collection: {_yaml_value(rama_schema.get('collection', doc.source_type or ''))}")
    out.append(f"kind: {_yaml_value(rama_schema.get('kind', doc.source_type or ''))}")
    out.append(f"tags: {_yaml_value(list(doc.tags or []))}")
    created_at = doc.retrieved or datetime.now(timezone.utc).isoformat()
    updated_at = datetime.now(timezone.utc).isoformat()
    out.append(f"created_at: {_yaml_value(created_at)}")
    out.append(f"updated_at: {_yaml_value(updated_at)}")

    if extensions:
        out.append("extensions:")
        for key, value in sorted(extensions.items()):
            if value not in ("", [], None):
                out.append(f"  {key}: {_yaml_value(value)}")

    out.append(f"title: {_yaml_value(doc.title or 'Article Title')}")
    out.append(f"text: {_yaml_value(doc.text or '')}")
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
    from datetime import datetime, timezone

    extra = getattr(doc, "extra", None) or {}
    isbn = extra.get("isbn") or ""
    year = (doc.published or "")[:4]

    # Build extensions with all TFCC metadata (except title - it's at top level)
    extensions = {}
    extensions["id"] = f"book-{isbn}" if isbn else doc.id
    extensions["author"] = doc.authors[0] if doc.authors else ""
    extensions["publisher"] = doc.source_name or ""
    extensions["year"] = int(year) if year.isdigit() else (year or "")
    extensions["isbn"] = isbn
    extensions["language"] = getattr(doc, "language", "") or "en"
    extensions["type"] = "book"

    # Add non-TFCC-internal extra fields
    tfcc_internal_keys = {"raw_text", "raw_envelope", "isbn", "rama_schema"}
    for key, value in extra.items():
        if key not in tfcc_internal_keys and value not in ("", [], None):
            extensions[key] = value

    rama_schema = extra.get("rama_schema", {})

    # Build front matter with Rama schema at top level
    out = ["---"]
    out.append(f"schema: {_yaml_value('rama_universal_base_schema')}")
    out.append(f"schema_version: {_yaml_value('1.0')}")
    out.append(f"record_id: {_yaml_value(rama_schema.get('record_id', doc.id or ''))}")
    out.append(f"parent_record_id: {_yaml_value('')}")
    out.append(f"collection: {_yaml_value(rama_schema.get('collection', doc.source_type or ''))}")
    out.append(f"kind: {_yaml_value(rama_schema.get('kind', doc.source_type or ''))}")
    out.append(f"tags: {_yaml_value(list(doc.tags or []))}")
    created_at = doc.retrieved or datetime.now(timezone.utc).isoformat()
    updated_at = datetime.now(timezone.utc).isoformat()
    out.append(f"created_at: {_yaml_value(created_at)}")
    out.append(f"updated_at: {_yaml_value(updated_at)}")

    if extensions:
        out.append("extensions:")
        for key, value in sorted(extensions.items()):
            if value not in ("", [], None):
                out.append(f"  {key}: {_yaml_value(value)}")

    out.append(f"title: {_yaml_value(doc.title or 'Book Title')}")
    out.append(f"text: {_yaml_value(doc.text or '')}")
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
    from datetime import datetime, timezone

    extra = getattr(doc, "extra", None) or {}
    ep_id = extra.get("episode_id") or extra.get("video_id") or doc.id
    url = doc.source_url or ""
    guests = list(extra.get("guests") or doc.tags or [])

    # Build extensions with all TFCC metadata (except title - it's at top level)
    extensions = {}
    extensions["id"] = f"podcast-{ep_id}"
    extensions["podcast"] = doc.source_name or ""
    extensions["host"] = doc.authors[0] if doc.authors else ""
    extensions["guests"] = guests
    extensions["published"] = (doc.published or "")[:10] or "YYYY-MM-DD"
    extensions["url"] = url
    extensions["language"] = getattr(doc, "language", "") or "en"
    extensions["type"] = "podcast_transcript"

    # Add non-TFCC-internal extra fields
    tfcc_internal_keys = {"raw_text", "raw_envelope", "episode_id", "video_id", "guests", "rama_schema"}
    for key, value in extra.items():
        if key not in tfcc_internal_keys and value not in ("", [], None):
            extensions[key] = value

    rama_schema = extra.get("rama_schema", {})

    # Build front matter with Rama schema at top level
    out = ["---"]
    out.append(f"schema: {_yaml_value('rama_universal_base_schema')}")
    out.append(f"schema_version: {_yaml_value('1.0')}")
    out.append(f"record_id: {_yaml_value(rama_schema.get('record_id', doc.id or ''))}")
    out.append(f"parent_record_id: {_yaml_value('')}")
    out.append(f"collection: {_yaml_value(rama_schema.get('collection', doc.source_type or ''))}")
    out.append(f"kind: {_yaml_value(rama_schema.get('kind', doc.source_type or ''))}")
    out.append(f"tags: {_yaml_value(list(doc.tags or []))}")
    created_at = doc.retrieved or datetime.now(timezone.utc).isoformat()
    updated_at = datetime.now(timezone.utc).isoformat()
    out.append(f"created_at: {_yaml_value(created_at)}")
    out.append(f"updated_at: {_yaml_value(updated_at)}")

    if extensions:
        out.append("extensions:")
        for key, value in sorted(extensions.items()):
            if value not in ("", [], None):
                out.append(f"  {key}: {_yaml_value(value)}")

    out.append(f"title: {_yaml_value(doc.title or 'Episode Title')}")
    out.append(f"text: {_yaml_value(doc.text or '')}")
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
    from datetime import datetime, timezone

    extra = getattr(doc, "extra", None) or {}
    report_id = extra.get("report_id") or doc.id

    # Build extensions with all TFCC metadata (except title - it's at top level)
    extensions = {}
    extensions["id"] = f"report-{report_id}"
    extensions["institution"] = doc.source_name or ""
    extensions["authors"] = list(doc.authors or [])
    extensions["published"] = (doc.published or "")[:10] or "YYYY-MM-DD"
    extensions["url"] = doc.source_url or ""
    extensions["language"] = getattr(doc, "language", "") or "en"
    extensions["type"] = "institutional_report"

    # Add non-TFCC-internal extra fields
    tfcc_internal_keys = {"raw_text", "raw_envelope", "report_id", "rama_schema"}
    for key, value in extra.items():
        if key not in tfcc_internal_keys and value not in ("", [], None):
            extensions[key] = value

    rama_schema = extra.get("rama_schema", {})

    # Build front matter with Rama schema at top level
    out = ["---"]
    out.append(f"schema: {_yaml_value('rama_universal_base_schema')}")
    out.append(f"schema_version: {_yaml_value('1.0')}")
    out.append(f"record_id: {_yaml_value(rama_schema.get('record_id', doc.id or ''))}")
    out.append(f"parent_record_id: {_yaml_value('')}")
    out.append(f"collection: {_yaml_value(rama_schema.get('collection', doc.source_type or ''))}")
    out.append(f"kind: {_yaml_value(rama_schema.get('kind', doc.source_type or ''))}")
    out.append(f"tags: {_yaml_value(list(doc.tags or []))}")
    created_at = doc.retrieved or datetime.now(timezone.utc).isoformat()
    updated_at = datetime.now(timezone.utc).isoformat()
    out.append(f"created_at: {_yaml_value(created_at)}")
    out.append(f"updated_at: {_yaml_value(updated_at)}")

    if extensions:
        out.append("extensions:")
        for key, value in sorted(extensions.items()):
            if value not in ("", [], None):
                out.append(f"  {key}: {_yaml_value(value)}")

    out.append(f"title: {_yaml_value(doc.title or 'Report Title')}")
    out.append(f"text: {_yaml_value(doc.text or '')}")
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
    from datetime import datetime, timezone

    extra = getattr(doc, "extra", None) or {}
    src_id = extra.get("source_id") or doc.id
    archive = doc.source_name or ""

    # Build extensions with all TFCC metadata (except title - it's at top level)
    extensions = {}
    extensions["id"] = f"primary-{src_id}"
    extensions["author"] = doc.authors[0] if doc.authors else ""
    extensions["date_created"] = (doc.published or "")[:10] or "YYYY-MM-DD"
    extensions["archive"] = archive
    extensions["url"] = doc.source_url or ""
    extensions["language"] = getattr(doc, "language", "") or "en"
    extensions["type"] = "primary_source"

    # Add non-TFCC-internal extra fields
    tfcc_internal_keys = {"raw_text", "raw_envelope", "source_id", "rama_schema"}
    for key, value in extra.items():
        if key not in tfcc_internal_keys and value not in ("", [], None):
            extensions[key] = value

    rama_schema = extra.get("rama_schema", {})

    # Build front matter with Rama schema at top level
    out = ["---"]
    out.append(f"schema: {_yaml_value('rama_universal_base_schema')}")
    out.append(f"schema_version: {_yaml_value('1.0')}")
    out.append(f"record_id: {_yaml_value(rama_schema.get('record_id', doc.id or ''))}")
    out.append(f"parent_record_id: {_yaml_value('')}")
    out.append(f"collection: {_yaml_value(rama_schema.get('collection', doc.source_type or ''))}")
    out.append(f"kind: {_yaml_value(rama_schema.get('kind', doc.source_type or ''))}")
    out.append(f"tags: {_yaml_value(list(doc.tags or []))}")
    created_at = doc.retrieved or datetime.now(timezone.utc).isoformat()
    updated_at = datetime.now(timezone.utc).isoformat()
    out.append(f"created_at: {_yaml_value(created_at)}")
    out.append(f"updated_at: {_yaml_value(updated_at)}")

    if extensions:
        out.append("extensions:")
        for key, value in sorted(extensions.items()):
            if value not in ("", [], None):
                out.append(f"  {key}: {_yaml_value(value)}")

    out.append(f"title: {_yaml_value(doc.title or 'Original Document Title')}")
    out.append(f"text: {_yaml_value(doc.text or '')}")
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
    from datetime import datetime, timezone

    extra = getattr(doc, "extra", None) or {}

    # Build extensions with all TFCC metadata (except title - it's at top level)
    extensions = {}
    extensions["id"] = doc.id
    extensions["source"] = doc.source_name or ""
    extensions["source_type"] = doc.source_type or ""
    extensions["author"] = doc.authors[0] if doc.authors else ""
    extensions["url"] = doc.source_url or ""
    extensions["published"] = (doc.published or "")[:10]
    extensions["retrieved"] = (doc.retrieved or "")[:10]
    extensions["language"] = getattr(doc, "language", "") or "en"
    extensions["type"] = "text"
    extensions["topics"] = list(doc.tags or [])

    # Add non-TFCC-internal extra fields
    tfcc_internal_keys = {"raw_text", "raw_envelope", "rama_schema"}
    for key, value in extra.items():
        if key not in tfcc_internal_keys and value not in ("", [], None):
            extensions[key] = value

    rama_schema = extra.get("rama_schema", {})

    # Build front matter with Rama schema at top level
    out = ["---"]
    out.append(f"schema: {_yaml_value('rama_universal_base_schema')}")
    out.append(f"schema_version: {_yaml_value('1.0')}")
    out.append(f"record_id: {_yaml_value(rama_schema.get('record_id', doc.id or ''))}")
    out.append(f"parent_record_id: {_yaml_value('')}")
    out.append(f"collection: {_yaml_value(rama_schema.get('collection', doc.source_type or ''))}")
    out.append(f"kind: {_yaml_value(rama_schema.get('kind', doc.source_type or ''))}")
    out.append(f"tags: {_yaml_value(list(doc.tags or []))}")
    created_at = doc.retrieved or datetime.now(timezone.utc).isoformat()
    updated_at = datetime.now(timezone.utc).isoformat()
    out.append(f"created_at: {_yaml_value(created_at)}")
    out.append(f"updated_at: {_yaml_value(updated_at)}")

    if extensions:
        out.append("extensions:")
        for key, value in sorted(extensions.items()):
            if value not in ("", [], None):
                out.append(f"  {key}: {_yaml_value(value)}")

    out.append(f"title: {_yaml_value(doc.title or 'Document Title')}")
    out.append(f"text: {_yaml_value(doc.text or '')}")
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


def render_rama_schema(doc: Document, **kwargs) -> str:
    """Render a Document as Rama universal base schema JSON.

    Args:
        doc: The Document to render
        **kwargs: Additional arguments passed to document_to_rama_schema
                  (collection, kind, parent_record_id, extensions)

    Returns:
        JSON string conforming to the Rama universal base schema
    """
    return rama_schema.rama_schema_to_json(doc, **kwargs)
