"""Research Desk: projects are collections; this module analyses them.

A project groups documents (a collection). For each project we compute a
topic-by-document coverage matrix, terms that appear in only one document
(gaps), and a suggested reading order. All stdlib, built on topics.py.
"""

from __future__ import annotations

from . import topics as _topics
from .library import Library
from .model import Document

PROJECT_PREFIX = "project:"


def project_name(collection: str) -> str:
    return collection[len(PROJECT_PREFIX):] if collection.startswith(PROJECT_PREFIX) else collection


def project_docs(lib: Library, collection: str) -> list[Document]:
    return [lib.get(r["id"]) for r in lib.list(collection=collection)]


def coverage_matrix(docs: list[Document], top_terms: int = 12) -> dict:
    """{term: {doc_id: count}} plus per-doc topic lists, for the matrix view."""
    index = _topics.index_topics(docs)
    ranked = sorted(index.items(), key=lambda kv: -len(kv[1]))[:top_terms]
    matrix = {term: {did: 1 for did in ids} for term, ids in ranked}
    return {
        "terms": [t for t, _ in ranked],
        "matrix": matrix,
        "doc_topics": {d.id: (d.extra.get("topics") or _topics.topics_for(d))[:6] for d in docs},
    }


def gaps(docs: list[Document], min_docs: int = 2) -> list[dict]:
    """Terms covered by fewer than `min_docs` documents — the project's blind spots."""
    index = _topics.index_topics(docs)
    out = []
    for term, ids in index.items():
        if len(ids) < min_docs:
            out.append({"term": term, "docs": ids})
    return sorted(out, key=lambda g: len(g["docs"]))


def reading_order(docs: list[Document]) -> list[Document]:
    """Suggest an order: foundational/short docs first, then by shared topics."""
    return sorted(docs, key=lambda d: (d.word_count > 3000, d.word_count))


def project_summary(lib: Library, collection: str) -> dict:
    docs = project_docs(lib, collection)
    matrix = coverage_matrix(docs)
    return {
        "name": project_name(collection),
        "documents": len(docs),
        "words": sum(d.word_count for d in docs),
        "terms": len(matrix["terms"]),
        "gaps": len(gaps(docs)),
    }
