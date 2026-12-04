"""Manas Notes — reusable PySide6 rich-text notes components."""
from .core import (
    Note, NoteVersion, NoteComment, LocalStore, RichTextEdit, ManasEditor,
    NotesWorkspace, MediaDialog, MiniPlayer, VoiceRecorderDialog,
    SketchCanvas, SketchDialog, FindBar, markdown_to_html, html_to_markdown,
    NOTE_TEMPLATES, capabilities, html_to_plain, fetch_clip, pdf_text,
    ocr_image, transcribe_audio,
)

__version__ = "1.0.0"

__all__ = [
    "Note", "NoteVersion", "NoteComment", "LocalStore", "RichTextEdit",
    "ManasEditor", "NotesWorkspace", "MediaDialog", "MiniPlayer",
    "VoiceRecorderDialog", "SketchCanvas", "SketchDialog", "FindBar",
    "markdown_to_html", "html_to_markdown", "NOTE_TEMPLATES", "capabilities",
    "html_to_plain", "fetch_clip", "pdf_text", "ocr_image", "transcribe_audio",
]
