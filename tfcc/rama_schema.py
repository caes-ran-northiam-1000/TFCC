"""Rama AI universal base schema integration.

Converts TFCC Document objects to the Rama universal base schema format.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from .model import Document

RAMA_SCHEMA_NAME = "rama_universal_base_schema"
RAMA_SCHEMA_VERSION = "1.0"


def document_to_rama_schema(
    doc: Document,
    collection: str = "",
    kind: str = "",
    parent_record_id: str | None = None,
    extensions: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Convert a TFCC Document to Rama universal base schema format.

    All TFCC metadata fields go into extensions. Top-level fields are only
    the Rama schema required fields.

    Args:
        doc: The TFCC Document to convert
        collection: Optional collection name (defaults to source_type if not provided)
        kind: Optional kind field (defaults to source_type if not provided)
        parent_record_id: Optional parent record ID
        extensions: Optional additional extensions (merged with doc.extra)

    Returns:
        A dict conforming to the Rama universal base schema
    """
    # Use current time for updated_at
    now = datetime.now(timezone.utc).isoformat()

    # Build extensions with ALL TFCC metadata (except title - it's at top level)
    extra = getattr(doc, "extra", {}) or {}
    rama_extensions = {}

    # Add all TFCC document fields to extensions (except title)
    if doc.authors:
        rama_extensions["authors"] = list(doc.authors)
    if doc.source_url:
        rama_extensions["source_url"] = doc.source_url
    if doc.source_name:
        rama_extensions["source_name"] = doc.source_name
    if doc.source_type:
        rama_extensions["source_type"] = doc.source_type
    if doc.retrieved:
        rama_extensions["retrieved"] = doc.retrieved
    if doc.published:
        rama_extensions["published"] = doc.published
    if doc.licence:
        rama_extensions["licence"] = doc.licence
    if doc.language:
        rama_extensions["language"] = doc.language
    if doc.transcript_type:
        rama_extensions["transcript_type"] = doc.transcript_type
    if doc.tags:
        rama_extensions["tags"] = list(doc.tags)
    rama_extensions["word_count"] = doc.word_count
    rama_extensions["reading_time"] = doc.reading_time

    # Add extra fields (excluding truly internal ones)
    tfcc_internal_keys = {
        "raw_text", "raw_envelope", "rama_schema"
    }
    for key, value in extra.items():
        if key not in tfcc_internal_keys and value not in ("", [], None):
            rama_extensions[key] = value

    # Merge with provided extensions
    if extensions:
        rama_extensions.update(extensions)

    # Map only Rama schema required fields to top level
    schema = {
        "schema": RAMA_SCHEMA_NAME,
        "schema_version": RAMA_SCHEMA_VERSION,
        "record_id": doc.id or "",
        "parent_record_id": parent_record_id or "",
        "collection": collection or doc.source_type or "",
        "kind": kind or doc.source_type or "",
        "tags": list(doc.tags or []),
        "created_at": doc.retrieved or now,
        "updated_at": now,
        "extensions": rama_extensions,
        "title": doc.title or "",
        "text": doc.text or "",
    }

    return schema


def rama_schema_to_json(doc: Document, **kwargs) -> str:
    """Convert a Document to Rama schema JSON string.

    Args:
        doc: The TFCC Document to convert
        **kwargs: Additional arguments passed to document_to_rama_schema

    Returns:
        JSON string conforming to the Rama universal base schema
    """
    schema = document_to_rama_schema(doc, **kwargs)
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"


def attach_rama_schema_to_document(
    doc: Document,
    collection: str = "",
    kind: str = "",
    parent_record_id: str | None = None,
    extensions: dict[str, Any] | None = None,
) -> Document:
    """Attach Rama schema metadata to a Document's extra field.

    This allows the Rama schema to be embedded in the Document and
    rendered in front matter.

    Args:
        doc: The TFCC Document to modify
        collection: Optional collection name
        kind: Optional kind field
        parent_record_id: Optional parent record ID
        extensions: Optional additional extensions

    Returns:
        The modified Document (with rama_schema in extra)
    """
    if not hasattr(doc, "extra") or doc.extra is None:
        doc.extra = {}

    schema = document_to_rama_schema(
        doc,
        collection=collection,
        kind=kind,
        parent_record_id=parent_record_id,
        extensions=extensions,
    )

    # Store only the essential Rama fields in extra (not the full schema to avoid redundancy)
    doc.extra["rama_schema"] = {
        "record_id": schema["record_id"],
        "collection": schema["collection"],
        "kind": schema["kind"],
        "tags": schema["tags"],
        "title": schema["title"],
        "extensions": schema["extensions"],
    }

    return doc
