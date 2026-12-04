"""Citations and bibliography exports, built from Document metadata.

Styles: APA 7, MLA 9, Chicago 17 (notes-bibliography entry). Exports: BibTeX, RIS,
CSL-JSON. Missing fields are reported, never guessed: "[author unknown]" appears
in the text and the field is listed in the returned `missing` list.
"""

from __future__ import annotations

import re
from datetime import date

from .model import Document

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
STYLES = ("apa", "mla", "chicago", "ieee", "vancouver", "harvard")
EXPORTS = ("bibtex", "ris", "csl-json")

_ID_RES = (
    ("doi", re.compile(r"\b(10\.\d{4,9}/[^\s\"'<>]+)", re.I)),
    ("arxiv", re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5}|[a-z\-]+/\d{7})", re.I)),
    ("isbn", re.compile(r"\bISBN(?:-13)?:?\s*([\d\-]{10,17})", re.I)),
)


def identifiers(doc: Document) -> dict:
    """Scholarly identifiers found in the URL/title/source name. Never guessed."""
    haystack = " ".join(x for x in (doc.source_url, doc.title, doc.source_name) if x)
    found = {}
    for kind, rx in _ID_RES:
        m = rx.search(haystack)
        if m:
            found[kind] = m.group(1).rstrip(".,;)")
    return found


