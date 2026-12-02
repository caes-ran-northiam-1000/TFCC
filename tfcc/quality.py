"""Quality report: a summary of a cleaned document and the things worth a second look."""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import Document

LOW_RETENTION = 0.95
LONG_PARAGRAPH = 250
MIN_PUNCTUATED_SHARE = 0.2


@dataclass
class Report:
    title: str
    words: int
    paragraphs: int
    headings: int
    retention: float | None
    punctuated_share: float
    longest_paragraph: int
    stages: list[str]
    flags: list[str] = field(default_factory=list)


def assess(doc: Document) -> Report:
    paras = [b for b in doc.blocks if b.kind == "paragraph"]
    retention_entry = next((h for h in doc.history if h.get("stage") == "retention"), None)
    retention = retention_entry["ratio"] if retention_entry else None
    punctuated = sum(1 for b in paras if b.text.rstrip()[-1:] in ".!?\"'”’)") if paras else 0
    share = punctuated / len(paras) if paras else 0.0
    longest = max((len(b.text.split()) for b in paras), default=0)
    report = Report(
        title=doc.title, words=doc.word_count, paragraphs=len(paras),
        headings=sum(b.kind == "heading" for b in doc.blocks),
        retention=retention, punctuated_share=round(share, 3), longest_paragraph=longest,
        stages=[h["stage"] for h in doc.history],
    )
    if retention is not None and retention < LOW_RETENTION:
        report.flags.append(f"low word retention ({retention:.1%}): check the cleaning settings")
    if not doc.title:
        report.flags.append("no title")
    if not doc.authors:
        report.flags.append("no author")
    if not doc.published:
        report.flags.append("no publication date")
    if longest > LONG_PARAGRAPH:
        report.flags.append(f"very long paragraph ({longest} words): consider a lower paragraph size")
    if paras and share < MIN_PUNCTUATED_SHARE:
        report.flags.append("little punctuation: auto-captions usually need restored punctuation (see polish)")
    if doc.extra.get("extractor") == "stdlib":
        report.flags.append("extracted with the built-in parser: compare with the page")
    if doc.word_count == 0:
        report.flags.append("empty document")
    return report


def to_text(report: Report) -> str:
    lines = [
        f"Quality: {report.title or 'untitled'}",
        f"  words {report.words}, paragraphs {report.paragraphs}, headings {report.headings}",
        f"  word retention {'n/a' if report.retention is None else f'{report.retention:.1%}'}",
        f"  punctuated paragraphs {report.punctuated_share:.0%}, longest paragraph {report.longest_paragraph} words",
        f"  stages: {', '.join(report.stages) or 'none'}",
    ]
    lines += [f"  ! {f}" for f in report.flags] or ["  no flags"]
    return "\n".join(lines) + "\n"
