"""Corpus tools: statistics, term frequencies, keyword-in-context, and JSONL datasets."""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter

from .model import Document

STOPWORDS = frozenset("""
a about above after again against all am an and any are as at be because been before being
below between both but by can could did do does doing down during each few for from further
had has have having he her here hers herself him himself his how i if in into is it its itself
just me more most my myself no nor not now of off on once only or other our ours out over own
same she should so some such than that the their theirs them themselves then there these they
this those through to too under until up very was we were what when where which while who whom
why will with would you your yours yourself yourselves said says also one like get got going
""".split())
_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?", re.UNICODE)


def tokens(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def corpus_stats(docs: list[Document]) -> dict:
    words = [d.word_count for d in docs]
    all_tokens = [t for d in docs for t in tokens(d.text)]
    types = len(set(all_tokens))
    by_type = Counter(d.source_type for d in docs)
    by_lang = Counter(d.language or "unknown" for d in docs)
    return {
        "documents": len(docs),
        "words": sum(words),
        "median_words": int(statistics.median(words)) if words else 0,
        "unique_words": types,
        "type_token_ratio": round(types / len(all_tokens), 4) if all_tokens else 0.0,
        "by_source_type": dict(by_type),
        "by_language": dict(by_lang),
    }


def term_frequencies(docs: list[Document], top: int = 30, min_len: int = 3) -> list[tuple[str, int]]:
    counts: Counter = Counter()
    for d in docs:
        counts.update(t for t in tokens(d.text) if len(t) >= min_len and t not in STOPWORDS)
    return counts.most_common(top)


def kwic(docs: list[Document], term: str, width: int = 40) -> list[dict]:
    """Keyword in context: each occurrence with `width` characters either side."""
    pattern = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.IGNORECASE)
    rows = []
    for d in docs:
        text = d.text.replace("\n", " ")
        for m in pattern.finditer(text):
            left = text[max(0, m.start() - width):m.start()].lstrip()
            right = text[m.end():m.end() + width].strip()
            rows.append({"id": d.id, "title": d.title, "left": left, "match": m.group(0), "right": right})
    return rows


def to_jsonl(docs: list[Document]) -> str:
    """One JSON object per block, with the document's metadata on every line. Suited to NLP datasets."""
    lines = []
    for d in docs:
        meta = {
            "doc_id": d.id, "title": d.title, "authors": d.authors, "source_url": d.source_url,
            "source_type": d.source_type, "published": d.published, "language": d.language,
            "licence": d.licence, "tags": d.tags,
        }
        for i, b in enumerate(d.blocks):
            row = dict(meta, block_index=i, kind=b.kind, text=b.text)
            if b.level:
                row["level"] = b.level
            if b.start is not None:
                row["start"] = b.start
            if b.speaker:
                row["speaker"] = b.speaker
            lines.append(json.dumps(row, ensure_ascii=False))
    return "\n".join(lines) + ("\n" if lines else "")
