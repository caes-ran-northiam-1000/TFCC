from __future__ import annotations
"""Rama Universal Procedure Formatter engine — extracted core.

Stdlib-only: page fetch, HTML→Markdown extraction, section
normalization, and the rama.procedure.v1 Markdown builder.
"""
"""RAMA UNIVERSAL PROCEDURE & MANUAL FORMATTER — PySide6 monolith
==================================================================

PURPOSE
-------
Create a single, consistent, source-traceable Markdown record for almost any
kind of practical or procedural knowledge: how-to guides, user manuals, routine
activities, government services, administrative processes, legal procedures,
work instructions, repairs, maintenance, troubleshooting, installations,
crafts, workplace tasks, education, travel processes and everyday activities.

The formatter is intentionally source-preserving. It cleans webpage clutter,
normalizes document structure and adds a universal metadata schema, but it does
not silently rewrite source instructions, invent missing steps, infer legal
requirements, supply missing deadlines, or claim that a task is safe or lawful.

INSTALLATION
------------
Required:
    pip install PySide6 beautifulsoup4

Run:
    python rama_universal_procedure_formatter.py

Optional executable packaging:
    pip install pyinstaller
    pyinstaller --onefile --windowed rama_universal_procedure_formatter.py

USER GUIDE
----------
1. Launch the application.
2. To ingest a webpage, paste its URL into the URL field and click "Fetch URL".
   To process copied material instead, paste plain text, HTML or existing
   Markdown into the left source pane.
3. Fill in or correct the metadata fields. Particularly important fields are:
   - Task domain / type: e.g. government service, legal procedure, repair,
     software manual, household task, workplace process, healthcare admin.
   - Jurisdiction / region: country, state, province, city or authority area.
   - Responsible authority / provider: e.g. ministry, agency, court, utility,
     manufacturer, employer, school or service provider.
   - Effective date / last verified: especially important for laws, fees,
     application procedures, forms and government services.
   - Audience: who the instructions apply to and who is eligible to perform them.
4. Click "Format Procedure". Webpage extraction removes common non-content
   elements such as navigation, scripts, cookie banners, advertisements and
   footers. It attempts to retain article headings, text, lists, tables, links,
   images/captions and source metadata.
5. Review the Markdown output. The formatter keeps original sections where
   possible and maps recognizable headings into a universal procedural layout.
   Unrecognized sections are retained under "Additional Source Sections".
6. Correct any extraction issues, identify missing or ambiguous steps, and
   verify jurisdiction, forms, costs, deadlines, hazards and authoritative
   sources before relying on the record.
7. Click "Copy Markdown" or "Save .md" to store the corpus record.

MASTER RECORD DESIGN — rama.procedure.v1
---------------------------------------
Every record separates these essential dimensions:

A. IDENTITY
   Title, record ID, document type, domain, task type and language.

B. SOURCE / AUTHORITY
   Original URL, canonical URL, publisher, author, issuing authority,
   publication date, updated date, source type and attribution.

C. APPLICABILITY
   Jurisdiction, region, audience, eligibility, scope, prerequisites and
   exclusions. A legal/government procedure without jurisdiction is incomplete.

D. TEMPORAL VALIDITY
   Published date, effective date, last-updated date, last-verified date,
   retrieval timestamp, known expiry/review date and date-sensitive warnings.
   Retrieval date is not the same as last-verified date.

E. EXECUTION REQUIREMENTS
   Tools, equipment, materials, documents, forms, accounts, permissions,
   skills, environment, costs, fees, payment methods, time estimates and
   deadlines, but only when stated by the source or entered by the user.

F. SAFETY / LEGAL / COMPLIANCE
   Hazards, warnings, protective equipment, legal constraints, permits,
   professional qualifications, privacy considerations, exceptions and
   escalation paths. Do not treat an absent warning as proof of safety.

G. PROCEDURE
   Ordered steps, decision points, branches, conditions, expected results,
   checkpoints, completion criteria and post-task actions.

H. SUPPORT
   Troubleshooting, common errors, remedies, maintenance, follow-up, contacts,
   forms, official resources, citations and related procedures.

I. PROVENANCE / INTEGRITY
   Retrieval timestamp, extraction method, original URL, source links,
   content SHA-256, processing notes, completeness flags and limitations.

USER GUIDE FOR IMPORTANT RECORD TYPES
------------------------------------
Government / administrative procedures:
- Always record the exact jurisdiction and responsible authority.
- Preserve eligibility, required documents, application channels, fees, forms,
  processing times, deadlines, renewal periods, appeal routes and official links.
- Separate a statutory deadline from an estimated processing time.
- Distinguish "effective date", "application date" and "last verified".
- Never infer that a procedure applies to a person merely because the source
  describes a general service. Preserve stated eligibility and exclusions.

Legal procedures / rules:
- Record jurisdiction, court / agency / tribunal, governing instrument and
  effective date when available.
- Preserve section numbers, rule numbers, prescribed forms, time limits,
  exceptions, filing method and official citations.
- Mark missing jurisdiction or unverified currency clearly.
- The formatter is not legal advice and does not determine legal rights,
  obligations, deadlines or outcomes. Users must verify the current authoritative
  law/rules and seek qualified advice where appropriate.

Repairs / installations / physical work:
- Preserve exact sequence, tools, parts, measurements, torque values, warnings,
  isolation steps, compatibility conditions and test procedure.
- Keep hazard notes next to the relevant step where possible.
- Do not assume electrical, gas, structural, automotive, chemical or other
  hazardous work is suitable for an unqualified person.
- If the source omits safety-critical details, mark them as missing and stop
  short of inventing them.

Software / device / product manuals:
- Preserve product name, model, version, operating system, prerequisites,
  commands, configuration values, warnings, screenshots/links and expected
  outputs. Version-specific instructions should not be treated as universal.

Everyday activities / casual how-to tasks:
- Preserve materials, sequence, optional steps, time estimates, alternatives,
  cleanup, storage and expected result when provided.
- Do not force unnecessary legal or safety sections into the source narrative;
  the universal schema can record "not stated" where relevant.

IMPORTANT LIMITATIONS
---------------------
- HTML extraction is best-effort; some websites use JavaScript rendering,
  paywalls, bot protection, unusual layouts or content loaded after page load.
- URL fetching uses Python urllib and a modest page-size limit. It does not run
  webpage scripts, authenticate, bypass paywalls or defeat access controls.
- Pasted text is preserved and lightly normalized; it is not fact-checked.
- Tables, images, nested lists and complex page layouts may need manual review.
- Extracted hyperlinks are not proof that a linked source supports a statement.
- The formatter does not check whether a law, policy, fee, deadline, form,
  manual version or product instruction is still current.
- It does not provide legal, medical, financial, engineering or safety advice.
- It does not independently certify a procedure as correct, lawful or safe.
- Never remove or weaken a source warning during cleanup.
- Do not redistribute copyrighted material without permission or a valid reuse
  basis. Preserve source attribution and applicable license information.

RAG / CORPUS RECOMMENDATIONS
---------------------------
- Treat one manual / procedure / guide as one parent document.
- Chunk by meaningful section and step group, not arbitrary character count.
- Keep preconditions, warnings and the step they govern in the same chunk.
- Every chunk should inherit document_id, title, source_url, jurisdiction,
  authority, language, effective_date, last_verified and retrieval timestamp.
- For numbered procedures, preserve step numbers and their original order.
- Preserve decision branches (IF / THEN / ELSE) together; do not flatten them.
- Keep forms, tables, legal citations and referenced links connected to the
  procedure that uses them.
- Use separate records for materially different jurisdictions, product models,
  versions or effective periods. Do not merge conflicting variants.
- A newer publication does not automatically supersede an older rule unless
  the source establishes that relationship.
- For retrieval, expose date-sensitive and jurisdiction-sensitive metadata to
  the reranker so Rama can avoid applying stale or geographically irrelevant
  instructions.

INTEGRATION
-----------
Reusable widget:
    from rama_universal_procedure_formatter import RamaUniversalProcedureFormatter
    self.procedure_formatter = RamaUniversalProcedureFormatter()
    your_layout.addWidget(self.procedure_formatter)

Standalone window:
    from rama_universal_procedure_formatter import RamaUniversalProcedureWindow
    window = RamaUniversalProcedureWindow()
    window.show()

DEPENDENCIES / NETWORK
---------------------
- PySide6: desktop GUI.
- BeautifulSoup4: HTML parsing and cleanup.
- Python urllib: URL retrieval; internet is required for URL ingestion.
- No browser automation, external AI API or cloud service is used.
"""


