"""Cleaning pipeline: text or documents in, cleaned blocks out.

Stages (each logs what it changed):
  parse        raw text -> caption / heading blocks (strips subtitle structure and timing)
  sound_tags   remove [music], [inaudible] and similar cues
  dedupe       remove words repeated across overlapping auto-caption cues (optional)
  join         caption blocks -> paragraph blocks (sentence ends, word counts, pauses, speakers)
  tidy         spacing around punctuation, sentence-start capitals (abbreviation-aware)

Nothing here does I/O or imports Qt.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .model import Block, Document

# ---------------------------------------------------------------------------
# Presets: settings for each kind of source
# ---------------------------------------------------------------------------
PRESETS: dict[str, dict] = {
    "default":      dict(paragraph_words=70, hard_words=140, gap_seconds=1.5, gap_min_words=15, dedupe=False),
    "youtube-auto": dict(paragraph_words=70, hard_words=140, gap_seconds=1.5, gap_min_words=15, dedupe=True),
    "lecture":      dict(paragraph_words=90, hard_words=160, gap_seconds=2.5, gap_min_words=20, dedupe=True),
    "podcast":      dict(paragraph_words=60, hard_words=120, gap_seconds=1.2, gap_min_words=12, dedupe=True),
    "article":      dict(paragraph_words=80, hard_words=160, gap_seconds=2.0, gap_min_words=20, dedupe=False),
    "wikipedia":    dict(paragraph_words=80, hard_words=170, gap_seconds=2.0, gap_min_words=20, dedupe=False),
    "wikipedia_auto_2": dict(paragraph_words=80, hard_words=170, gap_seconds=2.0, gap_min_words=20, dedupe=False),
    "code_auto_01":   dict(paragraph_words=80, hard_words=170, gap_seconds=2.0, gap_min_words=20, dedupe=False),
    "news_auto_01":   dict(paragraph_words=80, hard_words=170, gap_seconds=2.0, gap_min_words=20, dedupe=False),
    "recipe_auto_01": dict(paragraph_words=80, hard_words=170, gap_seconds=2.0, gap_min_words=20, dedupe=False),
    "procedure_auto_01": dict(paragraph_words=80, hard_words=170, gap_seconds=2.0, gap_min_words=20, dedupe=False),
}
PARAGRAPH_WORDS = PRESETS["default"]["paragraph_words"]
PARAGRAPH_HARD_WORDS = PRESETS["default"]["hard_words"]
GAP_SECONDS = PRESETS["default"]["gap_seconds"]
GAP_MIN_WORDS = PRESETS["default"]["gap_min_words"]

# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------
_UNIT = r"(?:hours?|minutes?|seconds?)"
_COUNTER_BODY = (
    r"\d{1,3}:\d{1,5}[ \t]*(?:\d+[ \t]*)?" + _UNIT +
    r"(?:[ \t]*,?[ \t]*\d+[ \t]*" + _UNIT + r")*"
)
_COUNTER_LINE_RE = re.compile(r"^[ \t]*" + _COUNTER_BODY, re.M | re.I)
_TIMESTAMP_RE = re.compile(r"\b" + _COUNTER_BODY + r"(?-i:(?![a-z]))", re.I)
_CUE_INDEX_RE = re.compile(
    r"^[ \t]*\d+[ \t]*\n(?=[ \t]*\d{2}:\d{2}:\d{2}[,.]\d{3}[ \t]*-->)", re.M)
_CUE_LINE_RE = re.compile(
    r"^.*\d{2}:\d{2}:\d{2}[,.]\d{3}[ \t]*-->[^\n]*\n?", re.M)
_VTT_HEADER_RE = re.compile(r"^WEBVTT[^\n]*\n?", re.M)
_HMS_PREFIX_RE = re.compile(r"^[ \t]*\d{1,2}:\d{2}:\d{2}[ \t]+(?=\S)", re.M)
_TAG_RE = re.compile(
    r"\[[ \t]*(?:music|applause|laughter|silence|inaudible|crosstalk"
    r"|background noise|foreign language|(?:\w+[ \t]+)?playing)\b[^\]\n]*\]",
    re.I,
)
_VOICE_RE = re.compile(r"^<v(?:\.[\w.]+)?\s+([^>]+)>\s*")
# Inline caption markup: VTT <c.colorE5E5E5>text</c>, voice/lang tags, SRT <i>/<b>,
# SRT override blocks {\an8}, and bare VTT timestamps inside cue text.
_INLINE_TAG_RE = re.compile(
    r"</?(?:c|v|lang|ruby|rt)[^>]*>|\{\\[^}]*\}|<[^>]*\d{2}:\d{2}:\d{2}[.,]\d{3}[^>]*>")
_CHAPTER_RE = re.compile(r"chapter[ \t]+\d+[ \t]*(?:[:.\-–—][ \t]*[^\n]{0,80})?", re.I)
_WS_RE = re.compile(r"[ \t]+")
_ENDS_SENTENCE_RE = re.compile(r"[.!?][\"'”’)\]]*$")
_SENTENCE_START_RE = re.compile(r"(\S+)([.!?])(\s+)(?=[a-z])")
# A sentence boundary: terminal punctuation, then whitespace, then a capital or an opening quote.
_BOUNDARY_RE = re.compile(r"([.!?])([\"'”’)\]]*)(\s+)(?=[A-Z\"'“‘(])")
_ABBREVIATIONS = frozenset({
    "etc", "vs", "mr", "mrs", "ms", "dr", "prof", "st", "sr", "jr", "inc", "ltd",
    "co", "no", "fig", "vol", "approx", "dept", "gen", "gov", "sen", "rep",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct",
    "nov", "dec", "eg", "ie", "cf", "al", "ca",
})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
try:  # optional: repairs mojibake such as "cafÃ©" -> "café"
    import ftfy as _ftfy  # type: ignore
except ImportError:  # pragma: no cover - depends on installed packages
    _ftfy = None


def normalise_text(text: str) -> str:
    """Mojibake repair (if ftfy is installed), Unicode NFC, line endings, non-breaking and zero-width characters."""
    if _ftfy is not None:
        text = _ftfy.fix_text(text)
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = text.replace("\u00a0", " ").replace("\u202f", " ")
    return re.sub(r"[\u200b\u200c\u200d\u2060\ufeff]", "", text)


def seg_fields(seg) -> tuple[str, float | None, float | None]:
    """(text, start, duration) from a transcript snippet, dict or object."""
    if isinstance(seg, dict):
        text, start, dur = seg.get("text"), seg.get("start"), seg.get("duration")
    else:
        text = getattr(seg, "text", None)
        start = getattr(seg, "start", None)
        dur = getattr(seg, "duration", None)
    return (
        str(text or ""),
        float(start) if start is not None else None,
        float(dur) if dur is not None else None,
    )


def is_abbreviation(word: str) -> bool:
    w = word.lstrip("(\"'“‘[").lower()
    if w in _ABBREVIATIONS or len(w) == 1:
        return True
    return bool(re.fullmatch(r"(?:[a-z]\.)+[a-z]?", w))


def capitalise_sentence_starts(text: str) -> str:
    """Capitalise a lowercase letter that starts a sentence, skipping abbreviations."""
    text = re.sub(r"(^|\n\n)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)
    out: list[str] = []
    pos = 0
    for m in _SENTENCE_START_RE.finditer(text):
        out.append(text[pos:m.end()])
        pos = m.end()
        if m.group(2) == "." and is_abbreviation(m.group(1)):
            continue
        out.append(text[pos].upper())
        pos += 1
    out.append(text[pos:])
    return "".join(out)


def split_sentences(text: str) -> list[str]:
    """Split prose into sentences. Uses pysbd when installed, else an abbreviation-aware regex."""
    try:  # optional, better on quotes and decimals
        import pysbd  # type: ignore

        return [s.strip() for s in pysbd.Segmenter(language="en", clean=False).segment(text) if s.strip()]
    except ImportError:
        pass
    parts: list[str] = []
    start = 0
    for m in _BOUNDARY_RE.finditer(text):
        before = text[start:m.start(1)].split()
        word = before[-1] if before else ""
        if m.group(1) == "." and word and is_abbreviation(word):
            continue
        parts.append(text[start:m.end(1)].strip())
        start = m.end()
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return [p for p in parts if p]


_KEY_RE = re.compile(r"[^\w']")


def _key(word: str) -> str:
    return _KEY_RE.sub("", word.lower())


def retention(source_words: list[str], output_words: list[str]) -> float:
    """Share of source words that survive in the output, ignoring case and punctuation.

    Multiset overlap via Counter: O(n) instead of the quadratic SequenceMatcher
    this replaced. Order is not required for a retention ratio.
    """
    from collections import Counter

    a = Counter(_key(w) for w in source_words if _key(w))
    if not a:
        return 1.0
    b = Counter(_key(w) for w in output_words if _key(w))
    return sum((a & b).values()) / sum(a.values())


def word_tokens(text: str) -> list[str]:
    return re.findall(r"\S+", text)


# ---------------------------------------------------------------------------
# Stages on caption lines
# ---------------------------------------------------------------------------
@dataclass
class Line:
    text: str
    gap: bool = False          # a real pause precedes this line
    speaker: str | None = None
    start: float | None = None
    end: float | None = None
    anchor: int | None = None
    chapter: bool = False


def _gap_flags(raw_lines: list[str], segments, gap_seconds: float = GAP_SECONDS) -> list[bool] | None:
    """Pauses between caption cues. Used only when segments match the text exactly."""
    if not segments or len(segments) != len(raw_lines):
        return None
    flags: list[bool] = []
    prev = None
    for line, seg in zip(raw_lines, segments):
        text, start, dur = seg_fields(seg)
        if normalise_text(text).strip() != line.strip():
            return None
        gap = False
        if prev is not None and prev[1] is not None and prev[2] is not None and start is not None:
            gap = (start - (prev[1] + prev[2])) >= gap_seconds
        flags.append(gap)
        prev = (text, start, dur)
    return flags


def parse_lines(raw: str, segments=None, sound_tags: bool = True,
                gap_seconds: float | None = None) -> tuple[list[Line], int]:
    """Turn raw text into Line records. Returns (lines, sound-tag removals)."""
    text = normalise_text(raw)
    raw_lines = text.split("\n")
    flags = _gap_flags(raw_lines, segments, gap_seconds or GAP_SECONDS)
    starts = None
    if segments and flags is not None:
        starts = [seg_fields(s)[1] for s in segments]

    text = _VTT_HEADER_RE.sub("", text)
    text = _CUE_INDEX_RE.sub("", text)
    text = _CUE_LINE_RE.sub("", text)
    text = _HMS_PREFIX_RE.sub("", text)
    tags_removed = 0
    if sound_tags:
        tags_removed = len(_TAG_RE.findall(text))
        text = _TAG_RE.sub(" ", text)
    text = _COUNTER_LINE_RE.sub(" ", text)
    text = _TIMESTAMP_RE.sub(" ", text)

    lines_raw = text.split("\n")
    if flags is not None and len(flags) != len(lines_raw):
        flags = None
        starts = None
    if flags is None:
        flags = [False] * len(lines_raw)

    out: list[Line] = []
    speaker = None
    for i, (ln, gap) in enumerate(zip(lines_raw, flags)):
        ln = _WS_RE.sub(" ", _INLINE_TAG_RE.sub("", ln)).strip()
        if not ln:
            continue
        m = _VOICE_RE.match(ln)
        if m:
            speaker = m.group(1).strip()
            ln = ln[m.end():].strip()
            if not ln:
                continue
        if _CHAPTER_RE.fullmatch(ln):
            out.append(Line(text=ln, chapter=True, anchor=i))
            continue
        start = starts[i] if starts else None
        out.append(Line(text=ln, gap=gap, speaker=speaker, start=start, anchor=i))
    return out, tags_removed


def dedupe_rolling(lines: list[Line]) -> tuple[list[Line], int]:
    """Remove words that repeat across overlapping auto-caption cues.

    Each rolling cue often starts with the last words of the cue before it. Only
    runs of at least two matching words are removed, so a single repeated word
    is kept. Returns (lines, words removed).
    """
    kept: list[Line] = []
    removed = 0
    prev_words: list[str] = []  # the previous cue as it was shown, before trimming
    for line in lines:
        if line.chapter:
            kept.append(line)
            prev_words = []
            continue
        words = line.text.split()
        best = 0
        for k in range(min(len(prev_words), len(words)), 1, -1):
            if [_key(w) for w in prev_words[-k:]] == [_key(w) for w in words[:k]]:
                best = k
                break
        if best:
            removed += best
            words = words[best:]
        prev_words = line.text.split()
        if not words:
            continue  # the whole cue was already on screen
        line.text = " ".join(words)
        kept.append(line)
    return kept, removed


# ---------------------------------------------------------------------------
# Join caption lines into paragraph blocks
# ---------------------------------------------------------------------------
def join_paragraphs(lines: list[Line], *, keep_chapters: bool, markdown: bool,
                    paragraph_words: int, hard_words: int, gap_seconds_min_words: int) -> list[Block]:
    blocks: list[Block] = []
    para: list[str] = []
    para_start: float | None = None
    para_end: float | None = None
    para_speaker: str | None = None
    para_anchor: int | None = None
    words = 0

    def flush() -> None:
        nonlocal words, para_start, para_end, para_speaker, para_anchor
        if para:
            blocks.append(Block(kind="paragraph", text=" ".join(para), start=para_start,
                                end=para_end, speaker=para_speaker, anchor=para_anchor))
            para.clear()
        words = 0
        para_start = para_end = para_speaker = para_anchor = None

    for line in lines:
        if line.chapter:
            flush()
            if keep_chapters:
                blocks.append(Block(kind="heading", level=2, text=line.text, anchor=line.anchor))
            continue
        speaker_changed = bool(para) and line.speaker != para_speaker
        if para and (speaker_changed or (line.gap and words >= gap_seconds_min_words)):
            flush()
        if not para:
            para_start, para_end = line.start, line.end
            para_speaker, para_anchor = line.speaker, line.anchor
        elif line.end is not None:
            para_end = line.end
        para.append(line.text)
        words += len(line.text.split())
        if words >= hard_words or (words >= paragraph_words and _ENDS_SENTENCE_RE.search(line.text)):
            flush()
    flush()
    return blocks


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------
@dataclass
class Result:
    blocks: list[Block]
    history: list[dict]


def clean_to_blocks(raw: str, *, preset: str = "default", keep_chapters: bool = True,
                    markdown: bool = False, segments=None, dedupe: bool | None = None,
                    sound_tags: bool = True) -> Result:
    """Run the full caption pipeline on raw text and return blocks plus a stage log."""
    cfg = PRESETS[preset]
    history: list[dict] = []
    lines, tags_removed = parse_lines(raw, segments=segments, sound_tags=sound_tags)
    history.append({"stage": "parse", "lines": len(lines)})
    if sound_tags:
        history.append({"stage": "sound_tags", "removed": tags_removed})
    do_dedupe = cfg["dedupe"] if dedupe is None else dedupe
    if do_dedupe:
        lines, removed = dedupe_rolling(lines)
        history.append({"stage": "dedupe", "removed_words": removed})
    blocks = join_paragraphs(
        lines, keep_chapters=keep_chapters, markdown=markdown,
        paragraph_words=cfg["paragraph_words"], hard_words=cfg["hard_words"],
        gap_seconds_min_words=cfg["gap_min_words"],
    )
    history.append({"stage": "join", "paragraphs": sum(b.kind == "paragraph" for b in blocks)})
    return Result(blocks=blocks, history=history)


def render_text_blocks(blocks: list[Block], *, markdown: bool) -> str:
    """Blocks to a single string. Markdown headings and speaker labels when requested."""
    parts: list[str] = []
    for b in blocks:
        if b.kind == "heading":
            parts.append(f"{'#' * max(1, b.level)} {b.text}" if markdown else b.text)
        else:
            text = b.text
            if b.speaker:
                text = f"**{b.speaker}:** {text}" if markdown else f"{b.speaker}: {text}"
            parts.append(text)
    joined = "\n\n".join(parts)
    joined = re.sub(r"\s+([,.;:!?])", r"\1", joined)
    joined = re.sub(r"([(\[])\s+", r"\1", joined)
    joined = re.sub(r"\s+([)\]])", r"\1", joined)
    joined = re.sub(r"([\"'“”‘’])\s+([\"'“”‘’])", r"\1\2", joined)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    joined = capitalise_sentence_starts(joined)
    return joined.strip()


def clean_text(raw: str, *, preset: str = "default", keep_chapters: bool = True,
               markdown: bool = False, segments=None, dedupe: bool | None = None,
               sound_tags: bool = True) -> str:
    """Raw transcript text to cleaned text. The string form of clean_to_blocks."""
    result = clean_to_blocks(raw, preset=preset, keep_chapters=keep_chapters, markdown=markdown,
                             segments=segments, dedupe=dedupe, sound_tags=sound_tags)
    return render_text_blocks(result.blocks, markdown=markdown)


def _clean_wikipedia_auto2(doc: Document) -> Document:
    """wikipedia_auto_2 preset: Rama Wikipedia Formatter engine.

    Fetches the article through the MediaWiki Action API when the document
    carries a wikipedia.org URL, then renders citation-preserving Markdown
    (frontmatter schema, references, media, categories, attribution).
    Falls back to best-effort conversion of stored raw text/HTML."""
    from . import wiki_engine as we

    url = (doc.source_url or "").strip()
    raw = (doc.extra.get("raw_text") or "").strip()
    markdown = ""
    stats: dict = {}
    try:
        if "wikipedia.org" in url:
            article = we.WikipediaAPI.fetch(url)
            markdown, stats = we.WikipediaMarkdownBuilder(article).build()
        elif raw:
            mode = "HTML" if re.search(r"<\s*(?:p|div|h[1-6]|table|ol|ul)\b",
                                       raw, re.I) else "Auto"
            markdown = we.markdown_from_manual_input(
                raw, mode, doc.title or "Untitled", url,
                doc.language or "en", list(doc.tags))
    except Exception as exc:  # noqa: BLE001
        doc.history.append({"stage": "wikipedia_auto_2", "error": str(exc)})
        if raw:
            markdown = we.markdown_from_manual_input(
                raw, "Auto", doc.title or "Untitled", url,
                doc.language or "en", list(doc.tags))
    if not markdown.strip():
        markdown = (raw or doc.text or "").strip()
    doc.blocks = [Block(kind="paragraph", text=markdown)]
    doc.history.append({"stage": "wikipedia_auto_2", **stats})
    return doc


def _clean_code_auto01(doc: Document) -> Document:
    """code_auto_01 preset: Rama Code Transcript Formatter engine.

    Splits mixed prose/code text into the RAMA code_transcript schema —
    frontmatter, context, fenced code blocks with language guesses,
    explanation, requirements, usage and notes."""
    from . import code_engine as ce

    raw = (doc.extra.get("raw_text") or doc.text or "").strip()
    markdown, stats = ce.format_code_transcript(
        raw, title=doc.title or "", source_url=doc.source_url or "",
        source_name=doc.source_name or "", retrieved=doc.retrieved or "",
        topics=list(doc.tags))
    doc.blocks = [Block(kind="paragraph", text=markdown)]
    doc.history.append({"stage": "code_auto_01", **stats})
    return doc


def _clean_news_auto01(doc: Document) -> Document:
    """news_auto_01 preset: Rama News Formatter engine.

    Extracts article content, links and media from stored HTML or plain
    text, then emits the RAMA-NEWS Markdown schema (frontmatter, sections,
    sources, images, ingestion notes)."""
    from . import news_engine as ne

    raw = (doc.extra.get("raw_text") or doc.text or "").strip()
    base = doc.source_url or ""
    result = ne.extract_content(raw, base)
    meta = {
        "id": "",
        "headline": doc.title or result.title or "Untitled News Article",
        "author": doc.authors[0] if doc.authors else result.author,
        "publisher": result.publisher or doc.source_name,
        "published_at": doc.published or result.published_at,
        "language": doc.language or result.language or "en",
        "canonical_url": result.canonical_url or base,
        "topics": ", ".join(doc.tags),
    }
    markdown = ne.build_news_markdown(
        meta, result.content, result.links, result.removed_items,
        result.warnings, raw, result.media)
    doc.blocks = [Block(kind="paragraph", text=markdown)]
    doc.history.append({"stage": "news_auto_01",
                        "method": result.method,
                        "links": len(result.links),
                        "media": len(result.media)})
    return doc


def _clean_recipe_auto01(doc: Document) -> Document:
    """recipe_auto_01 preset: Rama Recipe Formatter engine.

    Extracts recipe data (schema.org JSON-LD when HTML is stored, else
    pasted-text parsing) and emits the rama.recipe.v1 Markdown schema."""
    from . import recipe_engine as re_

    raw = (doc.extra.get("raw_text") or doc.text or "").strip()
    page = None
    r = None
    try:
        if re.search(r"<\s*(?:html|body|div|p|script|itemtype)", raw, re.I):
            page = re_.recipe_from_html(raw, doc.source_url or "")
            r = page.get("data") or page
        else:
            r = re_.parse_pasted_recipe(raw)
    except Exception:  # noqa: BLE001
        r = None
    if not r:
        r = {"title": doc.title or "Untitled Recipe", "url": doc.source_url or "",
             "source": doc.source_name or "", "author": "", "published": "",
             "description": "", "yield": "", "prep_time": "", "cook_time": "",
             "total_time": "", "cuisine": "", "category": "", "ingredients": [],
             "instructions": [], "equipment": [], "substitutions": [],
             "storage": "", "notes": "", "nutrition": None, "images": [],
             "sections": {}, "raw": raw}
    for _k, _v in {"url": "", "source": "", "author": "", "published": "",
                   "description": "", "yield": "", "prep_time": "",
                   "cook_time": "", "total_time": "", "cuisine": "",
                   "category": "", "title": doc.title or "Untitled Recipe",
                   "ingredients": [], "instructions": [], "equipment": [],
                   "substitutions": [], "storage": "", "notes": "",
                   "nutrition": None, "images": [], "sections": {},
                   "raw": raw}.items():
        r.setdefault(_k, _v)
    markdown = re_.build_recipe_markdown(
        r, topics=list(doc.tags), language=doc.language or "en",
        page_data=page)
    doc.blocks = [Block(kind="paragraph", text=markdown)]
    doc.history.append({"stage": "recipe_auto_01",
                        "ingredients": len(r.get("ingredients") or []),
                        "instructions": len(r.get("instructions") or [])})
    return doc


def _clean_procedure_auto01(doc: Document) -> Document:
    """procedure_auto_01 preset: Rama Universal Procedure Formatter engine.

    Fetches/extracts page content and normalizes it into the
    rama.procedure.v1 Markdown schema with applicability, safety and
    RAG-processing sections."""
    from . import procedure_engine as pe

    raw = (doc.extra.get("raw_text") or doc.text or "").strip()
    url = doc.source_url or ""
    page = None
    source_text = raw
    try:
        if url and not re.search(r"<\s*(?:html|body|div|p)\b", raw, re.I):
            html_text, final_url, _headers = pe.fetch_page(url)
            page = pe.extract_page(html_text, final_url or url)
            source_text = page.get("markdown") or page.get("content") or raw
            url = final_url or url
        elif re.search(r"<\s*(?:html|body|article|main|div|p)\b", raw, re.I):
            page = pe.extract_page(raw, url)
            source_text = page.get("markdown") or page.get("content") or raw
    except Exception:  # noqa: BLE001
        page = None
    markdown = pe.build_procedure_markdown(
        source_text, page=page, title=doc.title or "",
        url=url, source=doc.source_name or "",
        author=", ".join(doc.authors), published=doc.published,
        language=doc.language or "en", topics=list(doc.tags))
    doc.blocks = [Block(kind="paragraph", text=markdown)]
    doc.history.append({"stage": "procedure_auto_01",
                        "method": "html" if page else "text"})
    return doc


def _generate_rama_metadata(doc: Document) -> dict[str, Any]:
    """Generate Rama AI schema metadata from a document.

    Returns a dict with the rama schema fields:
    - record_id: unique identifier based on source and timestamp
    - collection: always "rama_master_knowledge"
    - kind: "knowledge_qa" for now (could be inferred later)
    - title: from document title
    - text: from document text
    - tags: auto-generated from content or existing tags
    - created_at: from document.retrieved or current time
    - updated_at: current time
    - extensions: dynamic pool of extensions based on content analysis
    """
    from . import topics

    # Generate record_id based on source and content hash
    source_slug = re.sub(r"[^a-z0-9]+", "_", (doc.source_type or "unknown").lower())
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    record_id = f"{source_slug}_{doc.raw_hash[:8]}_{timestamp}"

    # Generate tags if not present
    if not doc.tags:
        try:
            topics.annotate(doc)
            generated_tags = doc.extra.get("topics", [])
        except Exception:
            generated_tags = []
    else:
        generated_tags = list(doc.tags)

    # Get timestamps
    created_at = doc.retrieved if doc.retrieved else datetime.now().isoformat(timespec="seconds")
    updated_at = datetime.now().isoformat(timespec="seconds")

    # Generate dynamic extensions pool
    extensions = _generate_extensions_pool(doc)

    return {
        "record_id": record_id,
        "collection": "rama_master_knowledge",
        "kind": "knowledge_qa",
        "title": doc.title or "Untitled",
        "text": doc.text or "",
        "tags": generated_tags,
        "created_at": created_at,
        "updated_at": updated_at,
        "extensions": extensions,
    }


def _generate_extensions_pool(doc: Document) -> dict[str, Any]:
    """Generate a dynamic pool of extensions based on document content analysis.

    Only includes extensions that have meaningful values for the specific document.
    This allows the schema to be flexible and context-aware.
    """
    extensions: dict[str, Any] = {}
    text_lower = (doc.title + " " + doc.text).lower()
    word_count = doc.word_count

    # --- Domain inference ---
    domain = _infer_domain_from_content(doc, text_lower)
    if domain and domain != "general":
        extensions["domain"] = domain

    # --- Difficulty level ---
    difficulty = _infer_difficulty_from_content(doc, word_count, text_lower)
    if difficulty:
        extensions["difficulty"] = difficulty

    # --- Quality score ---
    quality_score = _calculate_quality_score(doc, word_count)
    if quality_score > 0:
        extensions["quality_score"] = quality_score

    # --- Language ---
    if doc.language:
        extensions["language"] = doc.language

    # --- Content type ---
    content_type = _infer_content_type(doc, text_lower)
    if content_type:
        extensions["content_type"] = content_type

    # --- Educational level ---
    edu_level = _infer_educational_level(doc, text_lower)
    if edu_level:
        extensions["educational_level"] = edu_level

    # --- Media type ---
    if doc.source_type:
        media_type_map = {
            "youtube": "video",
            "video": "video",
            "web": "web",
            "file": "document",
            "pdf": "document",
            "docx": "document",
        }
        media_type = media_type_map.get(doc.source_type, "text")
        extensions["media_type"] = media_type

    # --- Has code blocks ---
    if _has_code_blocks(doc, text_lower):
        extensions["has_code"] = True

    # --- Has math ---
    if _has_math_content(doc, text_lower):
        extensions["has_math"] = True

    # --- Reading time ---
    if doc.reading_time > 0:
        extensions["reading_time_minutes"] = doc.reading_time

    # --- Word count ---
    if word_count > 0:
        extensions["word_count"] = word_count

    # --- Speaker count (for transcripts) ---
    speaker_count = _count_speakers(doc)
    if speaker_count > 0:
        extensions["speaker_count"] = speaker_count

    # --- Duration (for video/audio with timing) ---
    duration = _calculate_duration(doc)
    if duration > 0:
        extensions["duration_seconds"] = duration

    # --- Topic density ---
    if doc.tags and word_count > 0:
        extensions["topic_density"] = len(doc.tags) / word_count

    # --- Sentence complexity ---
    sentence_complexity = _calculate_sentence_complexity(doc.text)
    if sentence_complexity > 0:
        extensions["avg_sentence_length"] = sentence_complexity

    # --- Has citations/references ---
    if _has_citations(doc, text_lower):
        extensions["has_citations"] = True

    # --- Is tutorial ---
    if _is_tutorial(doc, text_lower):
        extensions["is_tutorial"] = True

    # --- Has examples ---
    if _has_examples(doc, text_lower):
        extensions["has_examples"] = True

    # --- Prerequisites (inferred) ---
    prerequisites = _infer_prerequisites(doc, text_lower)
    if prerequisites:
        extensions["prerequisites"] = prerequisites

    return extensions


def _infer_domain_from_content(doc: Document, text_lower: str) -> str:
    """Infer domain from source type and content keywords."""
    # Map source types to initial domains
    domain_map = {
        "youtube": "video_education",
        "video": "video_education",
        "web": "web_article",
        "file": "document",
        "pdf": "document",
        "docx": "document",
    }
    domain = domain_map.get(doc.source_type, "general")

    # Refine based on title/content keywords
    domain_keywords = {
        "computer_science": ["computer", "programming", "code", "software", "algorithm", "data structure", "api", "database"],
        "mathematics": ["math", "calculus", "algebra", "geometry", "statistics", "theorem", "proof", "equation"],
        "science": ["physics", "chemistry", "biology", "science", "experiment", "molecule", "atom", "cell"],
        "history": ["history", "historical", "ancient", "war", "century", "empire", "civilization", "revolution"],
        "business": ["business", "economics", "finance", "market", "startup", "entrepreneur", "investment", "economy"],
        "humanities": ["philosophy", "ethics", "religion", "literature", "art", "culture", "society"],
        "health": ["health", "medicine", "medical", "disease", "treatment", "nutrition", "fitness"],
        "technology": ["technology", "tech", "innovation", "ai", "machine learning", "robotics", "cryptocurrency"],
        "law": ["law", "legal", "court", "justice", "rights", "constitution", "regulation"],
        "education": ["education", "teaching", "learning", "school", "university", "curriculum", "pedagogy"],
    }

    for d, keywords in domain_keywords.items():
        if any(kw in text_lower for kw in keywords):
            return d

    return domain


def _infer_difficulty_from_content(doc: Document, word_count: int, text_lower: str) -> str:
    """Infer difficulty level from document characteristics."""
    # Base difficulty on word count
    if word_count < 300:
        base_difficulty = "beginner"
    elif word_count < 1000:
        base_difficulty = "intermediate"
    else:
        base_difficulty = "advanced"

    # Adjust based on content complexity indicators
    advanced_indicators = ["theorem", "proof", "advanced", "complex", "sophisticated", "graduate", "phd"]
    beginner_indicators = ["introduction", "basics", "beginner", "101", "getting started", "overview"]

    advanced_count = sum(1 for kw in advanced_indicators if kw in text_lower)
    beginner_count = sum(1 for kw in beginner_indicators if kw in text_lower)

    if advanced_count > beginner_count:
        return "advanced"
    elif beginner_count > advanced_count:
        return "beginner"

    return base_difficulty


def _calculate_quality_score(doc: Document, word_count: int) -> float:
    """Calculate quality score based on document characteristics."""
    score = 0.5  # Base score

    # Word count factor (prefer moderate length)
    if 200 <= word_count <= 2000:
        score += 0.2
    elif word_count > 0:
        score += 0.1

    # Has title
    if doc.title:
        score += 0.1

    # Has tags
    if doc.tags:
        score += 0.1

    # Has structured content (headings, etc.)
    if any(b.kind == "heading" for b in doc.blocks):
        score += 0.1

    # Has source URL
    if doc.source_url:
        score += 0.05

    # Has author
    if doc.authors:
        score += 0.05

    # Cap at 1.0
    return min(score, 1.0)


def _infer_content_type(doc: Document, text_lower: str) -> str:
    """Infer content type from document characteristics."""
    content_type_keywords = {
        "tutorial": ["tutorial", "how to", "step by step", "guide", "walkthrough"],
        "lecture": ["lecture", "class", "course", "professor", "university"],
        "article": ["article", "post", "blog", "news"],
        "documentation": ["documentation", "docs", "reference", "manual"],
        "interview": ["interview", "q&a", "conversation", "discussion"],
        "review": ["review", "analysis", "critique", "overview"],
        "case_study": ["case study", "example", "use case"],
    }

    for content_type, keywords in content_type_keywords.items():
        if any(kw in text_lower for kw in keywords):
            return content_type

    # Default based on source type
    if doc.source_type in ("youtube", "video"):
        return "video_content"
    elif doc.source_type == "web":
        return "web_content"

    return "text_content"


def _infer_educational_level(doc: Document, text_lower: str) -> str:
    """Infer educational level from content."""
    level_keywords = {
        "k12": ["elementary", "middle school", "high school", "k-12", "grade"],
        "undergraduate": ["undergraduate", "bachelor", "college", "101", "intro"],
        "graduate": ["graduate", "master", "phd", "doctoral", "thesis", "dissertation"],
        "professional": ["professional", "industry", "certification", "workplace"],
    }

    for level, keywords in level_keywords.items():
        if any(kw in text_lower for kw in keywords):
            return level

    return None


def _has_code_blocks(doc: Document, text_lower: str) -> bool:
    """Check if document contains code blocks."""
    code_indicators = ["```", "function(", "def ", "class ", "import ", "const ", "let ", "var "]
    return any(indicator in text_lower for indicator in code_indicators)


def _has_math_content(doc: Document, text_lower: str) -> bool:
    """Check if document contains mathematical content."""
    math_indicators = ["equation", "formula", "theorem", "proof", "integral", "derivative", "∫", "∑", "√"]
    return any(indicator in text_lower for indicator in math_indicators)


def _count_speakers(doc: Document) -> int:
    """Count unique speakers in transcript blocks."""
    speakers = {b.speaker for b in doc.blocks if b.speaker}
    return len(speakers)


def _calculate_duration(doc: Document) -> float:
    """Calculate duration from caption timing if available."""
    end_times = [b.end for b in doc.blocks if b.end is not None]
    if end_times:
        return max(end_times)
    return 0.0


def _calculate_sentence_complexity(text: str) -> float:
    """Calculate average sentence length as a complexity metric."""
    if not text:
        return 0.0
    sentences = re.split(r"[.!?]+", text)
    sentences = [s.strip() for s in sentences if s.strip()]
    if not sentences:
        return 0.0
    return sum(len(s.split()) for s in sentences) / len(sentences)


def _has_citations(doc: Document, text_lower: str) -> bool:
    """Check if document has citations or references."""
    citation_indicators = ["reference", "citation", "bibliography", "source:", "according to", "et al"]
    return any(indicator in text_lower for indicator in citation_indicators)


def _is_tutorial(doc: Document, text_lower: str) -> bool:
    """Check if document is a tutorial."""
    tutorial_indicators = ["tutorial", "how to", "step by step", "guide", "learn to", "follow these steps"]
    return any(indicator in text_lower for indicator in tutorial_indicators)


def _has_examples(doc: Document, text_lower: str) -> bool:
    """Check if document contains examples."""
    example_indicators = ["example", "for instance", "such as", "like:", "e.g.", "for example"]
    return any(indicator in text_lower for indicator in example_indicators)


def _infer_prerequisites(doc: Document, text_lower: str) -> list[str]:
    """Infer prerequisites from content."""
    prerequisites = []

    # Common prerequisite keywords
    prereq_map = {
        "programming": ["python", "javascript", "programming", "coding"],
        "mathematics": ["algebra", "calculus", "statistics"],
        "statistics": ["probability", "math"],
        "machine learning": ["python", "statistics", "linear algebra"],
        "web development": ["html", "css", "javascript"],
    }

    for prereq, keywords in prereq_map.items():
        if any(kw in text_lower for kw in keywords):
            prerequisites.append(prereq)

    return prerequisites[:5]  # Limit to top 5


def _clean_youtube_auto(doc: Document) -> Document:
    """youtube-auto preset: Standard cleaning with Rama AI schema metadata.

    Performs the standard TFCC cleaning pipeline (dedupe, paragraph joining, etc.)
    and then generates Rama AI schema metadata automatically based on content
    and timing information."""
    cfg = PRESETS["youtube-auto"]

    # Sound cues like [music] are meant to go, so they do not count as lost content.
    source_words = _TAG_RE.sub(" ", doc.text).split()
    if any(b.kind == "caption" for b in doc.blocks):
        lines: list[Line] = []
        removed_tags = 0
        for b in doc.blocks:
            if b.kind == "heading":
                lines.append(Line(text=b.text, chapter=True, anchor=b.anchor))
                continue
            if b.kind != "caption":
                continue
            raw_text = normalise_text(b.text)
            removed_tags += len(_TAG_RE.findall(raw_text))
            t = _WS_RE.sub(" ", _TAG_RE.sub(" ", raw_text)).strip()
            if not t:
                continue
            if _CHAPTER_RE.fullmatch(t):
                lines.append(Line(text=t, chapter=True, anchor=b.anchor))
            else:
                lines.append(Line(text=t, speaker=b.speaker, start=b.start,
                                  end=b.end, anchor=b.anchor))
        doc.history.append({"stage": "sound_tags", "removed": removed_tags})
        do_dedupe = cfg["dedupe"] and doc.transcript_type != "Manual"
        if do_dedupe:
            lines, removed = dedupe_rolling(lines)
            doc.history.append({"stage": "dedupe", "removed_words": removed})
        doc.blocks = join_paragraphs(
            lines, keep_chapters=True, markdown=True,
            paragraph_words=cfg["paragraph_words"], hard_words=cfg["hard_words"],
            gap_seconds_min_words=cfg["gap_min_words"],
        )
        for b in doc.blocks:
            if b.kind == "paragraph":
                b.text = normalise_text(b.text)
    else:
        # Non-caption text: just whitespace cleanup
        doc.blocks = [Block(kind="paragraph", text=normalise_text(b.text)) for b in doc.blocks]

    # Calculate retention ratio
    final_words = doc.text.split()
    retained = len(final_words) / len(source_words) if source_words else 1.0
    doc.history.append({"stage": "retention", "ratio": retained})

    # Generate Rama AI schema metadata
    rama_metadata = _generate_rama_metadata(doc)
    doc.extra["rama_schema"] = rama_metadata
    doc.history.append({"stage": "rama_schema", "generated": True})

    return doc


def clean_document(doc: Document, preset: str = "default") -> Document:
    """Clean a Document and log each stage in its history.

    Caption blocks keep their timing and speaker through every stage. Other text
    gets whitespace and sound-tag tidying only. Source words are never rewritten,
    and the final retention ratio is logged so loss is visible.
    """
    cfg = PRESETS[preset]
    if preset == "youtube-auto":
        return _clean_youtube_auto(doc)
    if preset == "wikipedia_auto_2":
        return _clean_wikipedia_auto2(doc)
    if preset == "code_auto_01":
        return _clean_code_auto01(doc)
    if preset == "news_auto_01":
        return _clean_news_auto01(doc)
    if preset == "recipe_auto_01":
        return _clean_recipe_auto01(doc)
    if preset == "procedure_auto_01":
        return _clean_procedure_auto01(doc)
    # Sound cues like [music] are meant to go, so they do not count as lost content.
    source_words = _TAG_RE.sub(" ", doc.text).split()
    if any(b.kind == "caption" for b in doc.blocks):
        lines: list[Line] = []
        removed_tags = 0
        for b in doc.blocks:
            if b.kind == "heading":
                lines.append(Line(text=b.text, chapter=True, anchor=b.anchor))
                continue
            if b.kind != "caption":
                continue
            raw_text = normalise_text(b.text)
            removed_tags += len(_TAG_RE.findall(raw_text))
            t = _WS_RE.sub(" ", _TAG_RE.sub(" ", raw_text)).strip()
            if not t:
                continue
            if _CHAPTER_RE.fullmatch(t):
                lines.append(Line(text=t, chapter=True, anchor=b.anchor))
            else:
                lines.append(Line(text=t, speaker=b.speaker, start=b.start,
                                  end=b.end, anchor=b.anchor))
        doc.history.append({"stage": "sound_tags", "removed": removed_tags})
        do_dedupe = cfg["dedupe"] and doc.transcript_type != "Manual"
        if do_dedupe:
            lines, removed = dedupe_rolling(lines)
            doc.history.append({"stage": "dedupe", "removed_words": removed})
        doc.blocks = join_paragraphs(
            lines, keep_chapters=True, markdown=True,
            paragraph_words=cfg["paragraph_words"], hard_words=cfg["hard_words"],
            gap_seconds_min_words=cfg["gap_min_words"],
        )
        for b in doc.blocks:
            if b.kind == "paragraph":
                b.text = capitalise_sentence_starts(b.text)
                b.text = b.text[:1].upper() + b.text[1:]
        doc.history.append({"stage": "join", "paragraphs": sum(b.kind == "paragraph" for b in doc.blocks)})
    else:
        before = len(doc.blocks)
        for b in doc.blocks:
            b.text = _WS_RE.sub(" ", _TAG_RE.sub(" ", normalise_text(b.text))).strip()
        doc.blocks = [b for b in doc.blocks if b.text]
        doc.history.append({"stage": "tidy", "blocks_before": before, "blocks_after": len(doc.blocks)})
    doc.history.append({"stage": "retention",
                        "ratio": round(retention(source_words, doc.text.split()), 4)})
    return doc
