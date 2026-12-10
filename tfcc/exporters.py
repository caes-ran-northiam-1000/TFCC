"""Export Documents as EPUB 3, DOCX, Anki decks or an Obsidian vault.
Standard library only (zipfile and XML escaping)."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from .model import Document, slugify
from . import rama_schema

_CONTAINER = """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""


def _xhtml_body(doc: Document) -> str:
    parts = [f"<h1>{escape(doc.title or 'Untitled')}</h1>"]
    for b in doc.blocks:
        text = escape(b.text)
        if b.speaker:
            text = f"<strong>{escape(b.speaker)}:</strong> {text}"
        if b.kind == "heading":
            level = min(6, max(2, b.level or 2))
            parts.append(f"<h{level}>{escape(b.text)}</h{level}>")
        elif b.kind == "quote":
            parts.append(f"<blockquote><p>{text}</p></blockquote>")
        elif b.kind == "list":
            parts.append(f"<ul><li>{text}</li></ul>")
        else:
            parts.append(f"<p>{text}</p>")
    return "\n".join(parts)


def to_epub(doc: Document, path: str | Path) -> Path:
    path = Path(path)
    lang = (doc.language or "en").split("-")[0]
    title = escape(doc.title or "Untitled")
    creator = escape(doc.authors[0]) if doc.authors else ""
    identifier = f"urn:tfcc:{doc.id or 'unknown'}"
    xhtml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{lang}">'
        f"<head><title>{title}</title></head><body>{_xhtml_body(doc)}</body></html>"
    )
    nav = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{lang}">'
        "<head><title>Contents</title></head><body>"
        f'<nav epub:type="toc"><ol><li><a href="text.xhtml">{title}</a></li></ol></nav>'
        "</body></html>"
    )
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="bookid">{escape(identifier)}</dc:identifier>'
        f"<dc:title>{title}</dc:title><dc:language>{escape(lang)}</dc:language>"
        f"<dc:creator>{creator}</dc:creator>"
        f"<dc:source>{escape(doc.source_url)}</dc:source>"
        f"<dc:rights>{escape(doc.licence)}</dc:rights>"
        '<meta property="dcterms:modified">2026-01-01T00:00:00Z</meta>'
        "</metadata>"
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        '<item id="text" href="text.xhtml" media-type="application/xhtml+xml"/></manifest>'
        '<spine><itemref idref="text"/></spine></package>'
    )
    with zipfile.ZipFile(path, "w") as z:
        # The mimetype entry must come first and be stored uncompressed.
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", _CONTAINER)
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/nav.xhtml", nav)
        z.writestr("OEBPS/text.xhtml", xhtml)
    return path


_DOCX_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>"""

_DOCX_RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""

_DOCX_DOC_RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>"""

_DOCX_STYLES = """<?xml version="1.0" encoding="UTF-8"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
  <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>
    <w:pPr><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:sz w:val="36"/></w:rPr></w:style>
  <w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/>
    <w:pPr><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:b/><w:sz w:val="28"/></w:rPr></w:style>
</w:styles>"""


def _docx_para(text: str, style: str | None = None, bold_prefix: str | None = None) -> str:
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    runs = ""
    if bold_prefix:
        runs += f'<w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">{escape(bold_prefix)} </w:t></w:r>'
    runs += f'<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'
    return f"<w:p>{ppr}{runs}</w:p>"


def to_docx(doc: Document, path: str | Path) -> Path:
    path = Path(path)
    body = [_docx_para(doc.title or "Untitled", "Heading1")]
    for b in doc.blocks:
        if b.kind == "heading":
            body.append(_docx_para(b.text, "Heading2" if b.level <= 2 else "Heading2"))
        else:
            body.append(_docx_para(b.text, bold_prefix=(f"{b.speaker}:" if b.speaker else None)))
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(body)}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _DOCX_CONTENT_TYPES)
        z.writestr("_rels/.rels", _DOCX_RELS)
        z.writestr("word/_rels/document.xml.rels", _DOCX_DOC_RELS)
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", _DOCX_STYLES)
    return path


# -- collections of documents -------------------------------------------------