import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from bs4 import BeautifulSoup, NavigableString, Tag
except ImportError:
    BeautifulSoup = None  # type: ignore[assignment]
    NavigableString = None  # type: ignore[assignment]
    Tag = None  # type: ignore[assignment]



APP_NAME = "Rama Universal Procedure Formatter"
MAX_DOWNLOAD_BYTES = 10 * 1024 * 1024
USER_AGENT = "RamaProcedureCorpusFormatter/1.0 (content extraction; configure contact)"


def yaml_scalar(value: Any) -> str:
    if value is None or value == "":
        return "null"
    return json.dumps(str(value), ensure_ascii=False)


def fetch_page(url: str) -> tuple[str, str, dict[str, str]]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Enter a complete http:// or https:// URL.")
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        final_url = response.geturl()
        headers = {k.lower(): v for k, v in response.headers.items()}
        data = response.read(MAX_DOWNLOAD_BYTES + 1)
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError("The page exceeds the 10 MiB safety limit.")
    charset = re.search(r"charset=([\w.-]+)", headers.get("content-type", ""), re.I)
    encoding = charset.group(1) if charset else "utf-8"
    try:
        html = data.decode(encoding, errors="replace")
    except LookupError:
        html = data.decode("utf-8", errors="replace")
    return html, final_url, headers


