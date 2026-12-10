"""Tests for Rama AI universal base schema integration."""

import json
import unittest

from tfcc import rama_schema
from tfcc.model import Document, Block


class TestRamaSchema(unittest.TestCase):
    """Test Rama schema conversion functions."""

    def test_document_to_rama_schema_basic(self):
        """Test basic Document to Rama schema conversion."""
        doc = Document(
            title="Test Document",
            source_type="youtube",
            source_name="Test Channel",
            source_url="https://example.com",
            retrieved="2026-01-01T00:00:00Z",
            tags=["test", "example"],
            blocks=[
                Block(kind="paragraph", text="This is a test paragraph."),
            ],
        )
        doc.raw_hash = "abc123"

        schema = rama_schema.document_to_rama_schema(doc)

        self.assertEqual(schema["schema"], "rama_universal_base_schema")
        self.assertEqual(schema["schema_version"], "1.0")
        self.assertEqual(schema["record_id"], doc.id)
        self.assertEqual(schema["collection"], "youtube")
        self.assertEqual(schema["kind"], "youtube")
        self.assertEqual(schema["tags"], ["test", "example"])
        self.assertEqual(schema["title"], "Test Document")
        self.assertEqual(schema["text"], "This is a test paragraph.")
        self.assertIn("created_at", schema)
        self.assertIn("updated_at", schema)

    def test_document_to_rama_schema_with_overrides(self):
        """Test Document to Rama schema with custom overrides."""
        doc = Document(
            title="Test",
            source_type="web",
            tags=["web"],
            blocks=[Block(kind="paragraph", text="Content")],
        )
        doc.raw_hash = "xyz789"

        schema = rama_schema.document_to_rama_schema(
            doc,
            collection="custom_collection",
            kind="article",
            parent_record_id="parent123",
            extensions={"custom_field": "custom_value"},
        )

        self.assertEqual(schema["collection"], "custom_collection")
        self.assertEqual(schema["kind"], "article")
        self.assertEqual(schema["parent_record_id"], "parent123")
        self.assertEqual(schema["extensions"]["custom_field"], "custom_value")

    def test_rama_schema_to_json(self):
        """Test Rama schema JSON output."""
        doc = Document(
            title="JSON Test",
            source_type="file",
            blocks=[Block(kind="paragraph", text="Test content")],
        )
        doc.raw_hash = "json123"

        json_str = rama_schema.rama_schema_to_json(doc)
        schema = json.loads(json_str)

        self.assertEqual(schema["schema"], "rama_universal_base_schema")
        self.assertEqual(schema["title"], "JSON Test")
        self.assertTrue(json_str.endswith("\n"))

    def test_attach_rama_schema_to_document(self):
        """Test attaching Rama schema to Document extra field."""
        doc = Document(
            title="Attachment Test",
            source_type="youtube",
            tags=["video"],
            blocks=[Block(kind="paragraph", text="Content")],
        )
        doc.raw_hash = "attach123"

        rama_schema.attach_rama_schema_to_document(
            doc,
            collection="videos",
            kind="transcript",
        )

        self.assertIn("rama_schema", doc.extra)
        self.assertEqual(doc.extra["rama_schema"]["record_id"], doc.id)
        self.assertEqual(doc.extra["rama_schema"]["collection"], "videos")
        self.assertEqual(doc.extra["rama_schema"]["kind"], "transcript")
        self.assertEqual(doc.extra["rama_schema"]["title"], "Attachment Test")
        self.assertEqual(doc.extra["rama_schema"]["tags"], ["video"])

    def test_extensions_filter_tfcc_internal_fields(self):
        """Test that only truly internal fields (raw_text, raw_envelope, rama_schema) are filtered from extensions."""
        doc = Document(
            title="Extensions Test",
            source_type="web",
            blocks=[Block(kind="paragraph", text="Content")],
        )
        doc.raw_hash = "ext123"
        doc.extra = {
            "raw_text": "raw",
            "raw_envelope": "envelope",
            "preset": "default",
            "custom_field": "custom_value",
            "video_id": "abc123",
        }

        schema = rama_schema.document_to_rama_schema(doc)

        # Only truly internal fields should not be in extensions
        self.assertNotIn("raw_text", schema["extensions"])
        self.assertNotIn("raw_envelope", schema["extensions"])

        # Other TFCC fields should be in extensions
        self.assertIn("preset", schema["extensions"])
        self.assertIn("video_id", schema["extensions"])

        # Custom field should be in extensions
        self.assertEqual(schema["extensions"]["custom_field"], "custom_value")


if __name__ == "__main__":
    unittest.main()