def _ymd(value: str) -> tuple[int, int, int] | None:
    m = re.match(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", value or "")
    if not m:
        return None
    y = int(m.group(1))
    mo = int(m.group(2)) if m.group(2) else 0
    d = int(m.group(3)) if m.group(3) else 0
    if mo and not 1 <= mo <= 12:
        return None
    if d and not 1 <= d <= 31:
        return None
    return y, mo, d


def _site(doc: Document) -> str:
    if doc.source_type == "youtube":
        return "YouTube"
    return doc.source_name


def _author(doc: Document) -> tuple[str, bool]:
    names = [a for a in doc.authors if a.strip()]
    if names:
        return "; ".join(names), False
    if doc.source_type == "youtube" and doc.source_name:
        return doc.source_name, False
    return "[author unknown]", True


def _apa_date(doc: Document) -> str:
    ymd = _ymd(doc.published)
    if not ymd:
        return "n.d."
    y, mo, d = ymd
    if mo and d:
        return f"{y}, {MONTHS[mo - 1]} {d}"
    return str(y)


def _long_date(value: str) -> str:
    ymd = _ymd(value)
    if not ymd or not ymd[1]:
        return ""
    y, mo, d = ymd
    return f"{MONTHS[mo - 1]} {d}, {y}" if d else f"{MONTHS[mo - 1]} {y}"


# MLA 9 abbreviates most month names with a period; May, June and July stay whole.
_MLA_MONTHS = {"January": "Jan.", "February": "Feb.", "March": "Mar.", "April": "Apr.",
               "August": "Aug.", "September": "Sept.", "October": "Oct.", "November": "Nov.",
               "December": "Dec.", "May": "May", "June": "June", "July": "July"}


def _mla_date(value: str) -> str:
    ymd = _ymd(value)
    if not ymd or not ymd[1]:
        return ""
    y, mo, d = ymd
    month = _MLA_MONTHS[MONTHS[mo - 1]]
    return f"{d} {month} {y}" if d else f"{month} {y}"


def format_citation(doc: Document, style: str = "apa", *, markdown: bool = False) -> tuple[str, list[str]]:
    """Return (citation text, missing fields). Titles are italic (APA, Chicago) when markdown is on."""
    if style not in STYLES:
        raise ValueError(f"unknown style {style!r}; choose from {', '.join(STYLES)}")
    author, author_missing = _author(doc)
    site = _site(doc) or "[site unknown]"
    url = doc.source_url or "[no URL]"
    title = doc.title or "[untitled]"
    missing = []
    if author_missing:
        missing.append("author")
    if not doc.title:
        missing.append("title")
    if not _ymd(doc.published):
        missing.append("date")
    if not doc.source_url:
        missing.append("url")
    accessed = doc.retrieved or date.today().isoformat()
    em = (lambda s: f"*{s}*") if markdown else (lambda s: s)

    if style == "apa":
        kind = " [Video transcript]" if doc.source_type == "youtube" else ""
        text = f"{author}. ({_apa_date(doc)}). {em(title)}{kind}. {site}. {url}"
    elif style == "mla":
        pub = _mla_date(doc.published)
        when = f"{pub}, " if pub else ""
        text = f'{author}. "{title}." {em(site)}, {when}{url}. Accessed {_mla_date(accessed)}.'
    elif style == "ieee":
        year = (ymd := _ymd(doc.published)) and ymd[0] or "n.d."
        text = (f'{author}, "{title}," {site}'
                + (f", {year}." if year != "n.d." else ".")
                + f" [Online]. Available: {url}")
    elif style == "vancouver":
        year = (ymd := _ymd(doc.published)) and ymd[0] or "n.d."
        acc = accessed[:4] if accessed else ""
        text = (f"{author}. {title} [Internet]. {site}; {year}"
                + (f" [cited {acc}]" if acc else "")
                + f". Available from: {url}")
    elif style == "harvard":
        year = (ymd := _ymd(doc.published)) and ymd[0] or "n.d."
        acc = _long_date(accessed)
        text = (f"{author} ({year}) '{title}', {site}. "
                + (f"Accessed: {acc}. " if acc else "")
                + f"Available at: {url}")
    else:  # chicago
        pub = _long_date(doc.published)
        date_part = f" {pub}." if pub else ""
        text = (f'{author}. "{title}." {em(site)}.{date_part} {url}. '
                f"Accessed {_long_date(accessed)}.")
    return re.sub(r"\s+", " ", text).strip(), missing


def _bib_escape(value: str) -> str:
    return value.replace("{", "\\{").replace("}", "\\}")


def export_bibtex(doc: Document) -> str:
    author, _ = _author(doc)
    ymd = _ymd(doc.published)
    if doc.authors:
        basis = doc.authors[0].split()[-1]
    else:
        basis = (doc.title or doc.source_name or "anon").split()[0] if (doc.title or doc.source_name) else "anon"
    key_name = re.sub(r"\W+", "", basis) or "anon"
    key = f"{key_name}{ymd[0] if ymd else 'nd'}{doc.id[:6]}"
    fields = {
        "author": " and ".join(doc.authors) if doc.authors else author,
        "title": doc.title or "Untitled",
        "year": str(ymd[0]) if ymd else "",
        "url": doc.source_url,
        "howpublished": _site(doc),
        "urldate": doc.retrieved,
        "note": "Transcript" if doc.source_type == "youtube" else "",
    }
    ids = identifiers(doc)
    if ids.get("doi"):
        fields["doi"] = ids["doi"]
    if ids.get("isbn"):
        fields["isbn"] = ids["isbn"]
    body = ",\n".join(f"  {k} = {{{_bib_escape(str(v))}}}" for k, v in fields.items() if v)
    return f"@misc{{{key},\n{body}\n}}"


def export_ris(doc: Document) -> str:
    lines = ["TY  - ELEC"]
    for a in doc.authors or ([doc.source_name] if doc.source_name else []):
        lines.append(f"AU  - {a}")
    lines.append(f"TI  - {doc.title or 'Untitled'}")
    if doc.source_name:
        lines.append(f"T2  - {doc.source_name}")
    if doc.published:
        lines.append(f"PY  - {doc.published.replace('-', '/')}")
    if doc.source_url:
        lines.append(f"UR  - {doc.source_url}")
    if doc.retrieved:
        lines.append(f"Y2  - {doc.retrieved.replace('-', '/')}")
    lines.append("ER  - ")
    return "\n".join(lines)


def export_csl(doc: Document) -> dict:
    item: dict = {
        "id": doc.id,
        "type": "webpage",
        "title": doc.title or "Untitled",
        "container-title": _site(doc),
        "URL": doc.source_url,
    }
    if doc.authors:
        item["author"] = [{"literal": a} for a in doc.authors]
    ymd = _ymd(doc.published)
    if ymd:
        item["issued"] = {"date-parts": [[p for p in ymd if p]]}
    ry = _ymd(doc.retrieved)
    if ry:
        item["accessed"] = {"date-parts": [[p for p in ry if p]]}
    ids = identifiers(doc)
    if ids.get("doi"):
        item["DOI"] = ids["doi"]
    if ids.get("arxiv"):
        item["archive"] = "arXiv"
        item["archive_location"] = f"https://arxiv.org/abs/{ids['arxiv']}"
    return item


def export(doc: Document, fmt: str):
    if fmt == "bibtex":
        return export_bibtex(doc)
    if fmt == "ris":
        return export_ris(doc)
    if fmt == "csl-json":
        return export_csl(doc)
    raise ValueError(f"unknown export {fmt!r}; choose from {', '.join(EXPORTS)}")


def bibliography(docs: list[Document], style: str = "apa", *, markdown: bool = False) -> str:
    """Sorted entries in one style. Documents with missing fields are listed with a flag."""
    entries = []
    for d in docs:
        text, missing = format_citation(d, style, markdown=markdown)
        flag = f"  [missing: {', '.join(missing)}]" if missing else ""
        entries.append((_sort_key(d), text + flag))
    return "\n\n".join(text for _, text in sorted(entries))


def _sort_key(doc: Document) -> str:
    return (doc.authors[0] if doc.authors else doc.source_name or doc.title or "~").lower()


_CSL_STYLE_MAP = {
    "apa": "apa",
    "mla": "modern-language-association",
    "chicago": "chicago-author-date",
    "ieee": "ieee",
    "vancouver": "vancouver",
    "harvard": "harvard-cite-them-right",
}


def render_csl(doc: Document, style: str = "apa") -> str | None:
    """Render a citation via citeproc-py if installed; None otherwise.

    citeproc-py is optional (pip install citeproc-py). Style names are mapped to
    CSL style ids; unknown styles fall back to apa.
    """
    try:
        import citeproc  # type: ignore
        from citeproc import (Citation, CitationItem, CitationStylesBibliography,  # noqa: F401
                              CitationStylesStyle)
        from citeproc.formatter import plain  # noqa: F401
        from citeproc.source.json import CiteProcJSON  # noqa: F401
    except ImportError:
        return None
    try:
        item = export(doc, "csl-json")
        if not isinstance(item, dict):
            return None
        item = dict(item)
        item.setdefault("id", doc.id or "ref1")
        key = str(item["id"]).lower()
        csl_style = _CSL_STYLE_MAP.get(style, "apa")
        bib = citeproc.CitationStylesBibliography(
            citeproc.CitationStylesStyle(csl_style),
            citeproc.source.json.CiteProcJSON([item]),
            formatter=citeproc.formatter.plain)
        citation = citeproc.Citation([citeproc.CitationItem(key)])
        bib.register(citation)
        bib.sort()
        entries = bib.bibliography()
        if not entries:
            return None
        first = entries[0] if isinstance(entries, (list, tuple)) else entries
        text = getattr(first, "text", None) or str(first)
        return re.sub(r"<[^>]+>", "", text).strip() or None
    except Exception:  # noqa: BLE001 - citeproc internals vary; degrade quietly
        return None
