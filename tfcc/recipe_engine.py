from __future__ import annotations
"""Rama Recipe Formatter engine — extracted core.

Stdlib-only: schema.org Recipe JSON-LD + visible-HTML extraction,
pasted-recipe parsing, and the rama.recipe.v1 Markdown builder.
"""
"""RAMA RECIPE FORMATTER — PySide6 monolith
============================================

PURPOSE
-------
Turn recipe webpages, copied recipe pages, and mixed unformatted recipe notes
into clean, structured Markdown suitable for a Rama AI corpus and RAG pipeline.
The formatter prioritizes preserving the recipe as supplied. It does not invent
ingredients, quantities, timings, temperatures, dietary properties, or steps.

INSTALLATION
------------
Required:
    pip install PySide6 beautifulsoup4

Run:
    python rama_recipe_formatter.py

Optional packaging:
    pip install pyinstaller
    pyinstaller --onefile --windowed rama_recipe_formatter.py

USER GUIDE
----------
1. Start the application.
2. Either paste a recipe URL into the URL field and click "Fetch URL", or paste
   copied recipe text / HTML into the left-hand source pane.
3. Enter or correct the title, author, publisher/source, date, cuisine, category,
   language and source URL. Leave unknown fields blank; the output marks them as
   unknown rather than guessing.
4. Click "Format Recipe". The formatter prefers Schema.org Recipe JSON-LD when
   it is available on a fetched page. It also extracts visible article text as
   a fallback. For pasted text, it recognizes common labels such as Ingredients,
   Directions, Method, Instructions, Prep Time and Cook Time.
5. Review the Markdown in the right-hand pane. Recipe sites differ, so verify
   ingredient quantities, order, temperatures, servings and instructions.
6. Click "Copy Markdown" or "Save .md". The output is a standalone Markdown
   record with YAML frontmatter, ingredients, ordered instructions, timing,
   yield, equipment, nutrition when supplied, source attribution and notes.

WHAT IT PRESERVES / EXTRACTS
----------------------------
- Recipe name, description, author, publisher, source URL and publication date.
- Ingredients as written, including quantities and ingredient order.
- Ordered instructions, step text and instruction section headings where given.
- Preparation, cooking and total times; yield / servings; cuisine and category.
- Equipment, recipe notes, nutrition, images and image captions when available.
- Source provenance, retrieval date, extraction method and content fingerprint.

IMPORTANT LIMITATIONS
---------------------
- JSON-LD / Schema.org Recipe data is preferred, but not every site publishes it.
- HTML extraction is best-effort. Paywalled pages, JavaScript-only sites, bot
  protection, unusual layouts and anti-scraping controls may prevent extraction.
- Pasted text extraction is heuristic. Always review the final Markdown.
- Nutrition, allergen, food-safety and dietary claims are not independently
  verified. Do not infer allergen safety from an incomplete ingredient list.
- A webpage being accessible does not grant permission to republish its text or
  images. Record and respect the source's copyright and license conditions.
- The formatter does not certify a recipe as safe, tested, authentic or correct.

RAG / CORPUS DESIGN NOTES
------------------------
- One recipe document is the parent record; split retrieval chunks by recipe
  section (overview, ingredients, each method section, storage, nutrition, etc.).
- Every chunk should inherit document_id, source_url, language and provenance.
- Keep ingredient lines and the instruction step that uses them in the same
  retrieval context where practical. Preserve step order.
- Do not silently scale ingredient quantities. A scaled recipe should be a new,
  explicitly derived record with its own provenance and scaling notes.
- Unknown values stay null / "Not stated". Do not hallucinate cooking time,
  oven temperature, servings, allergens or storage life.

DEPENDENCIES / NETWORK
---------------------
- PySide6 provides the desktop interface.
- BeautifulSoup4 parses HTML and JSON-LD. Python's urllib performs URL retrieval.
- URL fetching requires an internet connection and may fail on restricted sites.

INTEGRATION
-----------
This file exposes the reusable widget class:

    from rama_recipe_formatter import RamaRecipeFormatter
    self.recipe_formatter = RamaRecipeFormatter()
    your_layout.addWidget(self.recipe_formatter)

It also exposes the standalone window class:

    from rama_recipe_formatter import RamaRecipeFormatterWindow
    window = RamaRecipeFormatterWindow()
    window.show()

SCHEMA
------
The generated records use `rama.recipe.v1`. The Markdown is intentionally
human-readable, while its YAML frontmatter provides stable corpus metadata.
"""


import hashlib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

try:
    from bs4 import BeautifulSoup
except ImportError:  # URL parsing will show a useful installation message.
    BeautifulSoup = None  # type: ignore[assignment]



