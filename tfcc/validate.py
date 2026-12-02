"""Structure checks for generated Markdown. Standard library; markdown-it-py is used when installed."""

from __future__ import annotations

import re


def check_markdown(md: str) -> list[str]:
    """Problems found in the text. An empty list means no problems were detected."""
    problems: list[str] = []
    defs = set(re.findall(r"^\[\^(\w+)\]:", md, re.M))
    refs = set(re.findall(r"\[\^(\w+)\](?!:)", md))
    for r in sorted(refs - defs):
        problems.append(f"footnote [^{r}] is referenced but never defined")
    for d in sorted(defs - refs):
        problems.append(f"footnote [^{d}] is defined but never referenced")

    last = 0
    for line in md.split("\n"):
        h = re.match(r"^(#{1,6})\s+\S", line)
        if h:
            level = len(h.group(1))
            if last and level > last + 1:
                problems.append(f"heading jumps from level {last} to {level}: {line.strip()[:50]}")
            last = level

    for m in re.finditer(r"\[([^\]\n]*)\]\(([^)\n]*)\)", md):
        target = m.group(2).strip()
        if not target:
            problems.append(f"empty link target for [{m.group(1)}]")
    opened = len(re.findall(r"\[", md)) - len(re.findall(r"\]", md))
    if opened > 0:
        problems.append("unbalanced square brackets")
    if re.search(r"\]\([^)\n]*$", md, re.M):
        problems.append("link missing its closing parenthesis")
    return problems


def check_with_markdown_it(md: str) -> list[str]:  # pragma: no cover - needs markdown-it-py
    from markdown_it import MarkdownIt  # type: ignore

    tokens = MarkdownIt().parse(md)
    return [] if tokens else ["markdown produced no tokens"]
