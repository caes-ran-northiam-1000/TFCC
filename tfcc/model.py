"""Shared data model: Block, Document, hashing and naming helpers. No I/O."""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from dataclasses import asdict, dataclass, field

BLOCK_KINDS = ("heading", "paragraph", "quote", "list", "caption")


@dataclass
class Block:
    """One unit of text. Cleaners and renderers work only on these."""

    kind: str
    text: str
    level: int = 0             # heading level (1-6)
    start: float | None = None  # seconds into the source, when known
    end: float | None = None    # seconds into the source, when known
    speaker: str | None = None
    anchor: int | None = None   # index of the source line or cue

    def __post_init__(self) -> None:
        if self.kind not in BLOCK_KINDS:
            raise ValueError(f"unknown block kind: {self.kind!r}")

    def to_dict(self) -> dict:
        # Keep falsy-but-meaningful values like start=0.0 and anchor=0.
        return {k: v for k, v in asdict(self).items() if v is not None and v != ""}

    @classmethod
    def from_dict(cls, d: dict) -> "Block":
        fields = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in fields})


@dataclass
class Document:
    """A fetched or imported text with its provenance."""

    title: str = ""
    authors: list[str] = field(default_factory=list)
    source_url: str = ""
    source_type: str = "text"    # youtube | web | file | docx | pdf | text
    source_name: str = ""        # channel, site, or file name
    retrieved: str = ""          # ISO date the source was read
    published: str = ""          # ISO date, or "" when unknown
    licence: str = ""
    language: str = ""
    transcript_type: str = ""    # Manual | Auto-generated | ""
    tags: list[str] = field(default_factory=list)
    blocks: list[Block] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)
    raw_hash: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        return self.raw_hash[:16]

    @property
    def text(self) -> str:
        return "\n\n".join(b.text for b in self.blocks)

    @property
    def word_count(self) -> int:
        return len(self.text.split())

    @property
    def reading_time(self) -> int:
        return max(1, math.ceil(self.word_count / 230))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["blocks"] = [b.to_dict() for b in self.blocks]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Document":
        d = dict(d)
        d["blocks"] = [Block.from_dict(b) for b in d.get("blocks", [])]
        fields = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in fields})


def content_hash(raw_text: str) -> str:
    """Hash of the words in a source, ignoring case, spacing and line breaks.

    Two copies of the same transcript hash the same even if reformatted, which is
    what deduplication needs.
    """
    words = re.findall(r"\w+", unicodedata.normalize("NFC", raw_text).lower())
    return hashlib.sha256(" ".join(words).encode("utf-8")).hexdigest()


def slugify(text: str, max_len: int = 80) -> str:
    """Filename-safe slug. Latin titles are transliterated; other scripts keep their letters."""
    ascii_form = unicodedata.normalize("NFKD", text)
    ascii_form = "".join(c for c in ascii_form if not unicodedata.combining(c))
    ascii_form = ascii_form.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_form).strip("-")
    if not slug:
        # No Latin letters at all (e.g. Japanese or Arabic titles): keep unicode word characters.
        slug = re.sub(r"[\W_]+", "-", unicodedata.normalize("NFC", text).lower(),
                      flags=re.UNICODE).strip("-")
    return slug[:max_len].strip("-") or "untitled"
