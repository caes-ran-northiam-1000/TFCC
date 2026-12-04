"""Rama Wikipedia Formatter engine — extracted from rama_wikipedia_formatter.py.

Stdlib-only core: MediaWiki Action API fetch + rendered-HTML to
citation-preserving Markdown. GUI classes are not included.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional


APP_VERSION = "1.0.0"
USER_AGENT = f"RamaWikipediaFormatter/{APP_VERSION} (educational corpus ingestion)"
DEFAULT_LICENSE = "CC BY-SA 4.0; verify applicable exceptions and media licenses"


APP_NOTES = r"""# Wikipedia → Clean Markdown → RAG

The formatter cleans Wikipedia article content without intentionally
paraphrasing or discarding substantive information. It aims to remove page
interface noise while preserving the article's meaning, structure and evidence
trail. Always review the result before adding it to a corpus.

## What it preserves

- Article title, introduction and heading hierarchy.
- Paragraphs, lists, quotations and tables.
- Infoboxes and mathematical expressions.
- Inline citations linked to numbered bibliography entries.
- Extracted references with clickable links.
- Further reading, See also and External links.
- Image captions and Wikimedia file-page references.
- Categories, editorial notices and revision provenance.
- Attribution and licensing notes.

## How to use

### 1. Install

```bash
pip install PySide6
```

### 2. Run

```bash
python rama_wikipedia_formatter.py
```

### 3. Fetch a Wikipedia article

Paste a Wikipedia article URL into the Source field. For example:

https://en.wikipedia.org/wiki/Emily_Dickinson

Click **Fetch Wikipedia Article**. The application retrieves the article
through Wikimedia's MediaWiki Action API, including rendered article content
and available revision information.

### 4. Review and save

The left pane accepts optional pasted HTML, copied article text or wikitext.
The right pane displays the generated Markdown. Review the result, correct any
extraction issues, and save it as a `.md` file before indexing it.

## Integration into an existing PySide6 application

Import the embeddable widget and add it to the host application's layout:

```python
from rama_wikipedia_formatter import RamaWikipediaFormatter

self.wikipedia_formatter = RamaWikipediaFormatter()
your_layout.addWidget(self.wikipedia_formatter)
```

`RamaWikipediaFormatter` is the reusable widget. The standalone window is only
a host for that widget and can be omitted when embedding it in another app.

## Ingestion modes and fidelity

| Mode | Fidelity |
|---|---|
| Fetch Wikipedia URL | Preferred: rendered article HTML, available citation links and revision metadata from the API. |
| Paste HTML/text/wikitext | Best-effort: depends on the supplied material; copied plain text may have lost citations, links, tables or structure. |

Use URL fetching whenever possible. Use pasted content when an API fetch is
unavailable or when processing an already-saved source snapshot. Select the
matching input format when using the manual-input route.

## Important distinction and limitations

The formatter preserves the available evidence trail; it does not independently
verify Wikipedia's cited publications, establish that a cited source supports
every associated claim, or verify the licensing of every media asset. A
Wikipedia citation is a traceable reference, not automatic proof of a claim.

Wikipedia article text and individual images or other media may have different
reuse terms. The output includes attribution and licensing notes, but users must
inspect the applicable license and attribution requirements for each asset
before reuse or redistribution.

The conversion is intended to preserve substantive content, not every piece of
Wikipedia page chrome. Navigation, edit controls, scripts, styling and other
non-article interface elements are intentionally removed. Review tables,
mathematical expressions, unusual templates, reference mappings, images and
article completeness before indexing.

## Corpus / RAG guidance

- Treat each saved Markdown file as one source document.
- Preserve its page ID, revision ID, revision timestamp and permanent revision
  URL where available.
- Keep inline citation markers attached to the statements they accompany.
- Keep the bibliography in the same document so citation targets remain local.
- Keep source attribution and license notes when copying or redistributing.
- Generate retrieval chunks downstream; retain the parent document ID and
  section heading path on every chunk.
- Do not mark cited sources as independently verified unless they have actually
  been retrieved and checked.

## Verification and runtime requirements

