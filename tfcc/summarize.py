"""Extractive summarization and key-phrase extraction. Standard library only.

Sentences are scored by how many of the document's frequent content words they
contain (a lightweight TextRank). The top sentences are returned in their original
order so the summary still reads like the source.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from .corpus_tools import STOPWORDS, tokens
from .model import Document
from .pipeline import split_sentences

_WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?", re.UNICODE)


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in split_sentences(text.replace("\n", " ")) if len(s.split()) >= 5]


def _content_counts(text: str) -> Counter:
    return Counter(t for t in tokens(text) if t not in STOPWORDS and len(t) > 2)


def summarize(text: str, max_sentences: int = 5) -> list[str]:
    """Top sentences by content-word coverage, returned in document order."""
    sents = _sentences(text)
    if not sents:
        return [text.strip()] if text.strip() else []
    if len(sents) <= max_sentences:
        return sents
    counts = _content_counts(text)
    if not counts:
        return sents[:max_sentences]
    # Words that appear once carry little signal; damp them with log frequency.
    weights = {w: math.log1p(c) for w, c in counts.items()}
    scored = []
    for i, s in enumerate(sents):
        words = set(tokens(s))
        score = sum(weights[w] for w in words if w in weights)
        # Slightly prefer earlier sentences on ties and penalise very short ones.
        score /= math.sqrt(max(1, len(words)))
        scored.append((score - i * 1e-4, i, s))
    top = sorted(scored, key=lambda x: -x[0])[:max_sentences]
    return [s for _, _, s in sorted(top, key=lambda x: x[1])]


def keyphrases(text: str, top: int = 10) -> list[str]:
    """Frequent unigrams and bigrams that are not stopwords, most frequent first."""
    words = [t for t in tokens(text) if t not in STOPWORDS and len(t) > 2]
    uni = Counter(words)
    bi = Counter(zip(words, words[1:]))
    phrases: Counter = Counter()
    for w, c in uni.items():
        phrases[w] += c
    for (a, b), c in bi.items():
        phrases[f"{a} {b}"] += c
    # A bigram containing a strong unigram is redundant; keep it anyway only when frequent.
    ranked = [(p, c) for p, c in phrases.most_common(top * 3)]
    out: list[str] = []
    for phrase, _ in ranked:
        if phrase in out:
            continue
        parts = phrase.split()
        if len(parts) == 2 and parts[0] in STOPWORDS | {parts[1]}:
            continue
        out.append(phrase)
        if len(out) >= top:
            break
    return out


def annotate(doc: Document, max_sentences: int = 5, top_phrases: int = 10) -> Document:
    """Store summary and key phrases on the document's extra dict. Returns doc."""
    text = doc.text
    if text.strip():
        doc.extra["summary"] = summarize(text, max_sentences)
        doc.extra["keyphrases"] = keyphrases(text, top_phrases)
    return doc
