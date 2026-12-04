"""Topic and entity extraction across documents. Standard library only.

Three cheap signals, no model required:
  - capitalised phrases ("Stamford Bridge", "Machine Learning") -> entities
  - hashtags and @mentions                                -> tags/people
  - the document's top key phrases                        -> topics

`index_topics` aggregates per-document topics into a corpus-level map so the
library can answer "which documents mention X" without loading every document.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from .corpus_tools import STOPWORDS
from .model import Document
from .summarize import keyphrases

_CAP_PHRASE = re.compile(
    r"\b([A-Z][\w'’-]*(?:\s+(?:of|the|and|de|van|von|der|di)?\s*[A-Z][\w'’-]*){0,4})\b")
_HASHTAG = re.compile(r"#([\w-]+)")
_MENTION = re.compile(r"@([\w.-]+)")


def extract_entities(text: str, top: int = 15) -> list[dict]:
    """Capitalised multi-word phrases, hashtags and mentions, most frequent first."""
    found: Counter = Counter()
    # Sentence-initial single capitals are usually just sentence starts; require a
    # phrase of 2+ words or an ALL-CAPS/known-cased token to count as an entity.
    for m in _CAP_PHRASE.finditer(text):
        phrase = " ".join(m.group(1).split())
        if len(phrase.split()) < 2 and phrase.lower() in STOPWORDS:
            continue
        found[("entity", phrase)] += 1
    for h in _HASHTAG.finditer(text):
        found[("hashtag", h.group(1).lower())] += 1
    for u in _MENTION.finditer(text):
        found[("mention", u.group(1))] += 1
    out = [{"kind": k, "name": n, "count": c} for (k, n), c in found.most_common(top)]
    return out


def topics_for(doc: Document, top: int = 8) -> list[str]:
    """Short topic labels for a document: its top key phrases."""
    return keyphrases(doc.text, top)


def annotate(doc: Document) -> Document:
    """Store topics and entities on doc.extra. Returns doc."""
    doc.extra["topics"] = topics_for(doc)
    doc.extra["entities"] = extract_entities(doc.text)
    return doc


def index_topics(docs: list[Document]) -> dict[str, list[str]]:
    """topic/term -> [doc_id, ...] for every annotated document."""
    index: dict[str, list[str]] = defaultdict(list)
    for d in docs:
        if "topics" in d.extra:
            terms = list(d.extra.get("topics") or [])
            terms += [e["name"] for e in (d.extra.get("entities") or []) if e.get("kind") == "entity"]
        else:
            terms = topics_for(d) + [e["name"] for e in extract_entities(d.text)]
        for t in set(terms):
            index[t.lower()].append(d.id)
    return {k: sorted(set(v)) for k, v in index.items()}