APP_NAME = "Rama Recipe Formatter"
MAX_DOWNLOAD_BYTES = 8 * 1024 * 1024
USER_AGENT = "RamaCorpusFormatter/1.0 (recipe research; contact: configure-user-agent)"


def _yaml(value: Any) -> str:
    """Emit a safe YAML scalar using JSON's compatible quoted-string syntax."""
    if value is None or value == "":
        return "null"
    return json.dumps(str(value), ensure_ascii=False)


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        result = []
        for item in value:
            if isinstance(item, dict):
                name = item.get("name") or item.get("text") or item.get("url")
                if name:
                    result.append(str(name))
            elif item is not None:
                result.append(str(item))
        return result
    return [str(value)]


def _plain(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, dict):
        return str(value.get("name") or value.get("text") or value.get("url") or "")
    if isinstance(value, list):
        return "; ".join(x for x in (_plain(v) for v in value) if x)
    return str(value).strip()


def _duration(value: Any) -> str:
    """Keep ISO-8601 duration values exact; add a readable hint when possible."""
    raw = _plain(value)
    if not raw:
        return ""
    match = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", raw)
    if not match:
        return raw
    days, hours, minutes, seconds = match.groups()
    parts = []
    for amount, unit in ((days, "day"), (hours, "hour"), (minutes, "minute"), (seconds, "second")):
        if amount:
            n = int(amount)
            parts.append(f"{n} {unit}{'' if n == 1 else 's'}")
    return f"{raw} ({', '.join(parts)})" if parts else raw


def _walk_jsonld(value: Any):
    if isinstance(value, list):
        for item in value:
            yield from _walk_jsonld(item)
    elif isinstance(value, dict):
        yield value
        if "@graph" in value:
            yield from _walk_jsonld(value["@graph"])
        for key, item in value.items():
            if key != "@graph" and isinstance(item, (dict, list)):
                yield from _walk_jsonld(item)


def _is_recipe_node(node: dict[str, Any]) -> bool:
    types = node.get("@type", [])
    if isinstance(types, str):
        types = [types]
    return any(str(t).lower().split("/")[-1] == "recipe" for t in types)


def _extract_instruction(value: Any) -> list[tuple[str, str]]:
    """Return (section heading, step text) preserving source order."""
    result: list[tuple[str, str]] = []
    if isinstance(value, str):
        text = value.strip()
        if text:
            result.append(("", text))
    elif isinstance(value, list):
        for item in value:
            result.extend(_extract_instruction(item))
    elif isinstance(value, dict):
        typ = value.get("@type", "")
        name = _plain(value.get("name"))
        if str(typ).lower().endswith("howtosection"):
            for child in value.get("itemListElement", []) or []:
                for _, step in _extract_instruction(child):
                    result.append((name, step))
        else:
            text = _plain(value.get("text") or value.get("name"))
            if text:
                result.append(("", text))
    return result


def fetch_html(url: str) -> tuple[str, str]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Enter a complete http:// or https:// URL.")
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    })
    with urllib.request.urlopen(request, timeout=25) as response:
        final_url = response.geturl()
        content_type = response.headers.get("Content-Type", "")
        data = response.read(MAX_DOWNLOAD_BYTES + 1)
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError("The page is larger than the 8 MiB safety limit.")
    charset_match = re.search(r"charset=([\w.-]+)", content_type, re.I)
    encoding = charset_match.group(1) if charset_match else "utf-8"
    try:
        html = data.decode(encoding, errors="replace")
    except LookupError:
        html = data.decode("utf-8", errors="replace")
    return html, final_url