def inline_html(node, base_url: str) -> str:
    """Render inline HTML while retaining meaningful hyperlinks and emphasis."""
    if BeautifulSoup is None:
        return ""
    if isinstance(node, NavigableString):
        return str(node).replace("\xa0", " ")
    if not isinstance(node, Tag):
        return ""
    name = (node.name or "").lower()
    if name in {"script", "style", "noscript", "svg", "button", "input", "select", "textarea"}:
        return ""
    if name == "br":
        return "\n"
    inner = "".join(inline_html(child, base_url) for child in node.children)
    inner = re.sub(r"[ \t\r\f\v]+", " ", inner)
    if name == "a":
        href = node.get("href")
        if href:
            absolute = urllib.parse.urljoin(base_url, str(href))
            label = inner.strip() or absolute
            return f"[{label}]({absolute})"
    if name in {"strong", "b"} and inner.strip():
        return f"**{inner.strip()}**"
    if name in {"em", "i"} and inner.strip():
        return f"*{inner.strip()}*"
    if name == "code" and inner.strip():
        return f"`{inner.strip()}`"
    if name == "sup" and inner.strip():
        return f"^{inner.strip()}^"
    return inner


def html_to_markdown(root, base_url: str) -> tuple[str, list[dict[str, str]], list[str]]:
    """Convert main article body into Markdown; return content, media, links."""
    media: list[dict[str, str]] = []
    # Precollect every article link, including anchors nested inside paragraphs.
    links: list[str] = []
    for anchor in root.find_all("a", href=True):
        absolute = urllib.parse.urljoin(base_url, str(anchor.get("href")))
        if absolute.startswith(("http://", "https://")):
            links.append(absolute)

    def render(node, depth=0) -> str:
        if isinstance(node, NavigableString):
            return str(node).replace("\xa0", " ").strip()
        if not isinstance(node, Tag):
            return ""
        tag = (node.name or "").lower()
        if tag in {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "button", "iframe", "canvas", "head", "title", "meta", "link"}:
            return ""
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            level = int(tag[1])
            text = inline_html(node, base_url).strip()
            return f"\n\n{'#' * level} {text}\n\n" if text else ""
        if tag == "p":
            text = inline_html(node, base_url).strip()
            return f"\n\n{text}\n\n" if text else ""
        if tag == "br":
            return "\n"
        if tag == "blockquote":
            text = " ".join(inline_html(node, base_url).split()).strip()
            return "\n\n" + "\n".join("> " + line for line in text.splitlines()) + "\n\n" if text else ""
        if tag == "pre":
            code_node = node.find("code")
            text = (code_node or node).get_text("\n", strip=False).strip("\n")
            cls = " ".join((code_node or node).get("class", [])) if (code_node or node) else ""
            match = re.search(r"language-([\w+-]+)", cls)
            language = match.group(1) if match else ""
            fence = "`" * max(3, max((len(m.group(0)) for m in re.finditer(r"`+", text)), default=0) + 1)
            return f"\n\n{fence}{language}\n{text}\n{fence}\n\n"
        if tag in {"ul", "ol"}:
            out = []
            ordered = tag == "ol"
            start = int(node.get("start", 1) or 1) if ordered else 0
            for idx, li in enumerate(node.find_all("li", recursive=False), 1):
                # Render only this list item's direct content, preserving nested lists.
                pieces = []
                for child in li.children:
                    if isinstance(child, Tag) and child.name in {"ul", "ol"}:
                        continue
                    pieces.append(inline_html(child, base_url))
                text = " ".join(" ".join(pieces).split()).strip()
                marker = f"{start + idx - 1}. " if ordered else "- "
                if text:
                    out.append("  " * depth + marker + text)
                for nested in li.find_all(["ul", "ol"], recursive=False):
                    nested_text = render(nested, depth + 1).strip("\n")
                    if nested_text:
                        out.append(nested_text)
            return "\n" + "\n".join(out) + "\n\n" if out else ""
        if tag == "table":
            rows = []
            for tr in node.find_all("tr"):
                cells = [re.sub(r"\s+", " ", c.get_text(" ", strip=True)).replace("|", "\\|") for c in tr.find_all(["th", "td"], recursive=False)]
                if cells:
                    rows.append(cells)
            if not rows:
                return ""
            width = max(map(len, rows))
            rows = [row + [""] * (width - len(row)) for row in rows]
            header = rows[0]
            out = ["| " + " | ".join(header) + " |", "| " + " | ".join(["---"] * width) + " |"]
            out.extend("| " + " | ".join(row) + " |" for row in rows[1:])
            return "\n\n" + "\n".join(out) + "\n\n"
        if tag == "img":
            src = node.get("src") or node.get("data-src") or node.get("data-lazy-src")
            if src:
                absolute = urllib.parse.urljoin(base_url, str(src))
                alt = str(node.get("alt", "")).strip()
                caption = ""
                figure = node.find_parent("figure")
                if figure and figure.find("figcaption"):
                    caption = figure.find("figcaption").get_text(" ", strip=True)
                media.append({"url": absolute, "alt": alt, "caption": caption})
                return f"\n\n![{alt or 'Image'}]({absolute})\n\n"
            return ""
        if tag == "a":
            href = node.get("href")
            label = inline_html(node, base_url).strip()
            if href:
                absolute = urllib.parse.urljoin(base_url, str(href))
                links.append(absolute)
                return f"[{label or absolute}]({absolute})"
            return label
        if tag == "figure":
            pieces = []
            for child in node.children:
                if isinstance(child, Tag) and child.name == "figcaption":
                    continue
                pieces.append(render(child, depth))
            content = "".join(pieces)
            caption = node.find("figcaption")
            if caption:
                content += f"\n\n*{inline_html(caption, base_url).strip()}*\n"
            return content
        if tag in {"div", "section", "article", "main", "body", "html", "li", "[document]"}:
            return "".join(render(child, depth) for child in node.children)
        if tag in {"hr"}:
            return "\n\n---\n\n"
        return inline_html(node, base_url)

    markdown = render(root)
    markdown = markdown.replace("\r\n", "\n").replace("\r", "\n")
    markdown = re.sub(r"[ \t]+\n", "\n", markdown)
    markdown = re.sub(r"\n{3,}", "\n\n", markdown).strip()
    return markdown, media, list(dict.fromkeys(links))


