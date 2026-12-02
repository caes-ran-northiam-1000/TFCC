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
    """Share of source words that survive in the output, in order, ignoring case and punctuation."""
    import difflib

    a = [_key(w) for w in source_words if _key(w)]
    b = [_key(w) for w in output_words if _key(w)]
    if not a:
        return 1.0
    matched = sum(block.size for block in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return matched / len(a)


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
    anchor: int | None = None
    chapter: bool = False


def _gap_flags(raw_lines: list[str], segments) -> list[bool] | None:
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
            gap = (start - (prev[1] + prev[2])) >= GAP_SECONDS
        flags.append(gap)
        prev = (text, start, dur)
    return flags


def parse_lines(raw: str, segments=None, sound_tags: bool = True,
                gap_seconds: float | None = None) -> tuple[list[Line], int]:
    """Turn raw text into Line records. Returns (lines, sound-tag removals)."""
    text = normalise_text(raw)
    raw_lines = text.split("\n")
    flags = _gap_flags(raw_lines, segments)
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
        ln = _WS_RE.sub(" ", ln).strip()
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
    para_speaker: str | None = None
    para_anchor: int | None = None
    words = 0

    def flush() -> None:
        nonlocal words, para_start, para_speaker, para_anchor
        if para:
            blocks.append(Block(kind="paragraph", text=" ".join(para), start=para_start,
                                speaker=para_speaker, anchor=para_anchor))
            para.clear()
        words = 0
        para_start = para_speaker = para_anchor = None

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
            para_start, para_speaker, para_anchor = line.start, line.speaker, line.anchor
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


def clean_document(doc: Document, preset: str = "default") -> Document:
    """Clean a Document and log each stage in its history.

    Caption blocks keep their timing and speaker through every stage. Other text
    gets whitespace and sound-tag tidying only. Source words are never rewritten,
    and the final retention ratio is logged so loss is visible.
    """
    cfg = PRESETS[preset]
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
                lines.append(Line(text=t, speaker=b.speaker, start=b.start, anchor=b.anchor))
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
