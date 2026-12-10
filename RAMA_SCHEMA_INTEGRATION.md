# Rama AI Universal Base Schema Integration

This document describes the integration of the Rama AI universal base schema into TFCC.

## Overview

All fetching and cleaning operations in TFCC now produce texts conforming to the Rama AI universal base schema format. **All render functions include Rama schema metadata in their output.**

## Rama Schema Format

```json
{
  "schema": "rama_universal_base_schema",
  "schema_version": "1.0",
  "record_id": "",
  "parent_record_id": "",
  "collection": "",
  "kind": "",
  "tags": [],
  "created_at": "2026-11-27T00:00:00+00:00",
  "updated_at": "2026-11-27T00:00:00+00:00",
  "extensions": {},
  "title": "",
  "text": ""
}
```

## Field Mapping

| Rama Field | TFCC Source | Description |
|------------|-------------|-------------|
| `schema` | Fixed | `"rama_universal_base_schema"` |
| `schema_version` | Fixed | `"1.0"` |
| `record_id` | `doc.id` | Document ID (first 16 chars of content hash) |
| `parent_record_id` | Optional | Optional parent record ID (parameter) |
| `collection` | `doc.source_type` | Source type (youtube, web, file, etc.) or custom |
| `kind` | `doc.source_type` | Source type or custom kind |
| `tags` | `doc.tags` | Document tags |
| `created_at` | `doc.retrieved` | Document retrieval date |
| `updated_at` | Current time | Current UTC timestamp |
| `extensions` | `doc.extra` | Non-TFCC-internal extra fields |
| `title` | `doc.title` | Document title |
| `text` | `doc.text` | Full document text |

## New Module: `tfcc/rama_schema.py`

This module provides the core schema conversion functions:

### `document_to_rama_schema(doc, collection="", kind="", parent_record_id=None, extensions=None)`

Converts a TFCC Document to a Rama schema dict.

### `rama_schema_to_json(doc, **kwargs)`

Converts a Document to Rama schema JSON string.

### `attach_rama_schema_to_document(doc, collection="", kind="", parent_record_id=None, extensions=None)`

Attaches Rama schema metadata to a Document's `extra` field for front matter rendering.

## Integration Points

### 1. Session Functions (`tfcc/session.py`)

- `fetch_document(source, *, cache_dir=None, attach_rama=True)` - Automatically attaches Rama schema after fetching
- `clean_copy(doc, preset="default", attach_rama=True)` - Automatically attaches Rama schema after cleaning
- `clean_in_place(doc, preset="default", attach_rama=True)` - Automatically attaches Rama schema after cleaning
- `export_rama_schema(doc, path, **kwargs)` - Export function for Rama schema JSON

### 2. Render Functions (`tfcc/render.py`)

- `render_rama_schema(doc, **kwargs)` - Render Document as Rama schema JSON

### 3. Export Functions (`tfcc/exporters.py`)

- `to_rama_schema(doc, path, **kwargs)` - Export Document as Rama schema JSON file

### 4. CLI Commands (`tfcc/cli.py`)

- `tfcc clean` - Automatically attaches Rama schema after cleaning
- `tfcc fetch` - Automatically attaches Rama schema after cleaning
- `tfcc convert --format rama` - Export library document as Rama schema JSON

### 5. Front Matter (`tfcc/render.py`)

The `front_matter()` function now includes Rama schema fields when present in `doc.extra["rama_schema"]`:

```yaml
---
title: "Document Title"
author: "Author"
rama_schema:
  record_id: "abc123"
  collection: "youtube"
  kind: "video_transcript"
  title: "Document Title"
  tags: ["tag1", "tag2"]
  extensions:
    custom_field: "value"
---
```

## Usage Examples

### Python API

```python
from tfcc import rama_schema
from tfcc.model import Document, Block

# Create a document
doc = Document(
    title="My Document",
    source_type="youtube",
    tags=["video", "education"],
    blocks=[Block(kind="paragraph", text="Content here")],
)
doc.raw_hash = "abc123"

# Convert to Rama schema
schema = rama_schema.document_to_rama_schema(
    doc,
    collection="educational_videos",
    kind="transcript",
)

# Export as JSON
json_output = rama_schema.rama_schema_to_json(doc)

# Attach to document
rama_schema.attach_rama_schema_to_document(doc)
```

### Session API

```python
from tfcc.session import fetch_document, clean_copy

# Fetch with Rama schema
doc = fetch_document("https://youtube.com/watch?v=example")

# Clean with Rama schema
cleaned, raw = clean_copy(doc, preset="youtube-auto", attach_rama=True)

# Export as Rama schema
from tfcc.session import export_rama_schema
export_rama_schema(cleaned, "output.json", collection="videos", kind="transcript")
```

### CLI

```bash
# Clean a file (Rama schema attached automatically)
python -m tfcc clean input.srt --format md

# Fetch a video (Rama schema attached automatically)
python -m tfcc fetch "https://youtube.com/watch?v=example"

# Convert library document to Rama schema JSON
python -m tfcc convert DOC_ID --format rama --out output.json
```

## Extensions Filtering

TFCC internal fields are automatically filtered from the Rama schema `extensions` field:

**Filtered out:**
- `raw_text`
- `raw_envelope`
- `preset`
- `citation_style`
- `video_id`
- `revision_id`
- `doi`
- `isbn`
- `episode_id`
- `report_id`
- `source_id`
- `guests`

**Kept in extensions:**
- All other custom fields from `doc.extra`

## Testing

Unit tests are provided in `tests/test_rama_schema.py`:

```bash
python3 -m unittest tests.test_rama_schema -v
```

## Backward Compatibility

The integration is fully backward compatible:

- All existing functions work without changes
- Rama schema attachment is optional (default `attach_rama=True` can be set to `False`)
- Existing exports (md, txt, epub, docx, jsonl) are unaffected
- The Rama schema is only included in front matter when present

## Files Modified

1. `tfcc/rama_schema.py` - New module for schema conversion
2. `tfcc/session.py` - Integrated Rama schema into fetch/clean/export functions
3. `tfcc/render.py` - Added `render_rama_schema()` and front matter support
4. `tfcc/exporters.py` - Added `to_rama_schema()` export function
5. `tfcc/cli.py` - Added Rama schema to clean/fetch/convert commands
6. `tfcc/__init__.py` - Exported rama_schema module
7. `tests/test_rama_schema.py` - New test file for Rama schema functions