def extract_page(html: str, url: str) -> dict[str, Any]:
    if BeautifulSoup is None:
        raise RuntimeError("Install BeautifulSoup4: pip install beautifulsoup4")
    soup = BeautifulSoup(html, "html.parser")
    metadata: dict[str, str] = {}

    def meta(*keys: str) -> str:
        for key in keys:
            tag = soup.find("meta", attrs={"property": key}) or soup.find("meta", attrs={"name": key})
            if tag and tag.get("content"):
                return str(tag.get("content")).strip()
        return ""

    title_tag = soup.find("h1") or soup.title
    metadata["title"] = title_tag.get_text(" ", strip=True) if title_tag else ""
    metadata["author"] = meta("author", "article:author", "parsely-author")
    metadata["publisher"] = meta("og:site_name", "publisher", "application-name")
    metadata["published"] = meta("article:published_time", "datePublished", "pubdate")
    metadata["updated"] = meta("article:modified_time", "dateModified", "last-modified")
    metadata["description"] = meta("og:description", "description")
    metadata["canonical_url"] = ""
    canonical = soup.find("link", rel=lambda x: x and "canonical" in x)
    if canonical and canonical.get("href"):
        metadata["canonical_url"] = urllib.parse.urljoin(url, str(canonical["href"]))

    # Remove interface chrome and known page-noise blocks. Keep article content.
    for element in soup.find_all(["script", "style", "noscript", "svg", "nav", "footer", "header", "form", "button", "iframe"]):
        element.decompose()
    for element in soup.select(
        '[role="navigation"], [role="complementary"], .advert, .ads, .advertisement, '
        '.cookie, .cookie-banner, .newsletter, .social-share, .share-buttons, '
        '.related-posts, .recommendations, .comments, .comment-section, .paywall-modal'
    ):
        element.decompose()

    candidates = [soup.find("article"), soup.find("main"), soup.find(attrs={"role": "main"}), soup.body, soup]
    root = next((node for node in candidates if node and node.name in {"article", "main"} and len(node.get_text(" ", strip=True)) > 50), None)
    if root is None:
        root = next((node for node in candidates if node and len(node.get_text(" ", strip=True)) > 40), None) or soup
    markdown, images, links = html_to_markdown(root, url)
    return {"metadata": metadata, "markdown": markdown, "images": images, "links": links}


