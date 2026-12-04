"""Near-duplicate detection with word shingles and Jaccard similarity (standard library).

Good for re-posted articles and near-identical transcripts. Comparison is pairwise,
which is fine for a personal library of a few thousand documents.
"""

from __future__ import annotations

import re
from itertools import combinations

from .model import Document

_WORD = re.compile(r"\w+")


def shingles(text: str, k: int = 5) -> frozenset[str]:
    words = _WORD.findall(text.lower())
    if len(words) < k:
        return frozenset([" ".join(words)]) if words else frozenset()
    return frozenset(" ".join(words[i:i + k]) for i in range(len(words) - k + 1))


def jaccard(a: frozenset, b: frozenset) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def near_duplicates(docs: list[Document], threshold: float = 0.6, k: int = 5) -> list[tuple[str, str, float]]:
    """Pairs of documents whose shingle overlap is at least `threshold`, most similar first."""
    sets = {d.id: shingles(d.text, k) for d in docs}
    pairs = []
    for (ida, sa), (idb, sb) in combinations(sets.items(), 2):
        score = jaccard(sa, sb)
        if score >= threshold:
            pairs.append((ida, idb, round(score, 3)))
    return sorted(pairs, key=lambda p: -p[2])


# -- semantic duplicates -----------------------------------------------------

def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def semantic_duplicates(docs: list[Document], embed, threshold: float = 0.9,
                        max_chars: int = 8000) -> list[tuple[str, str, float]]:
    """Pairs of documents whose embeddings are close, catching paraphrases shingles miss.

    `embed` is a callable `embed(texts: list[str]) -> list[list[float]]`, e.g. an
    OllamaEmbedder. Only the first `max_chars` of each document is embedded.
    """
    texts = [d.text[:max_chars] for d in docs]
    vectors = embed(texts)
    pairs = []
    for i, j in combinations(range(len(docs)), 2):
        score = _cosine(vectors[i], vectors[j])
        if score >= threshold:
            pairs.append((docs[i].id, docs[j].id, round(score, 3)))
    return sorted(pairs, key=lambda p: -p[2])
