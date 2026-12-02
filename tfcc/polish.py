"""Optional LLM polish, off by default.

The model is asked to fix punctuation and paragraphing only. Its output is then
checked against the original words. If more than `threshold` of the words were
lost or invented, the output is rejected and the original is kept. Provenance
(model name, threshold, blocks changed) is recorded in the document history.

No model is bundled. Pass any callable `model(prompt: str, text: str) -> str`.
"""

from __future__ import annotations

import copy

from .model import Document
from .pipeline import retention

INSTRUCTION = (
    "Fix punctuation, capitalisation and paragraph breaks in the text below. "
    "Do not add, remove, reorder or reword any words. Return only the corrected text."
)


class PolishRejected(Exception):
    """The model changed the words beyond the allowed threshold."""


class NullModel:
    """Returns its input unchanged. Useful for tests and as a placeholder."""

    name = "null"

    def __call__(self, prompt: str, text: str) -> str:
        return text


def word_drift(original: str, polished: str) -> float:
    """Share of words lost or added, from 0 (identical words) to 1 (nothing in common)."""
    a = original.split()
    b = polished.split()
    if not a and not b:
        return 0.0
    kept = retention(a, b)
    lost = 1 - kept
    added = 1 - retention(b, a)
    return max(lost, added)


def polish_document(doc: Document, model, *, threshold: float = 0.02,
                    model_name: str | None = None) -> Document:
    """Return a polished copy of the document. Raises PolishRejected if the guard fails."""
    name = model_name or getattr(model, "name", type(model).__name__)
    out = copy.deepcopy(doc)
    changed = 0
    for block in out.blocks:
        if block.kind not in ("paragraph", "quote", "caption"):
            continue
        candidate = model(INSTRUCTION, block.text).strip()
        if not candidate:
            raise PolishRejected("model returned empty text")
        drift = word_drift(block.text, candidate)
        if drift > threshold:
            raise PolishRejected(
                f"model changed the words (drift {drift:.1%}, limit {threshold:.1%}); original kept")
        if candidate != block.text:
            block.text = candidate
            changed += 1
    out.history.append({"stage": "polish", "model": name, "threshold": threshold,
                        "blocks_changed": changed})
    return out