def split_markdown_sections(text: str) -> list[tuple[str, str]]:
    """Split source Markdown by headings while preserving section bodies."""
    sections: list[tuple[str, str]] = []
    current_title = ""
    current_lines: list[str] = []
    found_heading = False
    for line in text.splitlines():
        match = re.match(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", line)
        if match:
            found_heading = True
            if current_title or any(x.strip() for x in current_lines):
                sections.append((current_title, "\n".join(current_lines).strip()))
            current_title = match.group(2).strip()
            current_lines = []
        else:
            current_lines.append(line)
    if current_title or any(x.strip() for x in current_lines):
        sections.append((current_title, "\n".join(current_lines).strip()))
    if not found_heading:
        return [("", text.strip())] if text.strip() else []
    return [(h, b) for h, b in sections if h or b]


SECTION_MAP = {
    "purpose": ["purpose", "overview", "introduction", "about", "what this guide covers", "summary"],
    "scope": ["scope", "applicability", "who this applies to", "who can apply", "eligibility"],
    "prerequisites": ["prerequisites", "before you begin", "before starting", "requirements", "what you need", "required documents", "documents required"],
    "tools": ["tools", "materials", "equipment", "supplies", "forms and documents", "required tools"],
    "safety": ["safety", "warnings", "cautions", "important warnings", "risk", "health and safety", "precautions"],
    "legal": ["legal requirements", "legal considerations", "regulations", "rules", "statutory requirements", "terms and conditions", "compliance"],
    "costs": ["fees", "costs", "charges", "payment", "pricing", "estimated cost"],
    "timing": ["timeframes", "deadlines", "processing time", "how long it takes", "validity", "renewal"],
    "steps": ["procedure", "instructions", "steps", "how to", "method", "process", "application process", "repair procedure", "installation"],
    "outcome": ["expected result", "result", "completion", "after you apply", "what happens next", "confirmation"],
    "troubleshooting": ["troubleshooting", "common problems", "problems", "errors", "faq", "frequently asked questions"],
    "followup": ["maintenance", "aftercare", "follow-up", "next steps", "renewal and maintenance", "care and maintenance"],
    "references": ["references", "sources", "official links", "related resources", "further information", "further reading"],
    "contacts": ["contact", "contacts", "help", "support", "where to apply", "responsible office", "agency details"],
}
CANONICAL_HEADINGS = {
    "purpose": "Purpose and Overview", "scope": "Scope and Applicability",
    "prerequisites": "Prerequisites and Eligibility", "tools": "Required Tools, Materials and Documents",
    "safety": "Safety, Warnings and Risk Controls", "legal": "Legal, Regulatory and Compliance Context",
    "costs": "Fees, Costs and Payment", "timing": "Timeframes, Deadlines and Validity",
    "steps": "Procedure and Step-by-Step Instructions", "outcome": "Expected Outcome and Completion",
    "troubleshooting": "Troubleshooting and Exceptions", "followup": "Follow-up, Maintenance and Aftercare",
    "references": "References and Official Resources", "contacts": "Contacts and Responsible Offices",
}


def classify_heading(heading: str) -> str | None:
    normalized = re.sub(r"[^a-z0-9 ]", "", heading.lower()).strip()
    for group, aliases in SECTION_MAP.items():
        if normalized in aliases:
            return group
    return None


def normalize_source_sections(source: str) -> tuple[list[tuple[str, str]], bool]:
    sections = split_markdown_sections(source)
    has_headings = any(h for h, _ in sections)
    mapped: list[tuple[str, str]] = []
    extra: list[tuple[str, str]] = []
    preamble: list[str] = []

    for heading, body in sections:
        if not heading:
            if body:
                preamble.append(body)
            continue
        group = classify_heading(heading)
        if group:
            mapped.append((CANONICAL_HEADINGS[group], body))
        else:
            extra.append((heading, body))

    if preamble:
        mapped.insert(0, ("Source Introduction", "\n\n".join(preamble)))
    if not has_headings:
        mapped = [("Procedure and Source Instructions", source.strip())] if source.strip() else []
    return mapped + [("Additional Source Sections", "\n\n".join(f"### {h}\n\n{b}" for h, b in extra))] if extra else mapped, has_headings




# ---------------------------------------------------------------------------
# Standalone document builder (was the widget's build_markdown)
# ---------------------------------------------------------------------------
def build_procedure_markdown(source_text: str, *, page: Optional[dict] = None,
                             title: str = "", url: str = "", source: str = "",
                             author: str = "", published: str = "",
                             updated: str = "", domain: str = "",
                             task_type: str = "", jurisdiction: str = "",
                             authority: str = "", audience: str = "",
                             effective_date: str = "", last_verified: str = "",
                             safety_level: str = "", topics=None,
                             language: str = "en") -> str:
    import hashlib
    from datetime import datetime, timezone
    page = page or {}
    title = title or "Untitled Procedure or Manual"
    retrieved = datetime.now(timezone.utc).isoformat(timespec="seconds")
    document_id = "procedure-" + hashlib.sha256((url or title).encode("utf-8")).hexdigest()[:16]
    digest = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
    topics = topics or []
    source_type = "webpage" if page else "pasted_source"
    lines = [
        "---", 'schema: "rama.procedure.v1"', f"id: {yaml_scalar(document_id)}",
        f"title: {yaml_scalar(title)}", 'type: "procedure_manual"',
        f"source: {yaml_scalar(source or None)}", f"source_url: {yaml_scalar(url or None)}",
        f"canonical_url: {yaml_scalar((page.get('metadata', {}).get('canonical_url') if page else '') or None)}",
        f"author: {yaml_scalar(author or None)}", f"published_at: {yaml_scalar(published or None)}",
        f"updated_at: {yaml_scalar(updated or None)}", f"retrieved_at: {yaml_scalar(retrieved)}",
        f"language: {yaml_scalar(language or 'en')}", f"task_domain: {yaml_scalar(domain or None)}",
        f"task_type: {yaml_scalar(task_type or None)}", f"jurisdiction: {yaml_scalar(jurisdiction or None)}",
        f"responsible_authority_or_provider: {yaml_scalar(authority or None)}",
        f"audience_and_eligibility: {yaml_scalar(audience or None)}",
        f"effective_date: {yaml_scalar(effective_date or None)}",
        f"last_verified: {yaml_scalar(last_verified or None)}",
        f"safety_or_risk_level: {yaml_scalar(safety_level or None)}",
        "topics:",
    ]
    lines.extend([f"  - {yaml_scalar(t)}" for t in topics] or ["  []"])
    lines.extend([
        f"extraction_method: {yaml_scalar('HTML main-content extraction' if page else 'pasted text / Markdown')}",
        f"source_content_sha256: {yaml_scalar(digest)}", 'content_status: "needs_human_review"',
        'legal_or_safety_verification: "not_performed"', "---", "", f"# {title}", "",
    ])
    metadata = page.get("metadata", {}) if page else {}
    description = metadata.get("description", "")
    if description:
        lines.extend(["## Source Description", "", description, ""])
    mapped, _ = normalize_source_sections(source_text)
    if not mapped:
        mapped = [("Procedure and Source Instructions", source_text)]
    for heading, body in mapped:
        if not body.strip():
            continue
        if heading == "Additional Source Sections":
            lines.extend(["## Additional Source Sections", "", body, ""])
        else:
            lines.extend([f"## {heading}", "", body.strip(), ""])
    if page.get("images"):
        lines.extend(["## Images and Figures", ""])
        for image in page["images"]:
            caption = image.get("caption") or image.get("alt") or "Image"
            lines.append(f"- [{caption}]({image['url']})")
        lines.append("")
    links = page.get("links", []) if page else []
    if links:
        lines.extend(["## Extracted Source Links", ""])
        for link in links:
            lines.append(f"- <{link}>")
        lines.append("")
    lines.extend([
        "## Applicability and Verification", "",
        f"- **Jurisdiction / region:** {jurisdiction or 'Not specified; determine before applying jurisdiction-specific instructions.'}",
        f"- **Responsible authority / provider:** {authority or 'Not identified in metadata; verify from the original source.'}",
        f"- **Audience / eligibility:** {audience or 'Not specified in metadata.'}",
        f"- **Effective date:** {effective_date or 'Not stated / not independently checked.'}",
        f"- **Last verified:** {last_verified or 'Not independently verified.'}",
        f"- **Retrieved at:** {retrieved}",
        "- **Current validity:** Not checked by this formatter. Verify date-sensitive instructions against the responsible authority or current official manual.",
        "",
        "## Source, Attribution and Processing Notes", "",
        f"- **Original source:** [{source or title}]({url})" if url else f"- **Original source:** {source or 'Not supplied.'}",
        f"- **Author:** {author or 'Not stated.'}",
        f"- **Publication date:** {published or 'Not stated.'}",
        f"- **Updated date:** {updated or 'Not stated.'}",
        f"- **Extraction method:** {source_type}; source text normalized into the Rama universal procedure structure.",
        f"- **Source content SHA-256:** `{digest}`",
        "- **Attribution / license:** Verify the source's reuse and redistribution conditions before republishing.",
        "",
        "## Safety, Legal and Reliability Notice", "",
        "This record is an organized representation of its captured source, not an independent certification. The formatter does not verify law, policy, fees, eligibility, deadlines, technical correctness or safety. For legal, governmental, medical, financial, engineering or hazardous work, verify the current authoritative source and obtain qualified assistance where appropriate. Do not perform a hazardous task from incomplete instructions.",
        "",
        "## RAG Processing Notes", "",
        "- Parent document ID: `" + document_id + "`",
        "- Recommended chunking: by meaningful section and coherent step group.",
        "- Keep prerequisites, cautions, conditions and warnings with the steps they govern.",
        "- Preserve step order, decision branches, legal citations, form names, measurements and deadlines.",
        "- Carry jurisdiction, authority, effective date, last-verified date and source URL into each retrieval chunk.",
        "- Separate records when jurisdiction, product model, manual version or effective period differs.",
    ])
    return "\n".join(lines).rstrip() + "\n"