def recipe_from_html(html: str, page_url: str) -> dict[str, Any]:
    if BeautifulSoup is None:
        raise RuntimeError("Install BeautifulSoup4: pip install beautifulsoup4")
    soup = BeautifulSoup(html, "html.parser")
    recipe: dict[str, Any] = {}

    for script in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        raw = script.string or script.get_text("\n", strip=True)
        if not raw:
            continue
        try:
            data = json.loads(raw.strip().replace("\u0000", ""))
        except (json.JSONDecodeError, TypeError):
            continue
        for node in _walk_jsonld(data):
            if _is_recipe_node(node):
                recipe = node
                break
        if recipe:
            break

    # Visible article fallback. Remove high-noise elements, but do not strip
    # meaningful paragraphs, lists, captions, or headings.
    for element in soup.find_all(["script", "style", "noscript", "svg", "nav", "footer", "header", "form"]):
        element.decompose()
    for element in soup.select(".advert, .advertisement, .cookie, .cookie-banner, .newsletter, .social-share, .related-posts"):
        element.decompose()

    root = soup.find("article") or soup.find("main") or soup.body or soup
    visible_text = root.get_text("\n", strip=True)
    title = _plain(recipe.get("name")) or _plain(soup.title.get_text(" ", strip=True) if soup.title else "")
    if title:
        title = re.sub(r"\s*[|–—-]\s*[^|–—-]{1,50}$", "", title).strip()

    # Open Graph / ordinary page metadata supplements JSON-LD too.
    def meta(*names: str) -> str:
        for name in names:
            tag = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
            if tag and tag.get("content"):
                return str(tag["content"]).strip()
        return ""

    if not recipe:
        recipe = {"name": title}
    recipe.setdefault("name", title)
    recipe.setdefault("description", meta("og:description", "description"))
    recipe.setdefault("author", meta("author", "article:author"))
    recipe.setdefault("datePublished", meta("article:published_time", "datePublished"))
    recipe.setdefault("publisher", meta("og:site_name", "publisher", "application-name"))
    if not recipe.get("image") and meta("og:image"):
        recipe["image"] = meta("og:image")

    images = []
    jsonld_images = _as_list(recipe.get("image"))
    for image_url in jsonld_images[:10]:
        absolute = urllib.parse.urljoin(page_url, image_url)
        if absolute.startswith(("http://", "https://")):
            images.append({"url": absolute, "alt": "", "caption": "Recipe image (Schema.org metadata)"})
    for image in root.find_all("img")[:30]:
        src = image.get("src") or image.get("data-src") or image.get("data-lazy-src")
        if not src:
            continue
        image_url = urllib.parse.urljoin(page_url, str(src))
        alt = str(image.get("alt", "")).strip()
        caption = ""
        figure = image.find_parent("figure")
        if figure:
            cap = figure.find("figcaption")
            caption = cap.get_text(" ", strip=True) if cap else ""
        images.append({"url": image_url, "alt": alt, "caption": caption})

    return {
        "data": recipe,
        "visible_text": visible_text,
        "title": title,
        "images": images,
        "final_url": page_url,
    }


def parse_pasted_recipe(text: str) -> dict[str, Any]:
    """Split common recipe labels. Unclassified text is preserved verbatim."""
    labels = {
        "description": "Description", "about": "Description", "overview": "Description",
        "ingredients": "Ingredients", "what you'll need": "Ingredients",
        "instructions": "Instructions", "directions": "Instructions",
        "method": "Instructions", "steps": "Instructions", "preparation": "Instructions",
        "prep time": "Prep Time", "preparation time": "Prep Time",
        "cook time": "Cook Time", "cooking time": "Cook Time",
        "total time": "Total Time", "servings": "Yield", "yield": "Yield",
        "equipment": "Equipment", "tools": "Equipment",
        "notes": "Notes", "tips": "Notes", "storage": "Storage",
        "nutrition": "Nutrition", "substitutions": "Substitutions",
    }
    sections: dict[str, list[str]] = {}
    current = "Description"
    found_label = False
    preamble: list[str] = []

    for line in text.replace("\r\n", "\n").replace("\r", "\n").splitlines():
        stripped = line.strip()
        candidate = re.sub(r"^#{1,6}\s*", "", stripped).rstrip(":").strip().lower()
        if candidate in labels:
            current = labels[candidate]
            sections.setdefault(current, [])
            found_label = True
            continue
        if not found_label and stripped and not re.match(r"^[-*•]\s+", stripped):
            if not preamble and len(stripped) < 140:
                preamble.append(stripped)
        sections.setdefault(current, []).append(line.rstrip())

    clean_sections = {k: "\n".join(v).strip() for k, v in sections.items() if "\n".join(v).strip()}
    title = preamble[0] if preamble else ""
    if not found_label:
        clean_sections = {"Source Content": text.strip()} if text.strip() else {}
    return {"sections": clean_sections, "title": title, "found_labels": found_label}




