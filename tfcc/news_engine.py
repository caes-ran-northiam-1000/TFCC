"""Rama News Formatter engine — extracted core.

Stdlib-only: HTML/text news extraction, link/media records, and the
news_markdown document builder (frontmatter schema, sections, refs).
"""
from __future__ import annotations

import hashlib
import html as _html
import json
import re
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen
from html.parser import HTMLParser
from typing import Any, Optional

USER_AGENT = "RamaNewsFormatter/1.0 (news corpus ingestion)"

try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except Exception:  # noqa: BLE001
    BeautifulSoup = None
    HAS_BS4 = False


class LinkRecord:
    label: str
    url: str
    context: str = "article_body"


@dataclass
class MediaRecord:
    url: str
    alt: str = ""
    caption: str = ""
    credit: str = ""


@dataclass
class ExtractionResult:
    title: str = ""
    subtitle: str = ""
    author: str = ""
    publisher: str = ""
    published_at: str = ""
    updated_at: str = ""
    canonical_url: str = ""
    language: str = ""
    content: str = ""
    links: list[LinkRecord] = field(default_factory=list)
    media: list[MediaRecord] = field(default_factory=list)
    removed_items: list[str] = field(default_factory=list)
    method: str = "plain_text"
    warnings: list[str] = field(default_factory=list)


class SimpleHTMLExtractor(HTMLParser):
    """Stdlib fallback HTML-to-text extractor; intentionally conservative."""
    BLOCKS = {"p", "div", "section", "article", "main", "h1", "h2", "h3", "h4",
              "h5", "h6", "li", "blockquote", "tr", "br", "ul", "ol"}
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "form"}

    def __init__(self, base_url: str = ""):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.parts: list[str] = []
        self.links: list[LinkRecord] = []
        self._skip_depth = 0
        self._anchor_stack: list[tuple[str, int]] = []
        self.title_parts: list[str] = []
        self._in_title = False
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in self.SKIP:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag == "title":
            self._in_title = True
        if tag == "meta":
            key = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or "").lower()
            value = attrs.get("content", "").strip()
            if key and value:
                self.meta[key] = value
        elif tag == "link" and attrs.get("rel") and "canonical" in str(attrs.get("rel")).lower():
            self.meta["canonical"] = attrs.get("href", "")
        elif tag == "a":
            href = attrs.get("href", "")
            self._anchor_stack.append((urljoin(self.base_url, href), len(self.parts)))
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip_depth:
            self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag == "title":
            self._in_title = False
        if tag == "a" and self._anchor_stack:
            href, start = self._anchor_stack.pop()
            label = "".join(self.parts[start:]).strip()
            if href and label and urlparse(href).scheme in ("http", "https"):
                self.links.append(LinkRecord(label[:300], href))
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._skip_depth:
            return
        if self._in_title:
            self.title_parts.append(data)
        if data.strip():
            self.parts.append(data)


