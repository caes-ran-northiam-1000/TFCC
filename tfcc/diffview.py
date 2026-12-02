"""Raw versus cleaned text: what was removed and what was added, word by word."""

from __future__ import annotations

import difflib
import html


def word_ops(raw: str, cleaned: str) -> list[tuple[str, str]]:
    """Sequence of ('equal' | 'delete' | 'insert', text) over whitespace-separated words."""
    a = raw.split()
    b = cleaned.split()
    ops: list[tuple[str, str]] = []
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            ops.append(("equal", " ".join(a[i1:i2])))
        else:
            if i2 > i1:
                ops.append(("delete", " ".join(a[i1:i2])))
            if j2 > j1:
                ops.append(("insert", " ".join(b[j1:j2])))
    return ops


def summary(raw: str, cleaned: str) -> dict:
    ops = word_ops(raw, cleaned)
    return {
        "removed_words": sum(len(t.split()) for op, t in ops if op == "delete"),
        "added_words": sum(len(t.split()) for op, t in ops if op == "insert"),
        "kept_words": sum(len(t.split()) for op, t in ops if op == "equal"),
    }


def to_html(raw: str, cleaned: str) -> str:
    """Standalone HTML: removed text struck through in red, added text underlined in green."""
    parts = []
    for op, text in word_ops(raw, cleaned):
        esc = html.escape(text)
        if op == "delete":
            parts.append(f'<del style="color:#b00020">{esc}</del>')
        elif op == "insert":
            parts.append(f'<ins style="color:#1b7f3b">{esc}</ins>')
        else:
            parts.append(esc)
    body = " ".join(parts)
    return ("<!doctype html><meta charset='utf-8'><title>Diff</title>"
            "<body style='font-family:sans-serif;line-height:1.6;max-width:50em;margin:2em auto'>"
            f"<p>{body}</p></body>")


def to_text(raw: str, cleaned: str) -> str:
    """Plain-text diff: [-removed-] and {+added+} markers."""
    out = []
    for op, text in word_ops(raw, cleaned):
        if op == "delete":
            out.append(f"[-{text}-]")
        elif op == "insert":
            out.append(f"{{+{text}+}}")
        else:
            out.append(text)
    return " ".join(out) + "\n"