# ---------------------------------------------------------------------------
# Standalone document builder (was the widget's build_markdown)
# ---------------------------------------------------------------------------
def build_recipe_markdown(r: dict, *, topics=None, language: str = "en",
                          license_: str = "", page_data: Optional[dict] = None) -> str:
    import hashlib
    from datetime import datetime, timezone
    document_id = "recipe-" + hashlib.sha256((r["url"] or r["title"]).encode("utf-8")).hexdigest()[:16]
    retrieved = datetime.now(timezone.utc).isoformat(timespec="seconds")
    topics = topics or []
    digest = hashlib.sha256(r["raw"].encode("utf-8")).hexdigest() if r.get("raw") else ""
    lines = [
        "---", 'schema: "rama.recipe.v1"', f"id: {_yaml(document_id)}",
        f"title: {_yaml(r['title'])}", 'type: "recipe"',
        f"source: {_yaml(r['source'] or None)}", f"source_url: {_yaml(r['url'] or None)}",
        f"author: {_yaml(r['author'] or None)}", f"published_at: {_yaml(r['published'] or None)}",
        f"retrieved_at: {_yaml(retrieved)}", f"language: {_yaml(language or 'en')}",
        f"cuisine: {_yaml(r['cuisine'] or None)}", f"category: {_yaml(r['category'] or None)}",
        f"yield: {_yaml(r['yield'] or None)}", f"prep_time: {_yaml(r['prep_time'] or None)}",
        f"cook_time: {_yaml(r['cook_time'] or None)}", f"total_time: {_yaml(r['total_time'] or None)}",
        "topics:",
    ]
    lines.extend([f"  - {_yaml(t)}" for t in topics] or ["  []"])
    lines.extend([
        f"license_or_rights: {_yaml(license_ or None)}",
        f"extraction_method: {_yaml('schema.org Recipe JSON-LD + visible HTML' if (page_data or {}).get('data') else 'pasted text / HTML')}",
        f"source_content_sha256: {_yaml(digest or None)}", "---", "",
        f"# {r['title']}", "",
    ])
    if r["description"]:
        lines.extend(["## Description", "", r["description"], ""])
    if r["yield"] or r["prep_time"] or r["cook_time"] or r["total_time"]:
        lines.append("## At a Glance"); lines.append("")
        for label, key in (("Yield","yield"),("Prep time","prep_time"),("Cook time","cook_time"),("Total time","total_time")):
            if r[key]: lines.append(f"- **{label}:** {r[key]}")
        lines.append("")
    lines.extend(["## Ingredients", ""])
    if r["ingredients"]:
        lines.extend([f"- {item}" for item in r["ingredients"]])
    elif r["sections"].get("Ingredients"):
        lines.append(r["sections"]["Ingredients"])
    else:
        lines.append("Not provided in the captured source.")
    lines.extend(["", "## Instructions", ""])
    if r["instructions"]:
        previous_section = None; step_no = 0
        for section, step in r["instructions"]:
            if section and section != previous_section:
                lines.extend([f"### {section}", ""]); previous_section = section; step_no = 0
            step_no += 1
            lines.append(f"{step_no}. {step}")
    elif r["sections"].get("Instructions"):
        for i, step in enumerate([x.strip() for x in r["sections"]["Instructions"].splitlines() if x.strip()], 1):
            lines.append(f"{i}. {re.sub(r'^\s*(?:\d+[.)]|[-*•])\s*', '', step)}")
    else:
        lines.append("Not provided in the captured source.")
    lines.append("")
    if r["equipment"]:
        lines.extend(["## Equipment", "", *[f"- {x}" for x in r["equipment"]], ""])
    for heading, key in (("Substitutions","substitutions"),("Storage","storage"),("Recipe Notes","notes")):
        if r[key]:
            lines.extend([f"## {heading}", "", r[key], ""])
    nutrition = r["nutrition"]
    if nutrition:
        lines.extend(["## Nutrition (as supplied by source)", ""])
        if isinstance(nutrition, dict):
            for k, v in nutrition.items():
                if v not in (None, ""):
                    lines.append(f"- **{k}:** {_plain(v)}")
        else:
            lines.append(_plain(nutrition))
        lines.append("")
    if r["images"]:
        lines.extend(["## Source Images", ""])
        for image in r["images"]:
            caption = image.get("caption") or image.get("alt") or "Recipe image"
            lines.append(f"- [{caption}]({image['url']})")
        lines.append("")
    source_content = r["sections"].get("Source Content")
    if source_content and not (r["ingredients"] or r["instructions"]):
        lines.extend(["## Source Content", "", source_content, ""])
    known = {"Description","Ingredients","Instructions","Prep Time","Cook Time","Total Time","Yield","Equipment","Notes","Storage","Substitutions"}
    extras = [(k,v) for k,v in r["sections"].items() if k not in known and v]
    if extras:
        lines.extend(["## Additional Source Information", ""])
        for heading, value in extras:
            lines.extend([f"### {heading}", "", value, ""])
    lines.extend([
        "## Source and Attribution", "",
        f"- Original source: [{r['source'] or r['title']}]({r['url']})" if r["url"] else f"- Original source: {r['source'] or 'Not supplied'}",
        f"- Author: {r['author'] or 'Not stated'}",
        f"- Publication date: {r['published'] or 'Not stated'}",
        f"- Retrieved: {retrieved}",
        "- Recipe text and images may have separate copyright / reuse conditions; verify before redistribution.", "",
        "## RAG and Verification Notes", "",
        "- Ingredient quantities and order should be preserved from the source.",
        "- Instruction order should be preserved; verify all steps against the original.",
        "- Cooking times, temperatures, yield, nutrition and food-safety details are not independently verified.",
        "- Allergen and dietary suitability must not be inferred unless explicitly supported by reliable source information.",
        "- Missing information is marked as not supplied rather than guessed.",
    ])
    return "\n".join(lines).rstrip() + "\n"
