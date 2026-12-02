"""Local file adapters: txt, md, srt, vtt, html, docx, and pdf (optional library)."""

from __future__ import annotations

import re
import zipfile
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

from ..model import Block, Document, content_hash
from .web import parse_html

_SRT_TIME = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->")
_VOICE = re.compile(r"^<v(?:\.[\w.]+)?\s+([^>]+)>\s*")
_CHAPTER_LINE = re.compile(r"chapter[ \t]+\d+[ \t]*(?:[:.\-–—][ \t]*[^\n]{0,80})?", re.I)


class UnsupportedFormat(Exception):
    pass


def _finish(name: str, blocks: list[Block], source_type: str = "file") -> Document:
    text = "\n".join(b.text for b in blocks)
    return Document(
        title=Path(name).stem.replace("_", " ").replace("-", " ").strip(),
        source_name=name,
        source_type=source_type,
        retrieved=date.today().isoformat(),
        blocks=blocks,
        raw_hash=content_hash(text),
    )


def parse_caption_file(text: str, name: str = "captions") -> Document:
    """SRT or VTT. Each cue becomes a caption block with its start time and speaker."""
    blocks: list[Block] = []
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    n = 0
    while i < len(lines):
        m = _SRT_TIME.search(lines[i])
        if not m:
            i += 1
            continue
        h, mi, s, ms = (int(x) for x in m.groups())
        start = h * 3600 + mi * 60 + s + ms / 1000
        i += 1
        cue: list[str] = []
        while i < len(lines) and lines[i].strip():
            cue.append(lines[i].strip())
            i += 1
        speaker = None
        cue_text = []
        for raw in cue:
            v = _VOICE.match(raw)
            if v:
                speaker = v.group(1).strip()
                raw = raw[v.end():]
            if raw.strip():
                cue_text.append(raw.strip())
        joined = " ".join(cue_text).strip()
        if joined:
            blocks.append(Block(kind="caption", text=joined, start=start, speaker=speaker, anchor=n))
            n += 1
    if not blocks:
        raise UnsupportedFormat(f"{name}: no subtitle cues found")
    return _finish(name, blocks)


def parse_markdown(text: str, name: str = "notes.md") -> Document:
    blocks: list[Block] = []
    para: list[str] = []

    def flush():
        if para:
            blocks.append(Block(kind="paragraph", text=" ".join(s.strip() for s in para)))
            para.clear()

    for line in text.replace("\r\n", "\n").split("\n"):
        h = re.match(r"^(#{1,6})\s+(.*)$", line)
        if h:
            flush()
            blocks.append(Block(kind="heading", level=len(h.group(1)), text=h.group(2).strip()))
        elif not line.strip():
            flush()
        elif line.lstrip().startswith(">"):
            flush()
            blocks.append(Block(kind="quote", text=line.lstrip()[1:].strip()))
        else:
            para.append(line)
    flush()
    return _finish(name, blocks)


def parse_plain(text: str, name: str = "notes.txt") -> Document:
    """Plain text: blank-line separated paragraphs. Timing is not inferred."""
    chunks = [c.strip() for c in re.split(r"\n\s*\n", text.replace("\r\n", "\n")) if c.strip()]
    blocks: list[Block] = []
    for c in chunks:
        one_line = re.sub(r"\s*\n\s*", " ", c)
        if _CHAPTER_LINE.fullmatch(one_line):
            blocks.append(Block(kind="heading", level=2, text=one_line))
        else:
            blocks.append(Block(kind="paragraph", text=one_line))
    return _finish(name, blocks)


def parse_docx(path: Path) -> Document:
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    blocks: list[Block] = []
    for p in root.iter("{%s}p" % ns["w"]):
        text = "".join(t.text or "" for t in p.iter("{%s}t" % ns["w"])).strip()
        if not text:
            continue
        style = p.find("w:pPr/w:pStyle", ns)
        sval = style.get("{%s}val" % ns["w"], "") if style is not None else ""
        m = re.match(r"Heading(\d)", sval)
        if m:
            blocks.append(Block(kind="heading", level=int(m.group(1)), text=text))
        else:
            blocks.append(Block(kind="paragraph", text=text))
    return _finish(path.name, blocks, source_type="docx")


def parse_pdf(path: Path) -> Document:  # pragma: no cover - needs pymupdf
    try:
        import pymupdf4llm  # type: ignore
    except ImportError as exc:
        raise UnsupportedFormat("PDF support needs: pip install pymupdf4llm") from exc
    md = pymupdf4llm.to_markdown(str(path))
    doc = parse_markdown(md, name=path.name)
    doc.source_type = "pdf"
    return doc


def load_file(path: str | Path) -> Document:
    """Dispatch on extension. Returns a Document with raw blocks."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in (".srt", ".vtt"):
        return parse_caption_file(p.read_text(encoding="utf-8", errors="replace"), p.name)
    if ext == ".md":
        return parse_markdown(p.read_text(encoding="utf-8", errors="replace"), p.name)
    if ext == ".txt":
        return parse_plain(p.read_text(encoding="utf-8", errors="replace"), p.name)
    if ext in (".html", ".htm"):
        doc = parse_html(p.read_text(encoding="utf-8", errors="replace"), url="")
        doc.source_name = p.name
        return doc
    if ext == ".docx":
        return parse_docx(p)
    if ext == ".pdf":
        return parse_pdf(p)
    raise UnsupportedFormat(f"unsupported file type: {ext or '(none)'}")