def _clean_spaces(text: str) -> str:
    text = _html.unescape(text).replace("\xa0", " ").replace("\u200b", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _normalise_date(value: str) -> str:
    """Return ISO timestamp/date when parseable; otherwise preserve raw value."""
    value = (value or "").strip()
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo:
            return dt.isoformat()
        return dt.isoformat()
    except Exception:
        pass
    try:
        dt = parsedate_to_datetime(value)
        return dt.isoformat()
    except Exception:
        pass
    m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", value)
    return m.group(1) if m else value


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


BOILERPLATE_TERMS = [
    "advertisement", "ad", "sponsored", "subscribe", "newsletter",
    "cookie", "privacy policy", "terms of service", "copyright",
    "all rights reserved", "print", "email", "share", "follow us",
    "sign in", "sign up", "menu", "search", "home", "contact us"
]


def _is_noise_paragraph(text: str) -> bool:
    s = re.sub(r"\s+", " ", text).strip().lower()
    if not s:
        return True
    if len(s) < 100 and any(term in s for term in BOILERPLATE_TERMS):
        return True
    if re.fullmatch(r"(?:share|print|email|listen|subscribe|sign in|sign up|menu|search|home)\s*", s):
        return True
    return False


def clean_plain_text(text: str) -> tuple[str, list[str]]:
    """Remove obvious standalone UI noise; preserve article-like paragraphs."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", text)
    kept, removed = [], []
    for block in blocks:
        cleaned = _clean_spaces(block)
        if not cleaned:
            continue
        if _is_noise_paragraph(cleaned):
            removed.append(cleaned[:180])
            continue
        kept.append(cleaned)
    return "\n\n".join(kept), removed


def _element_to_markdown(element, base_url: str, links: list[LinkRecord]) -> str:
    """Convert a BeautifulSoup content element into conservative Markdown."""
    name = getattr(element, "name", "")
    if not name:
        return str(element).strip()
    if name in ("script", "style", "noscript", "svg", "iframe", "button"):
        return ""
    if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
        level = int(name[1])
        text = element.get_text(" ", strip=True)
        return ("#" * level) + " " + text if text else ""
    if name == "a":
        label = element.get_text(" ", strip=True)
        href = urljoin(base_url, element.get("href", ""))
        if href and label and urlparse(href).scheme in ("http", "https"):
            links.append(LinkRecord(label[:300], href))
            return f"[{label}]({href})"
        return label
    if name in ("ul", "ol"):
        out = []
        ordered = name == "ol"
        for i, li in enumerate(element.find_all("li", recursive=False), start=1):
            item = li.get_text(" ", strip=True)
            if item:
                out.append(f"{i}. {item}" if ordered else f"- {item}")
        return "\n".join(out)
    if name == "blockquote":
        val = _clean_spaces(element.get_text(" ", strip=True))
        return "\n".join("> " + line for line in val.splitlines()) if val else ""
    if name == "table":
        rows = []
        for tr in element.find_all("tr"):
            cells = tr.find_all(["th", "td"], recursive=False)
            values = [re.sub(r"\s+", " ", c.get_text(" ", strip=True)).replace("|", "\\|") for c in cells]
            if values:
                rows.append(values)
        if not rows:
            return ""
        width = max(map(len, rows))
        rows = [r + [""] * (width - len(r)) for r in rows]
        header = rows[0]
        sep = ["---"] * width
        return "\n".join([
            "| " + " | ".join(header) + " |",
            "| " + " | ".join(sep) + " |",
            *["| " + " | ".join(r) + " |" for r in rows[1:]],
        ])
    if name in ("p", "figcaption", "caption"):
        # Retain inline links inside paragraphs.
        chunks = []
        for child in element.children:
            child_name = getattr(child, "name", None)
            if child_name == "a":
                chunks.append(_element_to_markdown(child, base_url, links))
            elif child_name in ("sup", "small"):
                # Preserve footnote/citation markers and their href targets.
                nested_links = child.find_all("a") if hasattr(child, "find_all") else []
                if nested_links:
                    chunks.append("".join(_element_to_markdown(a, base_url, links) for a in nested_links))
                else:
                    txt = child.get_text("", strip=True)
                    if txt:
                        chunks.append(txt)
            elif child_name:
                chunks.append(child.get_text(" ", strip=True))
            else:
                # NavigableString whitespace is meaningful around inline links.
                chunks.append(str(child))
        return _clean_spaces("".join(chunks))
    if name in ("figure",):
        cap = element.find("figcaption")
        return f"*{cap.get_text(' ', strip=True)}*" if cap else ""
    # Generic content containers: use text, avoid recursive duplication.
    return _clean_spaces(element.get_text(" ", strip=True))


def extract_html(raw_html: str, base_url: str = "") -> ExtractionResult:
    result = ExtractionResult(method="beautifulsoup" if HAS_BS4 else "stdlib_html_parser")
    if HAS_BS4:
        soup = BeautifulSoup(raw_html, "html.parser")
        # Read structured metadata before removing elements.
        result.title = (soup.find("meta", property="og:title") or {}).get("content", "")
        original_h1 = soup.find("h1")
        h1_title = original_h1.get_text(" ", strip=True) if original_h1 else ""
        if not result.title and soup.title:
            result.title = soup.title.get_text(" ", strip=True)
        result.subtitle = (soup.find("meta", property="og:description") or {}).get("content", "")
        result.publisher = (soup.find("meta", property="og:site_name") or {}).get("content", "")
        result.author = ((soup.find("meta", attrs={"name": re.compile("author", re.I)}) or {}).get("content", ""))
        result.language = (soup.html.get("lang", "") if soup.html else "").split("-")[0]
        canonical = soup.find("link", rel=lambda v: v and "canonical" in v)
        result.canonical_url = urljoin(base_url, canonical.get("href", "")) if canonical else base_url

        for tag in soup.find_all("meta"):
            key = (tag.get("property") or tag.get("name") or tag.get("itemprop") or "").lower()
            val = tag.get("content", "")
            if key in DATE_META_KEYS and val and not result.published_at:
                result.published_at = _normalise_date(val)
            if key in UPDATED_META_KEYS and val and not result.updated_at:
                result.updated_at = _normalise_date(val)

        # JSON-LD commonly carries the most reliable publisher/byline/date fields.
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or script.get_text())
                nodes = data if isinstance(data, list) else [data]
                for node in nodes:
                    if not isinstance(node, dict):
                        continue
                    typ = node.get("@type", [])
                    if isinstance(typ, str):
                        typ = [typ]
                    if not any(t in {"NewsArticle", "Article", "ReportageNewsArticle", "BlogPosting"} for t in typ):
                        continue
                    result.title = result.title or node.get("headline", "")
                    result.subtitle = result.subtitle or node.get("description", "")
                    result.published_at = result.published_at or _normalise_date(node.get("datePublished", ""))
                    result.updated_at = result.updated_at or _normalise_date(node.get("dateModified", ""))
                    author = node.get("author", "")
                    if isinstance(author, dict):
                        author = author.get("name", "")
                    elif isinstance(author, list):
                        author = ", ".join(a.get("name", "") if isinstance(a, dict) else str(a) for a in author)
                    result.author = result.author or str(author)
                    publisher = node.get("publisher", "")
                    if isinstance(publisher, dict):
                        publisher = publisher.get("name", "")
                    result.publisher = result.publisher or str(publisher)
                    break
            except Exception:
                continue

        # Remove obvious site chrome and non-article widgets.
        for comment in soup.find_all(string=lambda t: isinstance(t, Comment)):
            comment.extract()
        for selector in REMOVE_SELECTORS:
            try:
                for node in soup.select(selector):
                    node.decompose()
            except Exception:
                pass

        # Pick the likely article body by semantic selectors, then text density.
        candidates = []
        selectors = [
            "[itemprop='articleBody']", "article", "main", ".article-body",
            ".article__body", ".story-body", ".story-content", ".post-content",
            ".entry-content", "[class*='article-body']", "[class*='story-body']",
            "[class*='content-body']",
        ]
        seen = set()
        for selector in selectors:
            try:
                for node in soup.select(selector):
                    if id(node) not in seen:
                        seen.add(id(node))
                        candidates.append(node)
            except Exception:
                pass
        if candidates:
            body = max(candidates, key=lambda n: len(n.get_text(" ", strip=True)))
        else:
            body = soup.body or soup
            result.warnings.append("No clear article-body selector found; used the page body. Review for residual boilerplate.")

        # Keep image references and captions as a separate manifest. The image
        # bytes are not downloaded and no license is inferred from the page.
        for img in body.find_all("img"):
            src = img.get("src") or img.get("data-src") or img.get("data-original") or ""
            src = urljoin(base_url, src) if src else ""
            alt = (img.get("alt") or "").strip()
            figure = img.find_parent("figure")
            caption_node = figure.find("figcaption") if figure else None
            caption = caption_node.get_text(" ", strip=True) if caption_node else ""
            credit_node = figure.find(class_=re.compile("credit|caption-credit|photo-credit", re.I)) if figure else None
            credit = credit_node.get_text(" ", strip=True) if credit_node else ""
            if src and urlparse(src).scheme in ("http", "https"):
                result.media.append(MediaRecord(src, alt, caption, credit))

        # Prefer meaningful direct blocks; avoid duplicate nested paragraph capture.
        blocks = body.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "blockquote", "table", "figure"], recursive=True)
        out = []
        for node in blocks:
            # Skip blocks nested inside a larger list/table/figure already rendered.
            if node.find_parent(["ul", "ol", "table", "figure"]) and node.name in {"li", "tr", "td", "th", "figcaption"}:
                continue
            value = _element_to_markdown(node, base_url, result.links)
            if value and not _is_noise_paragraph(value):
                out.append(value)
            elif value:
                result.removed_items.append(value[:180])
        result.content = "\n\n".join(out).strip()

        # If semantic blocks were absent, fall back to text paragraphs.
        if not result.content:
            result.content = _clean_spaces(body.get_text("\n", strip=True))

        # Deduplicate links while preserving first occurrence.
        result.links = _dedupe_links(result.links)
        media_seen = set()
        result.media = [m for m in result.media if not (m.url in media_seen or media_seen.add(m.url))]
        if not result.title:
            result.title = h1_title
        # The headline is already represented as the document H1; avoid duplicating it in body.
        if result.title and result.content:
            content_lines = result.content.splitlines()
            while content_lines and not content_lines[0].strip():
                content_lines.pop(0)
            if content_lines and re.match(r"^#\s+", content_lines[0]):
                if content_lines[0].lstrip("# ").strip().casefold() == result.title.strip().casefold():
                    content_lines.pop(0)
                    while content_lines and not content_lines[0].strip():
                        content_lines.pop(0)
                    result.content = "\n".join(content_lines).strip()
        return result

    parser = SimpleHTMLExtractor(base_url)
    try:
        parser.feed(raw_html)
        parser.close()
        meta = parser.meta
        result.title = " ".join(parser.title_parts).strip() or meta.get("og:title", "")
        result.subtitle = meta.get("og:description", "")
        result.publisher = meta.get("og:site_name", "")
        result.author = meta.get("author", "")
        result.canonical_url = urljoin(base_url, meta.get("canonical", base_url))
        for key, value in meta.items():
            if key in DATE_META_KEYS and not result.published_at:
                result.published_at = _normalise_date(value)
            if key in UPDATED_META_KEYS and not result.updated_at:
                result.updated_at = _normalise_date(value)
        text, removed = clean_plain_text("\n".join(parser.parts))
        result.content = text
        result.links = _dedupe_links(parser.links)
        result.removed_items = removed
        result.warnings.append("BeautifulSoup is not installed; used the standard-library HTML fallback. Complex layouts/tables may be less accurate.")
    except Exception as exc:
        result.warnings.append(f"HTML fallback extraction issue: {exc}")
    return result


def _dedupe_links(links: list[LinkRecord]) -> list[LinkRecord]:
    out, seen = [], set()
    for link in links:
        key = (link.url, link.label)
        if key not in seen:
            seen.add(key)
            out.append(link)
    return out


def extract_content(raw: str, base_url: str = "") -> ExtractionResult:
    if re.search(r"<\s*(?:html|body|article|main|div|p|meta|!doctype)\b", raw, re.I):
        return extract_html(raw, base_url)
    cleaned, removed = clean_plain_text(raw)
    return ExtractionResult(content=cleaned, removed_items=removed, method="pasted_plain_text", canonical_url=base_url)



def _yaml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _yaml_scalar(value: Optional[str]) -> str:
    return _yaml_string(value) if value else "null"


def _split_csv(value: str) -> list[str]:
    return [x.strip() for x in value.split(",") if x.strip()]


def build_news_markdown(meta: dict[str, Any], content: str, links: list[LinkRecord], removed: list[str], warnings: list[str], original_text: str, media: Optional[list[MediaRecord]] = None) -> str:
    """Build a compact but expressive RAMA-NEWS record without inventing facts."""
    headline = meta.get("headline", "").strip() or "Untitled News Article"
    record_id = meta.get("id", "").strip() or f"news-{uuid.uuid4().hex[:12]}"
    topics = _split_csv(meta.get("topics", ""))
    tags = _split_csv(meta.get("tags", ""))
    entities = _split_csv(meta.get("entities", ""))
    related_events = _split_csv(meta.get("related_events", ""))
    source_links = _dedupe_links(links)
    media_items = media or []
    meta["media_items"] = media_items

    # Publication-age label is derived only from publication date, never event date.
    recency = "unknown"
    publication_age_days = "null"
    published = meta.get("published_at", "").strip()
    reference_day = date.today()
    try:
        retrieved_raw = meta.get("retrieved_at", "").strip()
        if retrieved_raw:
            reference_day = datetime.fromisoformat(retrieved_raw.replace("Z", "+00:00")).date()
    except Exception:
        pass
    try:
        pub_dt = datetime.fromisoformat(published.replace("Z", "+00:00")).date()
        age = (reference_day - pub_dt).days
        publication_age_days = str(age)
        if age < 0:
            recency = "future_or_invalid_date"
        elif age <= 2:
            recency = "very_recent_0_2_days"
        elif age <= 30:
            recency = "recent_3_30_days"
        else:
            recency = "older_than_30_days"
    except Exception:
        try:
            pub_date = date.fromisoformat(published[:10])
            age = (reference_day - pub_date).days
            publication_age_days = str(age)
            recency = "very_recent_0_2_days" if 0 <= age <= 2 else "recent_3_30_days" if 2 < age <= 30 else "older_than_30_days" if age > 30 else "future_or_invalid_date"
        except Exception:
            pass

    def list_yaml(items: list[str]) -> list[str]:
        if not items:
            return ["  []"]
        return [f"  - {_yaml_string(item)}" for item in items]

    lines = [
        "---",
        'schema: "rama.news.v1"',
        f"id: {_yaml_string(record_id)}",
        'record_type: "news_article"',
        "article:",
        f"  headline: {_yaml_string(headline)}",
        f"  subheadline: {_yaml_scalar(meta.get('subheadline', ''))}",
        f"  publisher: {_yaml_scalar(meta.get('publisher', ''))}",
        f"  author: {_yaml_scalar(meta.get('author', ''))}",
        f"  section: {_yaml_scalar(meta.get('section', ''))}",
        f"  article_genre: {_yaml_string(meta.get('genre', 'unknown') or 'unknown')}",
        "source:",
        f"  url: {_yaml_scalar(meta.get('url', ''))}",
        f"  canonical_url: {_yaml_scalar(meta.get('canonical_url', ''))}",
        f"  source_type: {_yaml_string(meta.get('source_type', 'news_website') or 'news_website')}",
        f"  language: {_yaml_string(meta.get('language', 'en') or 'en')}",
        f"  country_or_region: {_yaml_scalar(meta.get('source_region', ''))}",
        "dates:",
        f"  published_at: {_yaml_scalar(meta.get('published_at', ''))}",
        f"  updated_at: {_yaml_scalar(meta.get('updated_at', ''))}",
        f"  retrieved_at: {_yaml_string(meta.get('retrieved_at', datetime.now(timezone.utc).isoformat(timespec='seconds')))}",
        f"  event_start: {_yaml_scalar(meta.get('event_start', ''))}",
        f"  event_end: {_yaml_scalar(meta.get('event_end', ''))}",
        f"  event_date_precision: {_yaml_string(meta.get('event_date_precision', 'unknown') or 'unknown')}",
        f"  publication_age_days: {publication_age_days}",
        f"  publication_recency: {_yaml_string(recency)}",
        f"  story_time_orientation: {_yaml_string(meta.get('time_orientation', 'unknown') or 'unknown')}",
        f"  event_status: {_yaml_string(meta.get('event_status', 'unknown') or 'unknown')}",
        "classification:",
        f"  primary_topic: {_yaml_scalar(meta.get('primary_topic', ''))}",
        f"  topics: {json.dumps(topics, ensure_ascii=False)}",
        f"  tags: {json.dumps(tags, ensure_ascii=False)}",
        f"  geographic_scope: {_yaml_string(meta.get('geographic_scope', 'unknown') or 'unknown')}",
        f"  dateline: {_yaml_scalar(meta.get('dateline', ''))}",
        "event:",
        f"  event_id: {_yaml_scalar(meta.get('event_id', ''))}",
        f"  event_title: {_yaml_scalar(meta.get('event_title', ''))}",
        f"  event_summary: {_yaml_scalar(meta.get('event_summary', ''))}",
        f"  location: {_yaml_scalar(meta.get('event_location', ''))}",
        f"  related_events: {json.dumps(related_events, ensure_ascii=False)}",
        "entities:",
        f"  mentioned_entities: {json.dumps(entities, ensure_ascii=False)}",
        f"  people: {json.dumps(_split_csv(meta.get('people', '')), ensure_ascii=False)}",
        f"  organizations: {json.dumps(_split_csv(meta.get('organizations', '')), ensure_ascii=False)}",
        f"  places: {json.dumps(_split_csv(meta.get('places', '')), ensure_ascii=False)}",
        "provenance:",
        f"  extraction_method: {_yaml_string(meta.get('extraction_method', 'manual_or_url_import'))}",
        f"  original_format: {_yaml_string(meta.get('original_format', 'html_or_plain_text'))}",
        f"  original_content_sha256: {_yaml_string(_sha256(original_text))}",
        f"  cleaned_content_sha256: {_yaml_string(_sha256(content))}",
        f"  noise_removed_count: {len(removed)}",
        f"  media_items_count: {len(meta.get('media_items', [])) if isinstance(meta.get('media_items'), list) else 0}",
        f"  extraction_warnings_count: {len(warnings)}",
        "---",
        "",
        f"# {headline}",
        "",
        f"> **Publisher:** {meta.get('publisher') or 'Unknown'}  ",
        f"> **Author:** {meta.get('author') or 'Unknown'}  ",
        f"> **Published:** {meta.get('published_at') or 'Unknown'}  ",
        f"> **Updated:** {meta.get('updated_at') or 'Not supplied'}  ",
        f"> **Original article:** {meta.get('canonical_url') or meta.get('url') or 'Not supplied'}",
        "",
        "## Article summary",
        "",
        meta.get("summary", "").strip() or "Not supplied. No summary has been generated by the formatter.",
        "",
        "## Article content",
        "",
        content.strip() or "[No article body was extracted. Review the source page or paste the article text.]",
        "",
        "## Event and temporal context",
        "",
        f"- **What happened:** {meta.get('event_summary') or 'Not specified; do not infer from publication date.'}",
        f"- **When it happened:** {meta.get('event_start') or 'Unknown / not specified'}",
        f"- **Event end:** {meta.get('event_end') or 'Unknown / not specified'}",
        f"- **Event status:** {meta.get('event_status') or 'Unknown'}",
        f"- **Story orientation:** {meta.get('time_orientation') or 'Unknown'}",
        f"- **Location:** {meta.get('event_location') or 'Not specified'}",
        f"- **Why it matters:** {meta.get('significance') or 'Not supplied.'}",
        "",
        "## People, organizations and places",
        "",
        f"- **People:** {meta.get('people') or 'Not separately indexed.'}",
        f"- **Organizations:** {meta.get('organizations') or 'Not separately indexed.'}",
        f"- **Places:** {meta.get('places') or meta.get('event_location') or 'Not separately indexed.'}",
        f"- **Other entities:** {meta.get('entities') or 'Not separately indexed.'}",
        "",
        "## Source links and evidence",
        "",
    ]
    if source_links:
        for i, link in enumerate(source_links, start=1):
            lines.append(f"{i}. [{link.label}]({link.url})")
    else:
        lines.append("No article-body links were extracted or supplied.")
    lines.extend([
        "",
        "## Images and captions",
        "",
    ])
    if media_items:
        for i, item in enumerate(media_items, start=1):
            label = item.caption or item.alt or f"Image {i}"
            lines.append(f"{i}. [{label}]({item.url})")
            if item.credit:
                lines.append(f"   - Credit: {item.credit}")
            if item.alt and item.alt != label:
                lines.append(f"   - Alt text: {item.alt}")
    else:
        lines.append("No article images were extracted.")
    lines.extend([
        "",
        "## Related coverage and context",
        "",
        meta.get("context_notes", "Not supplied. Add background, earlier developments, follow-up reporting or related article IDs here."),
        "",
        "## Corrections, caveats and editorial notes",
        "",
        meta.get("corrections", "No correction information supplied."),
        "",
        meta.get("caveats", "No additional caveats supplied."),
        "",
        "## Ingestion notes",
        "",
        f"- Extraction method: {meta.get('extraction_method', 'manual_or_url_import')}",
        f"- Original format: {meta.get('original_format', 'html_or_plain_text')}",
        f"- Noise items removed: {len(removed)} (see removal log if retained by the application).",
        f"- Extraction warnings: {len(warnings)}.",
        "- Content handling: formatting and boilerplate cleanup only; no independent fact-checking performed.",
        "- Publication date and event date are stored separately; publication recency does not establish when the event occurred.",
        "- Publication recency bands: 0–2 days = very recent; 3–30 days = recent; over 30 days = older. These bands describe the article's age at retrieval, not the event's age.",
        "",
        "## Attribution and reuse",
        "",
        f"- Publisher / rights holder: {meta.get('publisher') or 'Unknown'}",
        f"- License: {meta.get('license') or 'Not stated / not checked'}",
        "- Reuse note: Website access does not automatically grant permission to republish the article. Check the publisher's terms and applicable copyright rules before redistribution.",
        "",
    ])
    return "\n".join(lines).rstrip() + "\n"


# ------------------------------ Notes / Help ------------------------------

HELP_HTML = r"""
<h2>Rama News Formatter — RAMA-NEWS v1</h2>
<p>Turn a news article page or pasted article text into a clean, structured Markdown record designed for search, retrieval and language-model context.</p>
<h3>What the formatter preserves</h3>
<ul>
<li>Headline, subheadline, publisher, author, section and source URL.</li>
<li>Publication date and last-updated date from page metadata when available.</li>
<li>Article headings, paragraphs, lists, quotations, tables and inline links where extraction supports them.</li>
<li>Related dates, event location, people, organizations, topics and event metadata entered by the user.</li>
<li>Image URLs, alt text, captions and photo credits when available in the article HTML.</li>
<li>Source-link inventory, retrieval timestamp and SHA-256 content fingerprints.</li>
</ul>
<h3>The essential time distinction</h3>
<p><b>published_at</b> is when the publisher released the article. <b>updated_at</b> is when the publisher revised it. <b>event_start</b> and <b>event_end</b> describe when the reported event happened. These are not interchangeable. The calculated <b>publication_age_days</b> and <b>publication_recency</b> labels compare the publication date to retrieval date only; they do not say whether the underlying event is recent or historical. The age bands are 0–2 days, 3–30 days and over 30 days.</p>
<h3>How to use</h3>
<ol>
<li>Install: <code>pip install PySide6</code>. For better HTML extraction also install <code>pip install beautifulsoup4</code>.</li>
<li>Run: <code>python rama_news_formatter.py</code>.</li>
<li>Paste a news URL and choose <b>Fetch Article</b>, or paste page HTML / article text in the input pane.</li>
<li>Review the extracted metadata and enter known event dates, entities, topics and context. Leave unknown facts blank.</li>
<li>Choose <b>Format Markdown</b>, review the result, then save the <code>.md</code> file.</li>
</ol>
<h3>RAG design</h3>
<p>One article is one parent document. A downstream RAG pipeline should chunk the article body by heading and paragraph, retaining the parent record ID, canonical URL, publication date, event dates and section path on every chunk. Do not embed the entire article as one vector if it is large. Do not detach a chunk from its publisher and time metadata.</p>
<h3>What it does not do</h3>
<ul>
<li>It does not independently verify whether the article's claims are true.</li>
<li>It does not infer missing event dates, causes, motives, consequences or summaries.</li>
<li>It does not guarantee extraction from paywalled, JavaScript-rendered, anti-bot-protected or unusual websites.</li>
<li>It does not grant permission to republish copyrighted news content. Check publisher terms before redistribution.</li>
<li>It does not automatically decide whether an article is breaking news, analysis or opinion unless you select the genre.</li>
</ul>
<h3>Reusable schema fields</h3>
<p><code>article</code> = article identity and byline; <code>source</code> = publisher and canonical URL; <code>dates</code> = article and event chronology; <code>classification</code> = topic, genre, geography and time orientation; <code>event</code> = reported event identity and context; <code>entities</code> = people, organizations and places; <code>provenance</code> = extraction method and content hashes.</p>
<h3>Install and embed</h3>
<pre>pip install PySide6 beautifulsoup4

python rama_news_formatter.py</pre>
<pre>from rama_news_formatter import RamaNewsFormatter

self.news_formatter = RamaNewsFormatter()
your_layout.addWidget(self.news_formatter)</pre>
"""