def to_epub_anthology(docs: list[Document], path: str | Path, title: str = "TFCC Anthology") -> Path:
    """Several documents as one EPUB, each starting on a new page."""
    path = Path(path)
    lang = "en"
    sections = []
    toc_items = []
    for i, doc in enumerate(docs):
        dlang = (doc.language or "en").split("-")[0]
        lang = dlang or lang
        heading = doc.title or doc.id
        body = _xhtml_body(doc)
        body = body.split("</h1>", 1)[-1]  # _xhtml_body leads with its own <h1>
        sections.append(
            f'<section id="doc{i}"><h1>{escape(heading)}</h1>{body}'
            '<div style="page-break-after: always"></div></section>')
        toc_items.append(f'<li><a href="#doc{i}">{escape(heading)}</a></li>')
    xhtml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="{lang}">'
        f"<head><title>{escape(title)}</title></head><body>"
        + "".join(sections) + "</body></html>"
    )
    nav = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
        f'xml:lang="{lang}"><head><title>Contents</title></head><body>'
        f'<nav epub:type="toc"><ol>{"".join(toc_items)}</ol></nav></body></html>'
    )
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="bookid">urn:tfcc:anthology:{docs[0].id if docs else "empty"}</dc:identifier>'
        f"<dc:title>{escape(title)}</dc:title><dc:language>{escape(lang)}</dc:language>"
        '<meta property="dcterms:modified">2026-01-01T00:00:00Z</meta>'
        "</metadata>"
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        '<item id="text" href="text.xhtml" media-type="application/xhtml+xml"/></manifest>'
        '<spine><itemref idref="text"/></spine></package>'
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", _CONTAINER)
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/nav.xhtml", nav)
        z.writestr("OEBPS/text.xhtml", xhtml)
    return path


def _anki_text(value: str) -> str:
    return " ".join(str(value).split())


def to_anki(docs: list[Document], path: str | Path) -> Path:
    """A plain-text Anki import file: one card per document.

    Front: title. Back: summary (when annotated) or the opening sentences,
    plus source and tags on the last line.
    """
    path = Path(path)
    lines = [
        "#separator:tab",
        "#html:true",
        "#notetype column:Notetype",
        "Basic\tBasic",
        "#deck column:Deck",
        "TFCC",
        "#tags column:Tags",
        "tfcc",
    ]
    for d in docs:
        title = _anki_text(d.title or d.id)
        summary = d.extra.get("summary")
        if summary:
            back = "<br>".join(_anki_text(s) for s in summary)
        else:
            back = _anki_text(d.text[:600])
        meta = " — ".join(x for x in [d.source_name or d.source_url, ", ".join(d.tags)] if x)
        front = f"{title}<br><small>{_anki_text(d.source_name or d.source_type)}</small>"
        back_html = f"{back}<br><small>{_anki_text(meta)}</small>" if meta else back
        lines.append(f"{front}\t{back_html}\tBasic\tTFCC\ttfcc {d.source_type}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def to_obsidian(docs: list[Document], folder: str | Path) -> Path:
    """One Markdown note per document, Obsidian-style.

    Tags become `#tags`, entities and co-occurring topics become `[[wikilinks]]`
    when they match another document's title in the set.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    titles = {slugify(d.title or d.id): (d.title or d.id) for d in docs}
    written = []
    for d in docs:
        name = slugify(d.title or d.id)
        fm = ["---", f'title: "{d.title or "Untitled"}"']
        if d.tags:
            fm.append("tags: [" + ", ".join(json_tag(t) for t in d.tags) + "]")
        if d.source_url:
            fm.append(f'source: "{d.source_url}"')
        fm.append("---")
        links = set()
        for e in d.extra.get("entities") or []:
            key = slugify(e.get("name", ""))
            if key in titles and key != name:
                links.add(titles[key])
        body = ["", f"# {d.title or 'Untitled'}", ""]
        summary = d.extra.get("summary")
        if summary:
            body += ["> " + " ".join(summary), ""]
        if links:
            body += ["Related: " + " ".join(f"[[{t}]]" for t in sorted(links)), ""]
        for b in d.blocks:
            text = b.text
            if b.speaker:
                text = f"**{b.speaker}:** {text}"
            if b.kind == "heading":
                body += [f"{'#' * min(6, max(2, b.level))} {text}", ""]
            else:
                body += [text, ""]
        path = folder / f"{name}.md"
        path.write_text("\n".join(fm + body).rstrip() + "\n", encoding="utf-8")
        written.append(path)
    return folder


def json_tag(tag: str) -> str:
    return json.dumps(tag)


def to_rama_schema(doc: Document, path: str | Path, **kwargs: Any) -> Path:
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