The formatter can be syntax-checked with Python's `py_compile`. Running the
interactive application requires PySide6 and a working desktop display
environment. A successful syntax check does not by itself prove that a GUI
session, network fetch, article conversion or every Wikipedia page layout has
been tested.
"""


# -----------------------------------------------------------------------------
# HTML DOM: a small stdlib-only tree, sufficient for MediaWiki parse output.
# -----------------------------------------------------------------------------
@dataclass
class Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list["Node | str"] = field(default_factory=list)
    parent: Optional["Node"] = None

    def attr(self, key: str, default: str = "") -> str:
        return self.attrs.get(key.lower(), default)

    def classes(self) -> set[str]:
        return set(self.attr("class").split())

    def has_class(self, *names: str) -> bool:
        c = self.classes()
        return any(name in c for name in names)

    def descendants(self, tag: Optional[str] = None):
        for child in self.children:
            if isinstance(child, Node):
                if tag is None or child.tag == tag:
                    yield child
                yield from child.descendants(tag)

    def first(self, tag: Optional[str] = None, *, class_name: Optional[str] = None):
        for node in self.descendants(tag):
            if class_name is None or class_name in node.classes():
                return node
        return None

    def text_content(self, skip_noise: bool = False) -> str:
        pieces: list[str] = []
        for child in self.children:
            if isinstance(child, str):
                pieces.append(child)
            elif not (skip_noise and should_skip(child)):
                pieces.append(child.text_content(skip_noise=skip_noise))
        return "".join(pieces)


VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


class TreeParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("document")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag.lower(), {k.lower(): (v or "") for k, v in attrs}, parent=self.stack[-1])
        self.stack[-1].children.append(node)
        if tag.lower() not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        node = Node(tag.lower(), {k.lower(): (v or "") for k, v in attrs}, parent=self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        tag = tag.lower()
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(data)


# -----------------------------------------------------------------------------
# Cleaning and rendering
# -----------------------------------------------------------------------------
NOISE_CLASSES = {
    "mw-editsection", "mw-jump-link", "toc", "navbox", "vertical-navbox",
    "hatnote", "dablink", "disambigbox",
    "sistersitebox", "portal", "noprint", "metadata", "mw-empty-elt",
    "mw-indicators", "mw-references-wrap", "mw-cite-backlink", "cite-backlink",
    "plainlinks-print", "catlinks", "printfooter", "mw-authority-control",
    "authority-control", "shortdescription", "nomobile", "noexcerpt",
}
NOISE_TAGS = {"script", "style", "noscript", "form", "button", "input", "select", "textarea"}
EDITORIAL_CLASSES = {"ambox", "tmbox", "fmbox", "ombox", "cmbox", "imbox"}
SECTION_NAMES = {
    "references", "notes", "further reading", "external links", "bibliography",
    "sources", "see also", "works cited", "citations",
}


def should_skip(node: Node) -> bool:
    if node.tag in NOISE_TAGS:
        return True
    if node.has_class(*NOISE_CLASSES):
        return True
    if node.attr("aria-hidden").lower() == "true":
        return True
    if node.attr("role").lower() in {"navigation", "search", "button"}:
        return True
    return False


def norm_space(value: str) -> str:
    value = html.unescape(value).replace("\xa0", " ")
    value = re.sub(r"[ \t\r\f\v]+", " ", value)
    return value


def absolute_url(href: str, base: str) -> str:
    href = (href or "").strip()
    if not href or href.startswith(("javascript:", "data:")):
        return ""
    return urllib.parse.urljoin(base, href)


def heading_text(node: Node) -> str:
    return norm_space(node.text_content(skip_noise=True)).strip().rstrip("[]")


def find_content_root(root: Node) -> Node:
    # MediaWiki Action API parse output usually includes mw-parser-output.
    for node in root.descendants():
        if "mw-parser-output" in node.classes():
            return node
    return root


def collect_reference_nodes(root: Node) -> list[Node]:
    found: list[Node] = []
    seen: set[str] = set()
    # Preferred: li entries inside a references list.
    for ol in root.descendants("ol"):
        if ol.has_class("references") or "references" in ol.attr("class"):
            for li in ol.descendants("li"):
                rid = li.attr("id")
                if rid.startswith("cite_note") and rid not in seen:
                    found.append(li)
                    seen.add(rid)
    # Fallback for variants that don't mark the OL consistently.
    if not found:
        for li in root.descendants("li"):
            rid = li.attr("id")
            if rid.startswith("cite_note") and rid not in seen:
                found.append(li)
                seen.add(rid)
    return found


def citation_number_map(refs: list[Node]) -> dict[str, int]:
    return {node.attr("id"): i for i, node in enumerate(refs, start=1) if node.attr("id")}


def render_inline(node: Node, base_url: str, ref_map: dict[str, int], in_code: bool = False) -> str:
    if node.tag in {"script", "style", "noscript"} or should_skip(node):
        return ""
    if node.tag == "br":
        return "\n"
    if node.tag == "img":
        alt = norm_space(node.attr("alt")).strip()
        if node.has_class("mwe-math-fallback-image-inline") and alt:
            return f"\\({alt}\\)"
        return f"[Image: {alt}]" if alt else ""
    if node.tag == "math":
        equation = node.attr("alttext") or node.text_content()
        equation = equation.strip()
        return f"\\({equation}\\)" if equation else ""
    if node.tag == "sup" and node.has_class("reference"):
        anchor = node.first("a")
        if anchor:
            href = anchor.attr("href")
            target = href.lstrip("#")
            number = ref_map.get(target)
            marker = norm_space(anchor.text_content()).strip() or "[?]"
            if number:
                return f"[{number}](#ref-{number})"
            if re.fullmatch(r"\[\s*\d+\s*\]", marker):
                return marker
            return f"[{marker}](#{target})" if target else marker
        return ""

    inner_parts: list[str] = []
    for child in node.children:
        if isinstance(child, str):
            inner_parts.append(child)
        else:
            inner_parts.append(render_inline(child, base_url, ref_map, in_code))
    value = "".join(inner_parts)

    if node.tag == "a":
        href = node.attr("href")
        text = norm_space(value).strip()
        target = href.lstrip("#") if href.startswith("#") else ""
        if target in ref_map:
            n = ref_map[target]
            return f"[{n}](#ref-{n})"
        if href.startswith("#"):
            return text
        url = absolute_url(href, base_url)
        if not url or not text:
            return text
        # Internal links remain useful to readers and for entity navigation.
        return f"[{text}]({url})"
    if node.tag in {"strong", "b"}:
        return f"**{value.strip()}**" if value.strip() else value
    if node.tag in {"em", "i", "cite"}:
        return f"*{value.strip()}*" if value.strip() else value
    if node.tag in {"code", "kbd", "samp"}:
        text = value.strip()
        if not text:
            return ""
        ticks = "`" * (max((len(m.group(0)) for m in re.finditer(r"`+", text)), default=0) + 1)
        return f"{ticks}{text}{ticks}"
    if node.tag in {"del", "s", "strike"}:
        return f"~~{value.strip()}~~" if value.strip() else value
    if node.tag == "sub":
        return f"~{value.strip()}~"
    if node.tag == "sup":
        return f"^{value.strip()}^"
    return value


def clean_inline(node: Node, base_url: str, ref_map: dict[str, int]) -> str:
    text = render_inline(node, base_url, ref_map)
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def direct_text(node: Node, base_url: str, ref_map: dict[str, int]) -> str:
    return clean_inline(node, base_url, ref_map)


def render_list(node: Node, base_url: str, ref_map: dict[str, int], depth: int = 0) -> str:
    ordered = node.tag == "ol"
    items: list[str] = []
    index = 1
    for child in node.children:
        if not isinstance(child, Node) or child.tag != "li" or should_skip(child):
            continue
        # Render direct content while handling nested lists separately.
        direct_parts: list[str] = []
        nested_parts: list[str] = []
        for sub in child.children:
            if isinstance(sub, str):
                direct_parts.append(sub)
            elif sub.tag in {"ul", "ol"}:
                nested_parts.append(render_list(sub, base_url, ref_map, depth + 1))
            elif not should_skip(sub):
                if sub.tag in {"p", "div"}:
                    direct_parts.append(clean_inline(sub, base_url, ref_map))
                else:
                    direct_parts.append(render_inline(sub, base_url, ref_map))
        text = norm_space("".join(direct_parts)).strip()
        marker = f"{index}. " if ordered else "- "
        indent = "  " * depth
        if text:
            items.append(indent + marker + text)
        for nested in nested_parts:
            items.append(nested)
        index += 1
    return "\n".join(items)


def table_to_markdown(table: Node, base_url: str, ref_map: dict[str, int]) -> str:
    rows: list[list[str]] = []
    for tr in table.descendants("tr"):
        cells = []
        for cell in tr.children:
            if isinstance(cell, Node) and cell.tag in {"th", "td"}:
                txt = clean_inline(cell, base_url, ref_map)
                txt = re.sub(r"\s*\n\s*", "<br>", txt)
                txt = txt.replace("|", "\\|").strip()
                cells.append(txt)
        if cells:
            rows.append(cells)
    if not rows:
        return ""

    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    # Infoboxes are best represented as compact key/value facts.
    if table.has_class("infobox"):
        lines = ["| Field | Value |", "|---|---|"]
        for row in rows:
            key = row[0]
            value = " / ".join(x for x in row[1:] if x)
            if key and value:
                lines.append(f"| {key} | {value} |")
        return "\n".join(lines)

    lines = ["| " + " | ".join(rows[0]) + " |", "| " + " | ".join(["---"] * width) + " |"]
    for row in rows[1:]:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def figure_to_markdown(node: Node, base_url: str, ref_map: dict[str, int]) -> str:
    img = node.first("img")
    if not img:
        return ""
    alt = norm_space(img.attr("alt")).strip()
    link = node.first("a")
    file_href = absolute_url(link.attr("href"), base_url) if link else ""
    caption_node = node.first(class_name="thumbcaption") or node.first("figcaption")
    caption = clean_inline(caption_node, base_url, ref_map) if caption_node else ""
    label = caption or alt or "Wikipedia image"
    if file_href:
        return f"**Image:** [{label}]({file_href})"
    return f"**Image:** {label}"


def flatten_blocks(node: Node):
    """Yield meaningful block elements in document order, flattening wrappers."""
    for child in node.children:
        if not isinstance(child, Node) or should_skip(child):
            continue
        if child.tag in {"h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "table", "figure", "hr", "pre", "blockquote"}:
            yield child
        elif child.tag == "div" and (child.first("img") and (child.first(class_name="thumbcaption") or child.first("figcaption"))):
            yield child
        else:
            yield from flatten_blocks(child)


def block_to_markdown(node: Node, base_url: str, ref_map: dict[str, int]) -> str:
    if node.tag.startswith("h") and len(node.tag) == 2 and node.tag[1].isdigit():
        level = min(6, max(2, int(node.tag[1])))
        title = heading_text(node)
        return f"{'#' * level} {title}" if title else ""
    if node.tag == "p":
        return clean_inline(node, base_url, ref_map)
    if node.tag in {"ul", "ol"}:
        return render_list(node, base_url, ref_map)
    if node.tag == "table":
        caption = node.first("caption")
        heading = f"**{clean_inline(caption, base_url, ref_map)}**\n\n" if caption else ""
        table = table_to_markdown(node, base_url, ref_map)
        return heading + table
    if node.tag in {"figure", "div"}:
        return figure_to_markdown(node, base_url, ref_map)
    if node.tag == "pre":
        code = node.text_content().strip("\n")
        if not code:
            return ""
        fence = "`" * max(3, max((len(m.group(0)) for m in re.finditer(r"`+", code)), default=0) + 1)
        return f"{fence}text\n{code}\n{fence}"
    if node.tag == "blockquote":
        body = clean_inline(node, base_url, ref_map)
        return "\n".join("> " + line for line in body.splitlines())
    if node.tag == "hr":
        return "---"
    return ""


# -----------------------------------------------------------------------------
# Article extraction
# -----------------------------------------------------------------------------
@dataclass
class WikiArticle:
    title: str
    language: str
    page_id: Optional[int]
    revision_id: Optional[int]
    revision_timestamp: Optional[str]
    canonical_url: str
    revision_url: str
    html: str
    categories: list[str] = field(default_factory=list)
    external_links: list[str] = field(default_factory=list)
    retrieved_at: str = ""


class WikipediaAPI:
    @staticmethod
    def parse_article_url(url: str) -> tuple[str, str, Optional[str]]:
        parsed = urllib.parse.urlparse(url.strip())
        host = (parsed.hostname or "").lower()
        if not host.endswith("wikipedia.org") or host.count(".") < 2:
            raise ValueError("Please provide a URL from a Wikipedia language domain, such as en.wikipedia.org.")
        language = host.split(".")[0]
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,11}", language):
            raise ValueError("Could not identify the Wikipedia language from the URL.")
        query = urllib.parse.parse_qs(parsed.query)
        oldid = query.get("oldid", [None])[0]
        title = ""
        m = re.search(r"/wiki/(.+)$", parsed.path)
        if m:
            title = urllib.parse.unquote(m.group(1)).replace("_", " ")
        if not title and "title" in query:
            title = query["title"][0].replace("_", " ")
        if not title and not oldid:
            raise ValueError("The URL does not contain a Wikipedia article title.")
        return language, title, oldid

    @staticmethod
    def _get_json(url: str) -> dict:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read(25 * 1024 * 1024 + 1)
        if len(raw) > 25 * 1024 * 1024:
            raise ValueError("The article response exceeded the 25 MB safety limit.")
        data = json.loads(raw.decode("utf-8"))
        if "error" in data:
            info = data["error"].get("info", "Unknown MediaWiki API error")
            raise RuntimeError(info)
        return data

    @classmethod
    def fetch(cls, url: str) -> WikiArticle:
        language, title, oldid = cls.parse_article_url(url)
        api = f"https://{language}.wikipedia.org/w/api.php"
        params = {
            "action": "parse",
            "prop": "text|tocdata|revid|categories|externallinks",
            "format": "json",
            "formatversion": "2",
        }
        if oldid:
            params["oldid"] = oldid
        else:
            params["page"] = title
        request_url = api + "?" + urllib.parse.urlencode(params)
        result = cls._get_json(request_url)
        parsed = result.get("parse") or {}
        if not parsed:
            raise RuntimeError("Wikipedia returned no article data.")

        page_title = parsed.get("title") or title
        page_id = parsed.get("pageid")
        revision_id = parsed.get("revid")
        timestamp = None
        if revision_id:
            rev_params = {
                "action": "query", "prop": "revisions",
                "revids": str(revision_id), "rvprop": "ids|timestamp",
                "format": "json", "formatversion": "2",
            }
            try:
                rev_data = cls._get_json(api + "?" + urllib.parse.urlencode(rev_params))
                pages = (rev_data.get("query") or {}).get("pages") or []
                if pages:
                    revisions = pages[0].get("revisions") or []
                    if revisions:
                        timestamp = revisions[0].get("timestamp")
            except Exception:
                # The rendered revision remains useful even if timestamp lookup fails.
                pass

        canonical = f"https://{language}.wikipedia.org/wiki/{urllib.parse.quote(page_title.replace(' ', '_'))}"
        revision_url = f"https://{language}.wikipedia.org/w/index.php?title={urllib.parse.quote(page_title.replace(' ', '_'))}&oldid={revision_id}" if revision_id else canonical
        cats = []
        for category in parsed.get("categories") or []:
            if isinstance(category, dict):
                cats.append((category.get("category") or category.get("title") or "").removeprefix("Category:").strip())
            elif category:
                cats.append(str(category).removeprefix("Category:").strip())
        ext = parsed.get("externallinks") or []
        if isinstance(ext, dict):
            ext = list(ext.values())
        return WikiArticle(
            title=page_title,
            language=language,
            page_id=page_id,
            revision_id=revision_id,
            revision_timestamp=timestamp,
            canonical_url=canonical,
            revision_url=revision_url,
            html=parsed.get("text") or "",
            categories=sorted(set(x for x in cats if x)),
            external_links=sorted(set(x for x in ext if isinstance(x, str) and x.startswith(("http://", "https://")))),
            retrieved_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )


# -----------------------------------------------------------------------------
# Markdown document builder
# -----------------------------------------------------------------------------
class WikipediaMarkdownBuilder:
    def __init__(self, article: WikiArticle, topics: Optional[list[str]] = None):
        self.article = article
        self.topics = topics or []

    def build(self) -> tuple[str, dict]:
        parser = TreeParser()
        parser.feed(self.article.html)
        root = find_content_root(parser.root)
        references = collect_reference_nodes(root)
        ref_map = citation_number_map(references)
        base = self.article.canonical_url

        body_parts: list[str] = []
        reference_heading_seen = False
        further_reading: list[str] = []
        external_section: list[str] = []
        see_also: list[str] = []
        article_notes: list[str] = []
        extra_reference_text: list[str] = []
        editorial_notices: list[str] = []
        media_records: list[str] = []

        blocks = list(flatten_blocks(root))
        # Collect editorial notices separately; don't mix maintenance prose into the article.
        for node in root.descendants():
            if node.classes() & EDITORIAL_CLASSES:
                notice = clean_inline(node, base, ref_map)
                if notice:
                    editorial_notices.append(notice)

        # Record images with captions/file-page links. Decorative icons are excluded.
        seen_media = set()
        for img in root.descendants("img"):
            if should_skip(img) or img.has_class("mwe-math-fallback-image-inline"):
                continue
            alt = norm_space(img.attr("alt")).strip()
            parent = img.parent
            file_link = ""
            while parent:
                if parent.tag == "a" and parent.attr("href"):
                    file_link = absolute_url(parent.attr("href"), base)
                    break
                parent = parent.parent
            # Only keep likely article images, not tiny UI symbols.
            width = img.attr("width")
            try:
                if width and int(width) < 45:
                    continue
            except ValueError:
                pass
            key = (alt, file_link)
            if key in seen_media or (not alt and not file_link):
                continue
            seen_media.add(key)
            if file_link:
                media_records.append(f"- [{alt or 'Wikimedia file'}]({file_link})")
            else:
                media_records.append(f"- {alt}")

        current_special: Optional[str] = None
        special_buffer: list[str] = []

        def flush_special():
            nonlocal special_buffer, current_special
            if not special_buffer or not current_special:
                special_buffer = []
                return
            text = "\n\n".join(x for x in special_buffer if x).strip()
            if current_special == "further reading":
                further_reading.extend([x for x in text.splitlines() if x.strip()])
            elif current_special == "external links":
                external_section.extend([x for x in text.splitlines() if x.strip()])
            elif current_special == "see also":
                see_also.extend([x for x in text.splitlines() if x.strip()])
            elif current_special == "notes":
                article_notes.extend([x for x in text.splitlines() if x.strip()])
            elif current_special in {"references", "bibliography", "sources", "works cited", "citations"}:
                extra_reference_text.extend([x for x in text.splitlines() if x.strip()])
            special_buffer = []

        for node in blocks:
            if node.tag.startswith("h") and len(node.tag) == 2:
                title = heading_text(node)
                normalized = re.sub(r"\s+", " ", title).lower()
                if normalized in SECTION_NAMES:
                    flush_special()
                    current_special = normalized
                    if normalized in {"references", "notes", "bibliography", "sources", "works cited", "citations"}:
                        reference_heading_seen = True
                    continue
                # A new top-level article section ends any special section.
                if int(node.tag[1]) <= 2:
                    flush_special()
                    current_special = None
                body_parts.append(block_to_markdown(node, base, ref_map))
                continue

            # Exclude the original references list from body; it is rebuilt below.
            if node.tag in {"ol", "ul"} and node.has_class("references"):
                continue
            if current_special:
                rendered = block_to_markdown(node, base, ref_map)
                if rendered:
                    special_buffer.append(rendered)
            else:
                rendered = block_to_markdown(node, base, ref_map)
                if rendered:
                    body_parts.append(rendered)

        flush_special()

        article_body = "\n\n".join(x for x in body_parts if x.strip())
        article_body = re.sub(r"\n{3,}", "\n\n", article_body).strip()
        article_body = self._remove_duplicate_headings(article_body)

        # Original references, preserving visible order and source links.
        ref_lines = []
        for number, ref_node in enumerate(references, start=1):
            # Remove backlink arrows and navigation noise while retaining source text.
            text = self._reference_text(ref_node, base, ref_map)
            if text:
                ref_lines.append(f'<a id="ref-{number}"></a>\n[{number}] {text}')

        # API external links supplement links in the rendered article section.
        # Use only the article's explicit "External links" section here. The API's
        # global externallinks list also includes citation URLs and can create a
        # noisy duplicate list; those links already remain attached to citations.
        all_external = list(dict.fromkeys(x for x in external_section if x.strip()))

        # Frontmatter: machine-readable fields, stable document ID and pinned revision.
        slug = re.sub(r"[^a-z0-9]+", "-", self.article.title.lower()).strip("-")[:60] or "article"
        doc_id = f"wiki-{self.article.language}-{slug}"
        fm = [
            "---",
            f"id: {json.dumps(doc_id, ensure_ascii=False)}",
            f"title: {json.dumps(self.article.title, ensure_ascii=False)}",
            'source: "Wikipedia"',
            'source_type: "encyclopedia"',
            f"url: {json.dumps(self.article.canonical_url, ensure_ascii=False)}",
            f"revision_url: {json.dumps(self.article.revision_url, ensure_ascii=False)}",
            f"page_id: {self.article.page_id if self.article.page_id is not None else 'null'}",
            f"revision_id: {self.article.revision_id if self.article.revision_id is not None else 'null'}",
            f"revision_timestamp: {json.dumps(self.article.revision_timestamp) if self.article.revision_timestamp else 'null'}",
            f"retrieved_at: {json.dumps(self.article.retrieved_at)}",
            f"language: {json.dumps(self.article.language)}",
            'type: "wikipedia_article"',
            f"license: {json.dumps(DEFAULT_LICENSE)}",
            "topics:",
        ]
        if self.topics:
            fm.extend(f"  - {json.dumps(topic, ensure_ascii=False)}" for topic in self.topics)
        else:
            fm[-1] = "topics: []"
        fm.append("---")

        out = fm + [
            "",
            f"# {self.article.title}",
            "",
            "> **Source:** Wikipedia contributors.",
            f"> **Article:** [{self.article.title}]({self.article.canonical_url})",
            f"> **Revision:** [{self.article.revision_id or 'current revision'}]({self.article.revision_url})",
            f"> **Retrieved:** {self.article.retrieved_at}",
            "> **Text license:** CC BY-SA 4.0, subject to applicable exceptions.",
            "> **Note:** Media assets may have separate licenses; consult each file page before reuse.",
            "",
            "## Article",
            "",
            article_body or "*No article body could be extracted. Review the input or source page.*",
        ]

        if ref_lines or extra_reference_text:
            out.extend(["", "## References", "", "\n\n".join(ref_lines + extra_reference_text)])
        elif reference_heading_seen:
            out.extend(["", "## References", "", "*A references section was present, but individual entries could not be parsed.*"])

        if article_notes:
            out.extend(["", "## Notes", "", "\n".join(article_notes)])
        if further_reading:
            out.extend(["", "## Further reading", "", "\n".join(further_reading)])
        if see_also:
            out.extend(["", "## See also", "", "\n".join(see_also)])
        if all_external:
            out.extend(["", "## External links", "", "\n".join(all_external)])
        if media_records:
            out.extend(["", "## Media references", "", *media_records])
        if self.article.categories:
            out.extend(["", "## Wikipedia categories", "", *[f"- {c}" for c in self.article.categories]])
        if editorial_notices:
            out.extend(["", "## Editorial notices", "", *[f"- {x}" for x in dict.fromkeys(editorial_notices)]])

        out.extend([
            "",
            "## Attribution and reuse",
            "",
            f"This article is derived from Wikipedia contributors, [{self.article.title}]({self.article.revision_url}).",
            "The text is generally available under CC BY-SA 4.0; confirm the applicable license and any exceptions for the specific revision.",
            "Images and other media are not assumed to share the article text license. Check each original file page for its author, license and attribution requirements.",
            "",
            "## Ingestion notes",
            "",
            "- Extraction: MediaWiki Action API rendered article HTML.",
            "- Cleanup: navigation, edit controls, scripts, styling and non-article interface elements removed.",
            "- Citations: inline citation markers linked to the extracted reference list where available; cited sources are not thereby independently verified.",
            "- Content: article wording is not intentionally paraphrased; whitespace and presentation are normalized.",
            "- Review: inspect tables, formulas, unusual templates and citation mappings before indexing.",
        ])
        markdown = "\n".join(out).rstrip() + "\n"
        stats = {
            "references": len(ref_lines),
            "citation_targets": len(ref_map),
            "media": len(media_records),
            "categories": len(self.article.categories),
            "characters": len(markdown),
            "sha256": hashlib.sha256(markdown.encode("utf-8")).hexdigest(),
        }
        return markdown, stats

    @staticmethod
    def _reference_text(node: Node, base: str, ref_map: dict[str, int]) -> str:
        def clone_without_noise(n: Node) -> Node:
            copy = Node(n.tag, dict(n.attrs))
            for child in n.children:
                if isinstance(child, str):
                    copy.children.append(child)
                elif not (child.has_class("mw-cite-backlink", "cite-backlink") or child.tag == "sup" and child.has_class("reference")):
                    copy.children.append(clone_without_noise(child))
            return copy
        clean = clone_without_noise(node)
        text = clean_inline(clean, base, {})
        text = re.sub(r"\s+", " ", text).strip()
        text = re.sub(r"^\s*\^\s*", "", text)
        return text

    @staticmethod
    def _remove_duplicate_headings(markdown: str) -> str:
        lines = markdown.splitlines()
        result = []
        previous_heading = None
        for line in lines:
            if line.startswith("## "):
                current = line.lower().strip()
                if current == previous_heading:
                    continue
                previous_heading = current
            elif line.strip():
                previous_heading = None
            result.append(line)
        return "\n".join(result)


# -----------------------------------------------------------------------------
# Manual input fallback: HTML, plain text, or basic wikitext
# -----------------------------------------------------------------------------
def markdown_from_manual_input(text: str, mode: str, title: str, source_url: str, language: str, topics: Optional[list[str]] = None) -> str:
    """Best-effort offline conversion. URL/API import is preferred for citations."""
    retrieved = datetime.now(timezone.utc).isoformat(timespec="seconds")
    topics = topics or []
    if mode == "HTML" or (mode == "Auto" and re.search(r"<\s*(?:p|div|h[1-6]|table|ol|ul)\b", text, re.I)):
        parser = TreeParser(); parser.feed(text)
        root = find_content_root(parser.root)
        refs = collect_reference_nodes(root); ref_map = citation_number_map(refs)
        blocks = [block_to_markdown(n, source_url or "https://en.wikipedia.org", ref_map) for n in flatten_blocks(root)]
        body = "\n\n".join(x for x in blocks if x)
        refs_md = []
        for i, ref in enumerate(refs, 1):
            value = WikipediaMarkdownBuilder._reference_text(ref, source_url or "https://en.wikipedia.org", ref_map)
            if value: refs_md.append(f'<a id="ref-{i}"></a>\n[{i}] {value}')
    elif mode == "Wikitext" or (mode == "Auto" and ("[[" in text or re.search(r"^={2,}.*={2,}$", text, re.M))):
        # Deliberately conservative: keep source markup visible rather than silently
        # damaging templates/citation syntax. For exact parsing, fetch the URL via API.
        body = basic_wikitext_to_markdown(text)
        refs_md = []
    else:
        body = plain_text_to_markdown(text)
        refs_md = []

    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "article"
    doc_id = f"wiki-{language}-{slug}"
    out = [
        "---", f"id: {json.dumps(doc_id)}", f"title: {json.dumps(title, ensure_ascii=False)}",
        'source: "Wikipedia"', 'source_type: "encyclopedia"',
        f"url: {json.dumps(source_url, ensure_ascii=False) if source_url else 'null'}",
        "page_id: null", "revision_id: null", "revision_timestamp: null",
        f"retrieved_at: {json.dumps(retrieved)}", f"language: {json.dumps(language)}",
        'type: "wikipedia_article"', f"license: {json.dumps(DEFAULT_LICENSE)}",
        *(["topics:", *[f"  - {json.dumps(topic, ensure_ascii=False)}" for topic in topics]] if topics else ["topics: []"]), "---",
        "", f"# {title}", "", "## Article", "", body or "*No content extracted.*",
    ]
    if refs_md: out.extend(["", "## References", "", "\n\n".join(refs_md)])
    out.extend(["", "## Attribution and reuse", "", f"Source: Wikipedia contributors, [{title}]({source_url})" if source_url else "Source: Wikipedia contributors.", "Text is generally available under CC BY-SA 4.0; verify exceptions and separately check media licenses.", "", "## Ingestion notes", "", f"- Input mode: {mode}.", "- Offline conversion; page revision metadata and API-provided categories/external links were not captured.", "- Review citation mapping and article completeness before indexing."])
    return "\n".join(out).rstrip() + "\n"


def plain_text_to_markdown(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.splitlines()]
    # Normalize excessive blank lines, retain paragraph boundaries.
    value = "\n".join(lines)
    value = re.sub(r"\n{3,}", "\n\n", value).strip()
    # Preserve numbered citation markers as text; don't invent bibliography links.
    return value


def basic_wikitext_to_markdown(text: str) -> str:
    """Basic, explicitly best-effort wikitext cleanup (not a full parser)."""
    value = text.replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"<!--.*?-->", "", value, flags=re.S)
    value = re.sub(r"\[\[(?:Category|File|Image):[^\]]*\]\]", "", value, flags=re.I)
    value = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"[\2](https://en.wikipedia.org/wiki/\1)", value)
    value = re.sub(r"\[\[([^\]]+)\]\]", r"[\1](https://en.wikipedia.org/wiki/\1)", value)
    value = re.sub(r"\[(https?://\S+)\s+([^\]]+)\]", r"[\2](\1)", value)
    value = re.sub(r"'{5}(.*?)'{5}", r"***\1***", value)
    value = re.sub(r"'{3}(.*?)'{3}", r"**\1**", value)
    value = re.sub(r"'{2}(.*?)'{2}", r"*\1*", value)
    value = re.sub(r"^\s*={6}\s*(.*?)\s*={6}\s*$", r"###### \1", value, flags=re.M)
    value = re.sub(r"^\s*={5}\s*(.*?)\s*={5}\s*$", r"##### \1", value, flags=re.M)
    value = re.sub(r"^\s*={4}\s*(.*?)\s*={4}\s*$", r"#### \1", value, flags=re.M)
    value = re.sub(r"^\s*={3}\s*(.*?)\s*={3}\s*$", r"### \1", value, flags=re.M)
    value = re.sub(r"^\s*={2}\s*(.*?)\s*={2}\s*$", r"## \1", value, flags=re.M)
    # Preserve citation templates rather than guessing their source fields.
    value = re.sub(r"<ref\b[^>]*>(.*?)</ref>", r"[\1]", value, flags=re.S | re.I)
    value = re.sub(r"<ref\b[^>]*/\s*>", "", value, flags=re.I)
    # Templates are too semantically varied for safe generic deletion.
    value = re.sub(r"\{\{\s*(?:citation needed|cn)\s*\}\}", "[citation needed]", value, flags=re.I)
    return re.sub(r"\n{3,}", "\n\n", value).strip()


# -----------------------------------------------------------------------------
# Background fetch thread
# -----------------------------------------------------------------------------
