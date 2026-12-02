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
