"""
============================================================================
manas_editor.py — self-contained PySide6 note editor + notes workspace
============================================================================
A single-file, drop-in port of ManasEditor.tsx (React) to PySide6 / Qt Widgets.
Only hard dependency: PySide6.   Optional: pygments (code syntax colouring).

WHAT YOU GET
------------
Widgets
  ManasEditor     one-note editor: title, toolbar, rich body, side panels
  NotesWorkspace  full app widget: searchable sidebar + ManasEditor + trash,
                  pinning, templates, import/export, JSON persistence
  RichTextEdit    the bare rich-text surface (use it alone if you want)
  MediaDialog     audio / video player used for attachments

Editing (port of the TSX contentEditable surface)
  * Full rich text: bold/italic/underline/strike, inline code, highlight,
    text colour, links, alignment, H1-H3, quote, code block (+pygments),
    bullet / numbered / task lists (clickable checkboxes), tables, dividers
  * Markdown typing rules: "# " "## " "### " "- " "1. " "> " "[] "
    "```lang⏎" "---⏎"
  * "/" slash menu at the start of a block (keyboard navigable)
  * Markdown paste -> rich text; HTML paste handled natively
  * Native undo / redo (Qt document stack)
  * Find bar (Ctrl+F)

Multimodal
  * Images: toolbar, clipboard paste, drag-and-drop, embedded as data URIs,
    right-click to resize (25/50/75/100 %/custom)
  * File attachments (copied into the store's assets folder) — audio/video
    attachments open in a built-in player, other files in the OS default app
  * Tables, wiki links, markdown round-trip

Organisation (same feature set as the TSX)
  * Version timeline with diff-vs-current and one-click restore
  * Comments anchored to selected text, resolve / reopen
  * Links panel: outgoing [[wiki]] links, backlinks, tasks (via provider)
  * [[wiki]] / [[target|label]] linkified on blur; click to navigate
  * Export Markdown / HTML / PDF, import .md files or folders, Share link
  * Persistence: atomic JSON file store with debounced writes
  * Light / dark theme

Not ported: the /api/presence heartbeat (needs the manas-notes server).
ManasEditor exposes `heartbeat` hooks if you want to add it back.

USAGE
-----
    from workspaces.editor.notes_editor import NotesWorkspace
    app = QApplication([]); w = NotesWorkspace(); w.show(); app.exec()

    # or embed only the editor, mirroring the React props:
    ed = ManasEditor(store=LocalStore("~/mynotes"))
    ed.set_note(Note(id="a", title="Hello", content_html="<p>hi</p>"))
    ed.set_all_notes(notes)                # enables wiki links panel
    ed.titleChanged.connect(...)           # onTitleChange
    ed.contentChanged.connect(...)         # onContentChange (~400 ms debounce)
    ed.openDiscussion.connect(...)         # onOpenDiscussion
    ed.toggleNotes.connect(...)            # onToggleNotes
    ed.noteSelected.connect(...)           # onSelectNote
    ed.openTask.connect(...)               # onOpenTask
    ed.importNotes.connect(...)            # onImportNotes (list of dicts)
    ed.tasks_provider = lambda note_id: [("t1", "Title", False)]
============================================================================
"""
from __future__ import annotations

import base64
import difflib
import html as _html
import json
import os
import re
import shutil
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field, fields
from datetime import date
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote, unquote

from PySide6.QtCore import (QBuffer, QByteArray, QIODevice, QMimeData, QPoint, QRegularExpression,
                            QStandardPaths, Qt, QTimer, QUrl, Signal, QObject, QSize)
from PySide6.QtGui import (QAction, QBrush, QColor, QDesktopServices, QFont, QFontDatabase, QGuiApplication,
                           QImage, QKeySequence, QPageSize, QPalette, QPdfWriter, QPixmap, QShortcut,
                           QSyntaxHighlighter, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument,
                           QTextDocumentFragment, QTextFormat, QTextImageFormat, QTextLength, QTextListFormat,
                           QTextTableFormat)
from PySide6.QtWidgets import (QApplication, QColorDialog, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QMessageBox, QPushButton, QSlider, QSplitter, QTabWidget, QTextBrowser,
                               QTextEdit, QToolButton, QVBoxLayout, QWidget)

try:  # optional syntax colouring
    from pygments import lex
    from pygments.lexers import get_lexer_by_name
    from pygments.token import Token
    _HAS_PYGMENTS = True
except Exception:  # pragma: no cover
    _HAS_PYGMENTS = False

__all__ = ["Note", "NoteVersion", "NoteComment", "LocalStore", "RichTextEdit", "ManasEditor",
           "NotesWorkspace", "MediaDialog", "markdown_to_html", "html_to_markdown", "NOTE_TEMPLATES"]


# ===========================================================================
# Small helpers
# ===========================================================================
def _pid(prop) -> int:
    """Qt property enums -> int (works across PySide6 enum implementations)."""
    return prop.value if hasattr(prop, "value") else int(prop)


P_CODE_LANG = _pid(QTextFormat.Property.BlockCodeLanguage)
P_QUOTE = _pid(QTextFormat.Property.BlockQuoteLevel)
P_USER = _pid(QTextFormat.Property.UserProperty)
UP_INLINE_CODE = P_USER + 1
UP_HIGHLIGHT = P_USER + 2

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg"}
MEDIA_EXT = {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac", ".mp4", ".mov", ".mkv", ".webm", ".avi"}
HEAD_SCALE = {1: 2.0, 2: 1.5, 3: 1.25}
WIKI_RE = re.compile(r"\[\[([^\]|]{1,120})(?:\|([^\]]{1,120}))?\]\]")
BLOCK_MD = re.compile(r"^\s*(#{1,6}\s|>\s?|[-*+]\s|\d+[.)]\s|```|\|.*\||(-{3,}|\*{3,}|_{3,})$)", re.M)
INLINE_MD = re.compile(r"(\*\*[^*]+\*\*|__[^_]+__|~~[^~]+~~|`[^`]+`|\[[^\]]+\]\([^)\s]+[^)]*\))")


def _now_id(prefix: str) -> str:
    return f"{prefix}-{int(time.time() * 1000):x}-{uuid.uuid4().hex[:4]}"


def looks_like_markdown(text: str) -> bool:
    return bool(text) and bool(BLOCK_MD.search(text) or INLINE_MD.search(text))


def html_to_plain(html: str) -> str:
    html = re.sub(r"(?is)<head.*?</head>|<style.*?</style>", " ", html or "")
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", html))).strip()


# ===========================================================================
# Data model  (src/data/notes.ts)
# ===========================================================================
@dataclass
class Note:
    id: str = field(default_factory=lambda: _now_id("note"))
    title: str = "New Page"
    content_html: str = "<p></p>"
    icon: str = "page"
    pinned: bool = False
    updated_at: float = field(default_factory=time.time)
    rev: int = 0
    instructions: str = ""
    trashed: bool = False
    trashed_at: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Note":
        names = {f.name for f in fields(Note)}
        return Note(**{k: v for k, v in d.items() if k in names})


@dataclass
class NoteVersion:
    id: str
    note_id: str
    title: str
    content_html: str
    ts: float
    rev: int = 0


@dataclass
class NoteComment:
    id: str
    note_id: str
    quote: str
    text: str
    ts: float
    resolved: bool = False


NOTE_TEMPLATES = [
    {"id": "blank", "label": "Blank page", "title": "New Page", "html": "<p></p>"},
    {"id": "meeting", "label": "Meeting notes", "title": "Meeting notes",
     "html": "<h2>Meeting notes</h2><p><b>Date:</b> <i>{{date}}</i></p><p><b>Attendees:</b></p><ul><li></li></ul>"
             "<h3>Agenda</h3><ol><li></li></ol><h3>Notes</h3><ul><li></li></ul><h3>Action items</h3>"
             "<ul><li><b>Owner:</b> — <i>Due:</i></li></ul>"},
    {"id": "journal", "label": "Journal", "title": "Journal",
     "html": "<h2>Journal — {{date}}</h2><p><b>Gratitude:</b></p><ul><li></li></ul><p><b>Wins today:</b></p>"
             "<ul><li></li></ul><p><b>Lessons:</b></p><ul><li></li></ul>"},
    {"id": "weekly", "label": "Weekly review", "title": "Weekly review",
     "html": "<h2>Weekly review</h2><h3>This week</h3><ul><li>What went well?</li><li>What was hard?</li></ul>"
             "<h3>Next week</h3><ul><li>Top 3 priorities:</li></ul><h3>Notes</h3><p></p>"},
]

_WELCOME = ("<h2>Welcome to Manas Notes</h2><p>Type <b>/</b> at the start of a line for blocks, paste images, "
            "drop files, or write markdown like <code># heading</code>.</p><ul><li>Link notes with [[wiki links]]</li>"
            "<li>Right-click images to resize</li></ul>")


# ===========================================================================
# Persistence  (src/services/localStore.ts) — atomic JSON file, debounced
# ===========================================================================
class LocalStore(QObject):
    def __init__(self, path: str | os.PathLike | None = None, parent=None):
        super().__init__(parent)
        if path:
            base = Path(os.path.expanduser(str(path)))
        else:
            loc = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
            base = Path(loc or Path.home() / ".manas_notes") / "manas_notes"
        self.dir = base
        self.assets = base / "assets"
        self.assets.mkdir(parents=True, exist_ok=True)
        self.file = base / "store.json"
        self._data: dict = {}
        try:
            self._data = json.loads(self.file.read_text("utf-8"))
        except Exception:
            self._data = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.flush)

    def get(self, key: str, default=None):
        return self._data.get(key, default)

    def set(self, key: str, value) -> None:
        self._data[key] = value
        self._timer.start()

    def delete(self, key: str) -> None:
        self._data.pop(key, None)
        self._timer.start()

    def flush(self) -> None:
        try:
            tmp = self.file.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, ensure_ascii=False), "utf-8")
            os.replace(tmp, self.file)
        except Exception as exc:  # pragma: no cover
            print("LocalStore flush failed:", exc, file=sys.stderr)

    # ---- versions (src/services/noteVersions.ts) ----
    def push_version(self, note: Note) -> Optional[NoteVersion]:
        key = f"versions:{note.id}"
        vs = self.get(key, [])
        if vs and vs[-1]["content_html"] == note.content_html and vs[-1]["title"] == note.title:
            return None
        v = NoteVersion(_now_id("ver"), note.id, note.title, note.content_html, time.time(), note.rev)
        self.set(key, (vs + [asdict(v)])[-60:])
        return v

    def list_versions(self, note_id: str) -> list[NoteVersion]:
        return [NoteVersion(**d) for d in reversed(self.get(f"versions:{note_id}", []))]

    # ---- comments (src/services/noteComments.ts) ----
    def list_comments(self, note_id: str) -> list[NoteComment]:
        return [NoteComment(**d) for d in reversed(self.get(f"comments:{note_id}", []))]

    def add_comment(self, note_id: str, quote_: str, text: str) -> NoteComment:
        c = NoteComment(_now_id("cmt"), note_id, quote_[:500], text[:2000], time.time())
        self.set(f"comments:{note_id}", self.get(f"comments:{note_id}", []) + [asdict(c)])
        return c

    def resolve_comment(self, note_id: str, cid: str, resolved: bool = True) -> None:
        items = self.get(f"comments:{note_id}", [])
        for d in items:
            if d["id"] == cid:
                d["resolved"] = resolved
        self.set(f"comments:{note_id}", items)


# ===========================================================================
# Markdown / wiki helpers  (src/utils/markdown.ts, htmlToMarkdown.ts, wikiLinks.ts)
# Qt ships a CommonMark/GitHub markdown engine; we use it and add wiki links.
# ===========================================================================
def markdown_to_html(md: str) -> str:
    doc = QTextDocument()
    doc.setMarkdown(md.replace("\r\n", "\n"))
    return doc.toHtml()


def html_to_markdown(html: str) -> str:
    doc = QTextDocument()
    doc.setHtml(html)
    return _doc_to_md(doc)


def _doc_to_md(doc: QTextDocument) -> str:
    md = doc.toMarkdown()

    def wiki(m):
        label, target = m.group(1), unquote(m.group(2))
        return f"[[{target}]]" if label == target else f"[[{target}|{label}]]"

    return re.sub(r"\[([^\]]*)\]\(wiki:([^)]*)\)", wiki, md).strip() + "\n"


def extract_wiki_targets(html: str) -> list[str]:
    out: dict[str, None] = {}
    for m in re.finditer(r'href="wiki:([^"]+)"', html):
        out[unquote(m.group(1)).strip()] = None
    plain = QTextDocument()
    plain.setHtml(html)
    for m in WIKI_RE.finditer(plain.toPlainText()):
        out[(m.group(1) or "").strip()] = None
    return [t for t in out if t]


def resolve_wiki_target(notes: list[Note], target: str) -> Optional[Note]:
    t = target.strip().lower()
    live = [n for n in notes if not n.trashed]
    return (next((n for n in live if n.id == target), None)
            or next((n for n in live if (n.title or "Untitled").lower() == t), None)
            or next((n for n in live if t in (n.title or "Untitled").lower()), None))


def backlinks_for(notes: list[Note], note: Note) -> list[Note]:
    me = {note.id.lower(), (note.title or "Untitled").lower()}
    return [n for n in notes if n.id != note.id and not n.trashed
            and any(t.lower() in me for t in extract_wiki_targets(n.content_html))]


def outgoing_links(notes: list[Note], note: Note):
    others = [n for n in notes if n.id != note.id]
    return [(t, resolve_wiki_target(others, t)) for t in extract_wiki_targets(note.content_html)]


def html_diff_rows(before_html: str, after_html: str) -> list[tuple[str, str]]:
    def txt(h):
        d = QTextDocument(); d.setHtml(h); return d.toPlainText().splitlines()
    rows = []
    for line in difflib.ndiff(txt(before_html), txt(after_html)):
        tag, text = line[:2], line[2:]
        if tag == "? ":
            continue
        rows.append(({"+ ": "add", "- ": "del"}.get(tag, "same"), text))
    return rows


# ===========================================================================
# Code highlighter (src/utils/highlight.ts) — pygments, per-line, optional
# ===========================================================================
class CodeHighlighter(QSyntaxHighlighter):
    _COLORS = [("Keyword", "#ff7b72"), ("Name.Function", "#d2a8ff"), ("Name.Class", "#ffa657"),
               ("Literal.String", "#79c0ff"), ("Literal.Number", "#79c0ff"), ("Comment", "#8b949e"),
               ("Operator", "#ff7b72"), ("Name.Builtin", "#ffa657")]

    def __init__(self, doc: QTextDocument):
        super().__init__(doc)
        self._lexers: dict[str, object] = {}
        self._fmts = []
        if _HAS_PYGMENTS:
            from pygments.token import string_to_tokentype
            for name, col in self._COLORS:
                f = QTextCharFormat(); f.setForeground(QColor(col))
                self._fmts.append((string_to_tokentype(name), f))

    def highlightBlock(self, text: str) -> None:
        if not _HAS_PYGMENTS or not text:
            return
        bf = self.currentBlock().blockFormat()
        if not bf.hasProperty(P_CODE_LANG):
            return
        lang = (bf.stringProperty(P_CODE_LANG) or "text").lower()
        lexer = self._lexers.get(lang)
        if lexer is None:
            try:
                lexer = get_lexer_by_name(lang)
            except Exception:
                lexer = False
            self._lexers[lang] = lexer
        if not lexer:
            return
        pos = 0
        for ttype, value in lex(text, lexer):
            for tt, fmt in self._fmts:
                if ttype in tt:
                    self.setFormat(pos, len(value), fmt)
                    break
            pos += len(value)


# ===========================================================================
# Media player for audio/video attachments
# ===========================================================================
class MediaDialog(QDialog):
    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(Path(path).name)
        self.resize(640, 420)
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
        from PySide6.QtMultimediaWidgets import QVideoWidget
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.video = QVideoWidget(self)
        self.player.setVideoOutput(self.video)
        self.player.setSource(QUrl.fromLocalFile(path))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.play = QPushButton("Play")
        self.play.clicked.connect(self._toggle)
        self.player.durationChanged.connect(lambda d: self.slider.setRange(0, d))
        self.player.positionChanged.connect(lambda p: (self.slider.blockSignals(True), self.slider.setValue(p),
                                                       self.slider.blockSignals(False)))
        self.slider.sliderMoved.connect(self.player.setPosition)
        row = QHBoxLayout(); row.addWidget(self.play); row.addWidget(self.slider)
        lay = QVBoxLayout(self); lay.addWidget(self.video, 1); lay.addLayout(row)
        self.player.play(); self.play.setText("Pause")

    def _toggle(self):
        from PySide6.QtMultimedia import QMediaPlayer
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause(); self.play.setText("Play")
        else:
            self.player.play(); self.play.setText("Pause")

    def done(self, r):
        self.player.stop()
        super().done(r)


# ===========================================================================
# RichTextEdit — the contentEditable surface
# ===========================================================================
SLASH_COMMANDS = [
    ("Text", "paragraph plain", "p"), ("Heading 1", "h1 title", "h1"), ("Heading 2", "h2", "h2"),
    ("Heading 3", "h3", "h3"), ("Bulleted list", "ul bullet", "ul"), ("Numbered list", "ol", "ol"),
    ("To-do list", "task check todo", "task"), ("Quote", "blockquote", "quote"),
    ("Code block", "pre code", "code"), ("Divider", "hr rule", "hr"), ("Table", "grid", "table"),
    ("Image", "picture photo", "image"), ("Attachment", "file audio video", "attach"),
]


class RichTextEdit(QTextEdit):
    wikiLinkClicked = Signal(str)
    mediaRequested = Signal(str)
    edited = Signal()

    def __init__(self, assets_dir: Optional[Path] = None, parent=None):
        super().__init__(parent)
        self.assets_dir = Path(assets_dir) if assets_dir else None
        self.max_image_width = 760
        self.setAcceptRichText(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setTabStopDistance(32)
        self.document().setDocumentMargin(8)
        self.setPlaceholderText("Type '/' for commands…")
        self._highlighter = CodeHighlighter(self.document())
        self._mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()
        self._slash = QListWidget(self.viewport())
        self._slash.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._slash.setObjectName("slashMenu")
        self._slash.hide()
        self._slash_items: list[tuple[str, str, str]] = []
        self._slash.itemClicked.connect(lambda it: self._apply_slash(it.data(Qt.ItemDataRole.UserRole)))
        self.textChanged.connect(self.edited)

    # ---------------- loading ----------------
    def load_html(self, html: str) -> None:
        self.setHtml(html or "<p></p>")
        self._register_data_images()
        self.document().clearUndoRedoStacks()
        self.document().setModified(False)

    def _register_data_images(self) -> None:
        doc = self.document()
        b = doc.begin()
        while b.isValid():
            it = b.begin()
            while not it.atEnd():
                cf = it.fragment().charFormat()
                if cf.isImageFormat():
                    name = cf.toImageFormat().name()
                    if name.startswith("data:image") and doc.resource(
                            QTextDocument.ResourceType.ImageResource, QUrl(name)) is None:
                        try:
                            img = QImage.fromData(base64.b64decode(name.split(",", 1)[1]))
                            if not img.isNull():
                                doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), img)
                        except Exception:
                            pass
                it += 1
            b = b.next()

    # ---------------- block commands ----------------
    @staticmethod
    def block_kind(block) -> str:
        bf = block.blockFormat()
        if bf.hasProperty(P_CODE_LANG):
            return "code"
        if bf.headingLevel():
            return f"h{bf.headingLevel()}"
        if bf.hasProperty(P_QUOTE):
            return "quote"
        lst = block.textList()
        if lst:
            if bf.marker() != QTextBlockFormat.MarkerType.NoMarker:
                return "task"
            return "ol" if lst.format().style() == QTextListFormat.Style.ListDecimal else "ul"
        return "p"

    def _selected_blocks(self):
        c = self.textCursor(); doc = self.document()
        b, end = doc.findBlock(c.selectionStart()), doc.findBlock(c.selectionEnd())
        out = []
        while b.isValid():
            out.append(b)
            if b == end:
                break
            b = b.next()
        return out

    def set_block(self, kind: str, lang: str = "text") -> None:
        if kind in ("ul", "ol", "task"):
            return self.set_list(kind)
        base = self.font().pointSizeF() if self.font().pointSizeF() > 0 else 11.0
        c = self.textCursor()
        c.beginEditBlock()
        for b in self._selected_blocks():
            bc = QTextCursor(b)
            if b.textList():
                b.textList().remove(b)
            bf, cf = QTextBlockFormat(), QTextCharFormat()
            bf.setAlignment(b.blockFormat().alignment())
            cf.setFontPointSize(base); cf.setFontWeight(QFont.Weight.Normal); cf.setFontItalic(False)
            cf.setFontFamilies([self.font().family()])
            if kind in ("h1", "h2", "h3"):
                n = int(kind[1])
                bf.setHeadingLevel(n); bf.setTopMargin(10); bf.setBottomMargin(4)
                cf.setFontPointSize(base * HEAD_SCALE[n]); cf.setFontWeight(QFont.Weight.Bold)
            elif kind == "quote":
                bf.setLeftMargin(20); bf.setTopMargin(4); bf.setBottomMargin(4)
                bf.setBackground(QColor(128, 128, 128, 30)); cf.setFontItalic(True)
                try:
                    bf.setProperty(P_QUOTE, 1)
                except Exception:
                    pass
            elif kind == "code":
                bf.setProperty(P_CODE_LANG, lang or "text")
                bf.setNonBreakableLines(True); bf.setBackground(QColor(128, 128, 128, 40))
                bf.setLeftMargin(8); bf.setRightMargin(8)
                cf.setFontFamilies([self._mono]); cf.setFontPointSize(base * 0.92)
            bc.setBlockFormat(bf)
            bc.setBlockCharFormat(cf)
            sel = QTextCursor(b)
            sel.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            sel.mergeCharFormat(cf)
        c.endEditBlock()

    def set_list(self, kind: str, toggle: bool = True, checked: bool = False) -> None:
        style = QTextListFormat.Style.ListDecimal if kind == "ol" else QTextListFormat.Style.ListDisc
        marker = (QTextBlockFormat.MarkerType.Checked if checked else QTextBlockFormat.MarkerType.Unchecked)
        none = QTextBlockFormat.MarkerType.NoMarker
        blocks = self._selected_blocks()
        c = self.textCursor()
        c.beginEditBlock()
        if toggle and self.block_kind(blocks[0]) == kind:
            for b in blocks:
                if b.textList():
                    b.textList().remove(b)
                bc = QTextCursor(b); bf = bc.blockFormat()
                bf.setIndent(0); bf.setMarker(none); bc.setBlockFormat(bf)
        else:
            fmt = QTextListFormat(); fmt.setStyle(style)
            lst = QTextCursor(blocks[0]).createList(fmt)
            for b in blocks[1:]:
                lst.add(b)
            for b in blocks:
                bc = QTextCursor(b); bf = bc.blockFormat()
                bf.setMarker(marker if kind == "task" else none)
                bc.setBlockFormat(bf)
        c.endEditBlock()

    def insert_divider(self) -> None:
        c = self.textCursor()
        c.insertHtml("<hr>")
        if c.atEnd():
            c.insertBlock()
        self.setTextCursor(c)

    def insert_table(self) -> None:
        rows, ok = QInputDialog.getInt(self, "Table", "Rows:", 3, 1, 50)
        if not ok:
            return
        cols, ok = QInputDialog.getInt(self, "Table", "Columns:", 3, 1, 12)
        if not ok:
            return
        tf = QTextTableFormat()
        tf.setBorder(1); tf.setCellPadding(5); tf.setCellSpacing(0)
        tf.setWidth(QTextLength(QTextLength.Type.PercentageLength, 100))
        self.textCursor().insertTable(rows, cols, tf)

    # ---------------- inline commands ----------------
    def toggle_inline(self, what: str) -> None:
        cur = self.currentCharFormat(); new = QTextCharFormat()
        if what == "bold":
            new.setFontWeight(QFont.Weight.Normal if cur.fontWeight() >= 600 else QFont.Weight.Bold)
        elif what == "italic":
            new.setFontItalic(not cur.fontItalic())
        elif what == "underline":
            new.setFontUnderline(not cur.fontUnderline())
        elif what == "strike":
            new.setFontStrikeOut(not cur.fontStrikeOut())
        elif what == "code":
            on = cur.intProperty(UP_INLINE_CODE) == 1
            new.setProperty(UP_INLINE_CODE, 0 if on else 1)
            new.setFontFamilies([self.font().family() if on else self._mono])
            new.setBackground(QBrush(Qt.BrushStyle.NoBrush) if on else QBrush(QColor(128, 128, 128, 60)))
        elif what == "highlight":
            on = cur.intProperty(UP_HIGHLIGHT) == 1
            new.setProperty(UP_HIGHLIGHT, 0 if on else 1)
            new.setBackground(QBrush(Qt.BrushStyle.NoBrush) if on else QBrush(QColor(255, 220, 0, 110)))
        self.mergeCurrentCharFormat(new)
        self.setFocus()

    def pick_color(self) -> None:
        col = QColorDialog.getColor(self.textColor(), self, "Text colour")
        if col.isValid():
            f = QTextCharFormat(); f.setForeground(col); self.mergeCurrentCharFormat(f)
        self.setFocus()

    def add_link(self, url: Optional[str] = None) -> None:
        if url is None:
            url, ok = QInputDialog.getText(self, "Link", "Enter URL:")
            if not ok or not url.strip():
                return
        url = url.strip()
        if not re.match(r"^(https?://|mailto:)", url, re.I):
            url = "https://" + url
        f = QTextCharFormat()
        f.setAnchor(True); f.setAnchorHref(url); f.setForeground(QColor("#3b82f6")); f.setFontUnderline(True)
        c = self.textCursor()
        if c.hasSelection():
            c.mergeCharFormat(f)
        else:
            c.insertText(url, f)
        self.setFocus()

    def clear_formatting(self) -> None:
        c = self.textCursor()
        if not c.hasSelection():
            return
        f = QTextCharFormat()
        f.setFontWeight(QFont.Weight.Normal); f.setFontItalic(False); f.setFontUnderline(False)
        f.setFontStrikeOut(False); f.setAnchor(False); f.setAnchorHref("")
        f.setForeground(self.palette().color(QPalette.ColorRole.Text))
        f.setBackground(QBrush(Qt.BrushStyle.NoBrush)); f.setFontFamilies([self.font().family()])
        c.mergeCharFormat(f)

    # ---------------- multimodal ----------------
    def insert_image(self, img: QImage) -> None:
        if img.isNull():
            return
        if img.width() > 1600:
            img = img.scaledToWidth(1600, Qt.TransformationMode.SmoothTransformation)
        buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly); img.save(buf, "PNG")
        uri = "data:image/png;base64," + bytes(buf.data().toBase64()).decode()
        self.document().addResource(QTextDocument.ResourceType.ImageResource, QUrl(uri), img)
        w = min(img.width(), self.max_image_width)
        f = QTextImageFormat(); f.setName(uri); f.setWidth(w); f.setHeight(img.height() * w / img.width())
        self.textCursor().insertImage(f)

    def insert_image_file(self, path: str) -> None:
        self.insert_image(QImage(path))

    def pick_image(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Insert image", "", "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)")
        for p in paths:
            self.insert_image_file(p)

    def attach_file(self, path: str) -> None:
        p = Path(path)
        dest = p
        if self.assets_dir:
            self.assets_dir.mkdir(parents=True, exist_ok=True)
            dest = self.assets_dir / f"{uuid.uuid4().hex[:8]}-{p.name}"
            shutil.copy2(p, dest)
        f = QTextCharFormat()
        f.setAnchor(True); f.setAnchorHref(QUrl.fromLocalFile(str(dest)).toString())
        f.setForeground(QColor("#3b82f6")); f.setFontUnderline(True)
        c = self.textCursor(); c.insertText("📎 " + p.name, f)
        c.insertText(" ", QTextCharFormat())

    def pick_attachment(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Attach files")
        for p in paths:
            self.attach_file(p)

    def insert_markdown(self, text: str) -> None:
        tmp = QTextDocument(); tmp.setMarkdown(text)
        self.textCursor().insertFragment(QTextDocumentFragment(tmp))

    def canInsertFromMimeData(self, s: QMimeData) -> bool:
        return s.hasImage() or s.hasUrls() or super().canInsertFromMimeData(s)

    def insertFromMimeData(self, s: QMimeData) -> None:
        if s.hasImage():
            img = s.imageData()
            if isinstance(img, QPixmap):
                img = img.toImage()
            if isinstance(img, QImage):
                return self.insert_image(img)
        if s.hasUrls():
            handled = False
            for u in s.urls():
                if u.isLocalFile():
                    ext = Path(u.toLocalFile()).suffix.lower()
                    (self.insert_image_file if ext in IMAGE_EXT else self.attach_file)(u.toLocalFile())
                    handled = True
                else:
                    self.add_link(u.toString()); handled = True
            if handled:
                return
        if s.hasText() and not s.hasHtml() and looks_like_markdown(s.text()):
            return self.insert_markdown(s.text())
        super().insertFromMimeData(s)
        self._register_data_images()

    # ---------------- slash menu ----------------
    def _detect_slash(self) -> None:
        c = self.textCursor(); blk = c.block()
        txt = blk.text().replace("\u00a0", " ")
        if c.hasSelection() or self.block_kind(blk) == "code" or not re.fullmatch(r"/[\w-]*", txt):
            return self._close_slash()
        q = txt[1:].lower()
        self._slash_items = [s for s in SLASH_COMMANDS if not q or q in s[0].lower() or q in s[1]]
        if not self._slash_items:
            return self._close_slash()
        self._slash.clear()
        for label, _kw, cmd in self._slash_items:
            it = QListWidgetItem(label); it.setData(Qt.ItemDataRole.UserRole, cmd); self._slash.addItem(it)
        self._slash.setCurrentRow(0)
        r = self.cursorRect()
        self._slash.setFixedSize(200, min(len(self._slash_items), 8) * 26 + 6)
        self._slash.move(r.left(), r.bottom() + 4)
        self._slash.show(); self._slash.raise_()

    def _close_slash(self) -> None:
        self._slash.hide()

    def _apply_slash(self, cmd: str) -> None:
        c = self.textCursor()
        c.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        c.removeSelectedText(); self.setTextCursor(c); self._close_slash()
        {"hr": self.insert_divider, "table": self.insert_table, "image": self.pick_image,
         "attach": self.pick_attachment}.get(cmd, lambda: self.set_block(cmd))()
        self.setFocus()

    # ---------------- keyboard rules ----------------
    def _clear_block_text(self) -> None:
        c = self.textCursor()
        c.movePosition(QTextCursor.MoveOperation.StartOfBlock, QTextCursor.MoveMode.KeepAnchor)
        c.removeSelectedText(); self.setTextCursor(c)

    def _space_rule(self) -> bool:
        c = self.textCursor()
        if c.hasSelection() or not c.atBlockEnd() or self.block_kind(c.block()) == "code":
            return False
        t = c.block().text()
        kind = None
        if re.fullmatch(r"#{1,3}", t): kind = f"h{len(t)}"
        elif t in ("-", "*", "+"): kind = "ul"
        elif re.fullmatch(r"\d+[.)]", t): kind = "ol"
        elif t == ">": kind = "quote"
        elif t in ("[]", "[ ]", "[x]", "[X]"): kind = "task"
        if not kind:
            return False
        c.beginEditBlock(); self._clear_block_text()
        if kind in ("ul", "ol", "task"):
            self.set_list(kind, toggle=False, checked=t.lower() == "[x]")
        else:
            self.set_block(kind)
        c.endEditBlock()
        return True

    def _enter_rule(self) -> bool:
        c = self.textCursor()
        if c.hasSelection():
            return False
        t = c.block().text().strip(); kind = self.block_kind(c.block())
        m = re.fullmatch(r"```([\w+-]*)", t)
        if m and kind != "code":
            self._clear_block_text(); self.set_block("code", m.group(1) or "text"); return True
        if re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", t) and kind == "p":
            self._clear_block_text(); self.insert_divider(); return True
        if not t and kind in ("code", "quote"):  # empty line exits code / quote
            self.set_block("p"); return True
        return False

    def keyPressEvent(self, e) -> None:
        k = e.key()
        if self._slash.isVisible():
            n = self._slash.count()
            if k == Qt.Key.Key_Down: self._slash.setCurrentRow((self._slash.currentRow() + 1) % n); return
            if k == Qt.Key.Key_Up: self._slash.setCurrentRow((self._slash.currentRow() - 1) % n); return
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab):
                self._apply_slash(self._slash.currentItem().data(Qt.ItemDataRole.UserRole)); return
            if k == Qt.Key.Key_Escape: self._close_slash(); return
        mods = e.modifiers()
        plain = not (mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier))
        if plain and k == Qt.Key.Key_Space and self._space_rule():
            return
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (mods & Qt.KeyboardModifier.ShiftModifier):
            if self._enter_rule():
                return
            prev = self.block_kind(self.textCursor().block())
            super().keyPressEvent(e)
            if prev in ("h1", "h2", "h3"):
                self.set_block("p")
            self._detect_slash(); return
        super().keyPressEvent(e)
        self._detect_slash()

    # ---------------- mouse / links / focus ----------------
    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            pos = e.position().toPoint()
            blk = self.cursorForPosition(pos).block()
            if blk.blockFormat().marker() != QTextBlockFormat.MarkerType.NoMarker:
                left = self.cursorRect(QTextCursor(blk)).left()
                if left - 38 <= pos.x() < left:
                    c = QTextCursor(blk); bf = c.blockFormat()
                    chk = bf.marker() == QTextBlockFormat.MarkerType.Checked
                    bf.setMarker(QTextBlockFormat.MarkerType.Unchecked if chk else QTextBlockFormat.MarkerType.Checked)
                    c.setBlockFormat(bf); e.accept(); return
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e) -> None:
        super().mouseReleaseEvent(e)
        if e.button() != Qt.MouseButton.LeftButton or self.textCursor().hasSelection():
            return
        href = self.anchorAt(e.position().toPoint())
        if not href:
            return
        ctrl = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if href.startswith("wiki:"):
            self.wikiLinkClicked.emit(unquote(href[5:]))
        elif href.startswith("file:"):
            path = QUrl(href).toLocalFile()
            if Path(path).suffix.lower() in MEDIA_EXT:
                self.mediaRequested.emit(path)
            else:
                QDesktopServices.openUrl(QUrl(href))
        elif ctrl:
            QDesktopServices.openUrl(QUrl(href))

    def focusOutEvent(self, e) -> None:
        self._close_slash()
        self.linkify_wiki()
        super().focusOutEvent(e)

    def linkify_wiki(self) -> None:
        """[[target]] / [[target|label]] -> anchor 'wiki:target' (persisted in HTML)."""
        doc = self.document()
        rx = QRegularExpression(r"\[\[([^\]|]{1,120})(?:\|([^\]]{1,120}))?\]\]")
        cur = QTextCursor(doc)
        edits = []
        while True:
            cur = doc.find(rx, cur)
            if cur.isNull():
                break
            if cur.charFormat().isAnchor() or self.block_kind(cur.block()) == "code":
                continue
            m = rx.match(cur.selectedText())
            edits.append((cur.selectionStart(), cur.selectionEnd(), m.captured(1).strip(),
                          (m.captured(2) or m.captured(1)).strip()))
        if not edits:
            return
        c = QTextCursor(doc); c.beginEditBlock()
        for s, e, target, label in reversed(edits):
            c.setPosition(s); c.setPosition(e, QTextCursor.MoveMode.KeepAnchor)
            f = QTextCharFormat()
            f.setAnchor(True); f.setAnchorHref("wiki:" + quote(target)); f.setForeground(QColor("#8b5cf6"))
            f.setFontUnderline(True)
            c.insertText(label, f)
        c.endEditBlock()

    # ---------------- context menu: image resize ----------------
    def _image_cursor(self, pos: QPoint) -> Optional[QTextCursor]:
        base = self.cursorForPosition(pos)
        for mv in (QTextCursor.MoveOperation.Right, QTextCursor.MoveOperation.Left):
            c = QTextCursor(base)
            c.movePosition(mv, QTextCursor.MoveMode.KeepAnchor)
            if c.hasSelection() and c.charFormat().isImageFormat():
                return c
        return None

    def contextMenuEvent(self, e) -> None:
        menu = self.createStandardContextMenu()
        ic = self._image_cursor(e.pos())
        if ic:
            fmt = ic.charFormat().toImageFormat()
            ratio = (fmt.height() / fmt.width()) if fmt.width() else 1
            menu.addSeparator()
            sub = menu.addMenu("Image size")
            for pct in (25, 50, 75, 100):
                sub.addAction(f"{pct}%", lambda p=pct: self._resize_image(ic, p, ratio))
            sub.addAction("Custom width…", lambda: self._resize_custom(ic, ratio))
            menu.addAction("Remove image", ic.removeSelectedText)
        menu.exec(e.globalPos())

    def _resize_image(self, c: QTextCursor, pct: int, ratio: float) -> None:
        w = self.max_image_width * pct / 100
        f = QTextImageFormat(c.charFormat().toImageFormat()); f.setWidth(w); f.setHeight(w * ratio)
        c.setCharFormat(f)

    def _resize_custom(self, c: QTextCursor, ratio: float) -> None:
        w, ok = QInputDialog.getInt(self, "Image width", "Pixels:", 400, 16, 4000)
        if ok:
            f = QTextImageFormat(c.charFormat().toImageFormat()); f.setWidth(w); f.setHeight(w * ratio)
            c.setCharFormat(f)


# ===========================================================================
# Styling
# ===========================================================================
def build_stylesheet(dark: bool) -> str:
    bg, fg, mut, line, hov, acc = (("#191919", "#e8e8e8", "#9a9a9a", "#2e2e2e", "#2a2a2a", "#4f8cff") if dark
                                   else ("#ffffff", "#1f1f1f", "#777777", "#e4e4e4", "#f0f0f0", "#2563eb"))
    return f"""
    QWidget#manasRoot, QWidget#manasRoot QTextEdit, QWidget#manasRoot QLineEdit#editorTitle {{ background:{bg}; color:{fg}; }}
    QWidget#manasRoot QTextEdit {{ selection-background-color:{acc}; }}
    QLineEdit#editorTitle {{ border:none; font-size:30px; font-weight:700; padding:8px 12px; }}
    QWidget#topbar {{ background:{bg}; border-bottom:1px solid {line}; }}
    QToolButton {{ border:none; border-radius:5px; padding:4px 7px; color:{fg}; min-width:18px; }}
    QToolButton:hover, QToolButton:checked {{ background:{hov}; }}
    QToolButton::menu-indicator {{ image:none; }}
    QComboBox {{ border:1px solid {line}; border-radius:5px; padding:3px 8px; background:{bg}; color:{fg}; }}
    QFrame#sep {{ background:{line}; max-width:1px; min-width:1px; margin:4px 3px; }}
    QFrame#sepV {{ background:{line}; max-width:1px; min-width:1px; margin:2px 4px; }}
    QWidget#manasRoot {{ border: none; }}
    QWidget#manasRoot QTextEdit {{ border: none; }}
    QListWidget#slashMenu {{ background:{bg}; color:{fg}; border:1px solid {line}; border-radius:8px; padding:3px; }}
    QListWidget#slashMenu::item {{ padding:4px 8px; border-radius:5px; }}
    QListWidget#slashMenu::item:selected {{ background:{acc}; color:white; }}
    QListWidget, QTextBrowser, QTabWidget::pane {{ background:{bg}; color:{fg}; border:1px solid {line}; }}
    QListWidget::item:selected {{ background:{acc}; color:white; }}
    QTabBar::tab {{ padding:5px 12px; color:{mut}; }} QTabBar::tab:selected {{ color:{fg}; border-bottom:2px solid {acc}; }}
    QPushButton {{ border:1px solid {line}; border-radius:6px; padding:4px 10px; background:{bg}; color:{fg}; }}
    QPushButton:hover {{ background:{hov}; }}
    QLineEdit {{ border:1px solid {line}; border-radius:6px; padding:4px 8px; background:{bg}; color:{fg}; }}
    QMenu {{ background:{bg}; color:{fg}; border:1px solid {line}; }} QMenu::item:selected {{ background:{acc}; color:white; }}
    QSplitter::handle {{ background:{line}; }}
    """


# ===========================================================================
# ManasEditor — toolbar + title + body + side panels  (Editor.tsx / Toolbar.tsx)
# ===========================================================================
class ManasEditor(QWidget):
    titleChanged = Signal(str)
    contentChanged = Signal(str)
    openDiscussion = Signal()
    toggleNotes = Signal()
    noteSelected = Signal(str)
    openTask = Signal(str)
    importNotes = Signal(list)   # [{"title":..., "content_html":...}]
    heartbeat = Signal(str)      # note id every 2 s while open (hook for presence)

    def __init__(self, store: Optional[LocalStore] = None, parent=None, dark: bool = False):
        super().__init__(parent)
        self.setObjectName("manasRoot")
        self.store = store or LocalStore()
        self.note: Optional[Note] = None
        self.all_notes: list[Note] = []
        self.tasks_provider: Optional[Callable[[str], list[tuple[str, str, bool]]]] = None
        self.dark = dark
        self._loading = False

        self.editor = RichTextEdit(self.store.assets)
        self.editor.wikiLinkClicked.connect(self._open_wiki)
        self.editor.mediaRequested.connect(self._play_media)
        self.editor.edited.connect(self._on_edited)
        self.editor.cursorPositionChanged.connect(self._sync_toolbar)

        self._save_timer = QTimer(self); self._save_timer.setSingleShot(True); self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._commit)
        self._beat = QTimer(self); self._beat.setInterval(2000)
        self._beat.timeout.connect(lambda: self.note and self.heartbeat.emit(self.note.id))
        self._beat.start()

        # ---- top bar: two rows of glyph tools (Rama shell style) ----
        self.topbar = QWidget(); self.topbar.setObjectName("topbar")
        top = QVBoxLayout(self.topbar)
        top.setContentsMargins(10, 4, 10, 4); top.setSpacing(2)
        row1 = QHBoxLayout(); row1.setSpacing(2)
        row2 = QHBoxLayout(); row2.setSpacing(2)
        row1.addWidget(self._btn("☰", "Toggle pages", self.toggleNotes.emit))
        row1.addWidget(self._sep_v())
        self._build_toolbar(row1, row2)
        row1.addStretch(1)
        more = QToolButton(); more.setText("⋯"); more.setToolTip("More options")
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup); more.setMenu(self._build_more_menu())
        row1.addWidget(more)
        top.addLayout(row1); top.addLayout(row2)

        # ---- find bar ----
        self.find_bar = QLineEdit(); self.find_bar.setPlaceholderText("Find… (Enter = next, Esc = close)")
        self.find_bar.hide()
        self.find_bar.returnPressed.connect(self._find_next)

        # ---- centre column ----
        self.title = QLineEdit(); self.title.setObjectName("editorTitle"); self.title.setMaxLength(255)
        self.title.setPlaceholderText("New Page"); self.title.textEdited.connect(self._on_title)
        col = QWidget(); cl = QVBoxLayout(col); cl.setContentsMargins(0, 12, 0, 0)
        cl.addWidget(self.title); cl.addWidget(self.editor, 1)
        col.setMaximumWidth(900)
        wrap = QWidget(); wl = QHBoxLayout(wrap); wl.setContentsMargins(0, 0, 0, 0)
        wl.addStretch(1); wl.addWidget(col, 100); wl.addStretch(1)

        self.panel = self._build_panel(); self.panel.hide()
        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.addWidget(wrap); self.split.addWidget(self.panel)
        self.split.setStretchFactor(0, 1)
        self.split.setCollapsible(0, False)

        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(0)
        lay.addWidget(self.topbar); lay.addWidget(self.find_bar); lay.addWidget(self.split, 1)

        self._shortcut("Ctrl+K", self.editor.add_link); self._shortcut("Ctrl+E", lambda: self.editor.toggle_inline("code"))
        self._shortcut("Ctrl+Shift+X", lambda: self.editor.toggle_inline("strike"))
        self._shortcut("Ctrl+Shift+H", lambda: self.editor.toggle_inline("highlight"))
        self._shortcut("Ctrl+F", self._show_find)
        QShortcut(QKeySequence("Esc"), self.find_bar, activated=self.find_bar.hide,
                  context=Qt.ShortcutContext.WidgetShortcut)
        self.set_dark(dark)

    # ---------------- construction helpers ----------------
    def _shortcut(self, seq, fn):
        QShortcut(QKeySequence(seq), self.editor, activated=fn, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def _btn(self, text, tip, slot, checkable=False, font: Optional[QFont] = None) -> QToolButton:
        b = QToolButton(); b.setText(text); b.setToolTip(tip); b.setCheckable(checkable)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if font: b.setFont(font)
        b.clicked.connect(lambda *_: slot())
        return b

    def _sep(self) -> QFrame:
        s = QFrame(); s.setObjectName("sep"); return s

    def _sep_v(self) -> QFrame:
        s = QFrame(); s.setObjectName("sepV"); return s

    def _build_toolbar(self, tb: QHBoxLayout, tb2: QHBoxLayout) -> None:
        ed = self.editor
        # row 1: block type + text formatting + alignment + history
        self.block_combo = QComboBox(); self.block_combo.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._block_items = [("Text", "p"), ("Heading 1", "h1"), ("Heading 2", "h2"), ("Heading 3", "h3"),
                             ("Quote", "quote"), ("Code block", "code"), ("Bulleted list", "ul"),
                             ("Numbered list", "ol"), ("To-do list", "task")]
        for label, kind in self._block_items:
            self.block_combo.addItem(label, kind)
        self.block_combo.activated.connect(lambda i: (ed.set_block(self.block_combo.itemData(i)), ed.setFocus()))
        tb.addWidget(self.block_combo)
        tb.addWidget(self._sep_v())

        def f(**kw):
            fn = QFont(); fn.setBold(kw.get("b", False)); fn.setItalic(kw.get("i", False))
            fn.setUnderline(kw.get("u", False)); fn.setStrikeOut(kw.get("s", False)); return fn
        self.fmt_btns = {
            "bold": self._btn("B", "Bold (Ctrl+B)", lambda: ed.toggle_inline("bold"), True, f(b=True)),
            "italic": self._btn("I", "Italic (Ctrl+I)", lambda: ed.toggle_inline("italic"), True, f(i=True)),
            "underline": self._btn("U", "Underline (Ctrl+U)", lambda: ed.toggle_inline("underline"), True, f(u=True)),
            "strike": self._btn("S", "Strikethrough (Ctrl+Shift+X)", lambda: ed.toggle_inline("strike"), True, f(s=True)),
        }
        for b in self.fmt_btns.values(): tb.addWidget(b)
        tb.addWidget(self._sep_v())
        tb.addWidget(self._btn("</>", "Inline code (Ctrl+E)", lambda: ed.toggle_inline("code")))
        tb.addWidget(self._btn("🖍", "Highlight (Ctrl+Shift+H)", lambda: ed.toggle_inline("highlight")))
        tb.addWidget(self._btn("A", "Text colour", ed.pick_color))
        tb.addWidget(self._btn("🔗", "Link (Ctrl+K)", ed.add_link))
        tb.addWidget(self._btn("✕", "Clear formatting", ed.clear_formatting))
        tb.addWidget(self._sep_v())
        for text, tip, al in (("⇤", "Align left", Qt.AlignmentFlag.AlignLeft), ("↔", "Center", Qt.AlignmentFlag.AlignHCenter),
                              ("⇥", "Align right", Qt.AlignmentFlag.AlignRight)):
            tb.addWidget(self._btn(text, tip, lambda a=al: ed.setAlignment(a)))
        tb.addWidget(self._sep_v())
        tb.addWidget(self._btn("↶", "Undo", ed.undo)); tb.addWidget(self._btn("↷", "Redo", ed.redo))

        # row 2: insert media/structure + discussion
        tb2.addWidget(self._btn("🖼", "Insert image", ed.pick_image))
        tb2.addWidget(self._btn("▦", "Insert table", ed.insert_table))
        tb2.addWidget(self._btn("📎", "Attach file / audio / video", ed.pick_attachment))
        tb2.addWidget(self._btn("―", "Divider", ed.insert_divider))
        tb2.addWidget(self._sep_v())
        tb2.addWidget(self._btn("💬", "Discussion", self.openDiscussion.emit))
        tb2.addStretch(1)

    def _build_more_menu(self) -> QMenu:
        m = QMenu(self)
        m.addAction("Export Markdown…", self.export_markdown)
        m.addAction("Export HTML…", self.export_html)
        m.addAction("Export PDF…", self.export_pdf)
        m.addSeparator()
        m.addAction("Import .md files…", lambda: self._import_md(False))
        m.addAction("Import .md folder…", lambda: self._import_md(True))
        m.addSeparator()
        m.addAction("Share (copy link)", self.share_note)
        m.addAction("Find…", self._show_find)
        m.addSeparator()
        m.addAction("History", lambda: self.show_panel(0))
        m.addAction("Comments", lambda: self.show_panel(1))
        m.addAction("Links", lambda: self.show_panel(2))
        m.addSeparator()
        m.addAction("Toggle dark mode", lambda: self.set_dark(not self.dark))
        return m

    def _build_panel(self) -> QTabWidget:
        tabs = QTabWidget(); tabs.setMinimumWidth(280)
        # history
        h = QWidget(); hl = QVBoxLayout(h)
        self.hist_list = QListWidget(); self.hist_diff = QTextBrowser()
        self.hist_list.currentItemChanged.connect(self._show_diff)
        rb = QPushButton("Restore selected version"); rb.clicked.connect(self._restore_selected)
        hl.addWidget(self.hist_list, 2); hl.addWidget(QLabel("Diff vs current")); hl.addWidget(self.hist_diff, 3); hl.addWidget(rb)
        # comments
        c = QWidget(); cl = QVBoxLayout(c)
        self.cmt_list = QListWidget()
        add = QPushButton("Comment on selection"); add.clicked.connect(self.add_comment)
        res = QPushButton("Resolve / reopen"); res.clicked.connect(self._toggle_comment)
        cl.addWidget(self.cmt_list, 1); cl.addWidget(add); cl.addWidget(res)
        # links
        l = QWidget(); ll = QVBoxLayout(l)
        self.link_list = QListWidget(); self.link_list.itemActivated.connect(self._link_activated)
        self.link_list.itemClicked.connect(self._link_activated)
        ll.addWidget(self.link_list)
        for w, name in ((h, "History"), (c, "Comments"), (l, "Links")):
            tabs.addTab(w, name)
        tabs.currentChanged.connect(lambda _: self.refresh_panels())
        close = QToolButton(); close.setText("✕"); close.clicked.connect(self.panel.hide if hasattr(self, "panel") else (lambda: None))
        close.clicked.connect(lambda: tabs.hide()); tabs.setCornerWidget(close)
        return tabs

    # ---------------- public API ----------------
    def set_all_notes(self, notes: list[Note]) -> None:
        self.all_notes = notes
        if self.panel.isVisible():
            self.refresh_panels()

    def set_dark(self, dark: bool) -> None:
        self.dark = dark
        self.setStyleSheet(build_stylesheet(dark))

    def set_note(self, note: Note) -> None:
        self._commit()  # flush previous note
        self.note = note
        self._loading = True
        self.title.setText(note.title)
        self.editor.load_html(note.content_html)
        self.editor.linkify_wiki()
        self.editor.document().clearUndoRedoStacks()
        self._loading = False
        self.refresh_panels()

    def show_panel(self, idx: int) -> None:
        self.panel.setCurrentIndex(idx); self.panel.show(); self.panel.setVisible(True)
        self.split.setSizes([self.width() - 320, 320])
        self.refresh_panels()

    # ---------------- change flow ----------------
    def _on_title(self, text: str) -> None:
        if not self.note or self._loading:
            return
        self.note.title = text; self.note.updated_at = time.time()
        self.titleChanged.emit(text)
        self.store.push_version(self.note)

    def _on_edited(self) -> None:
        if self._loading or not self.note:
            return
        self._save_timer.start()

    def _commit(self) -> None:
        self._save_timer.stop()
        if not self.note or self._loading or not self.editor.document().isModified():
            return
        self.editor.document().setModified(False)
        html = self.editor.toHtml()
        if html == self.note.content_html:
            return
        self.note.content_html = html; self.note.rev += 1; self.note.updated_at = time.time()
        self.store.push_version(self.note)
        self.contentChanged.emit(html)
        if self.panel.isVisible():
            self.refresh_panels()

    def _sync_toolbar(self) -> None:
        f = self.editor.currentCharFormat()
        for key, on in (("bold", f.fontWeight() >= 600), ("italic", f.fontItalic()),
                        ("underline", f.fontUnderline()), ("strike", f.fontStrikeOut())):
            self.fmt_btns[key].setChecked(bool(on))
        kind = self.editor.block_kind(self.editor.textCursor().block())
        for i, (_, k) in enumerate(self._block_items):
            if k == kind:
                self.block_combo.blockSignals(True); self.block_combo.setCurrentIndex(i)
                self.block_combo.blockSignals(False); break

    # ---------------- panels ----------------
    def refresh_panels(self) -> None:
        if not self.note or not self.panel.isVisible():
            return
        i = self.panel.currentIndex()
        if i == 0:
            self.hist_list.blockSignals(True); self.hist_list.clear()
            for v in self.store.list_versions(self.note.id)[:30]:
                it = QListWidgetItem(f"{time.strftime('%b %d %H:%M:%S', time.localtime(v.ts))}  ·  {v.title or 'Untitled'}"
                                     f"  ·  {len(v.content_html)} chars  ·  rev {v.rev}")
                it.setData(Qt.ItemDataRole.UserRole, v); self.hist_list.addItem(it)
            self.hist_list.blockSignals(False)
            if not self.hist_list.count():
                self.hist_diff.setPlainText("No versions yet — edits are snapshotted automatically.")
        elif i == 1:
            self.cmt_list.clear()
            for c in self.store.list_comments(self.note.id):
                it = QListWidgetItem(("✓ " if c.resolved else "") + (f"“{c.quote[:80]}” — " if c.quote else "") + c.text)
                it.setData(Qt.ItemDataRole.UserRole, c.id)
                if c.resolved:
                    it.setForeground(QColor("#888"))
                self.cmt_list.addItem(it)
            if not self.cmt_list.count():
                self.cmt_list.addItem("Select text and add a comment to anchor feedback.")
        else:
            self.link_list.clear()
            def header(t):
                it = QListWidgetItem(t); fnt = it.font(); fnt.setBold(True); it.setFont(fnt)
                it.setFlags(Qt.ItemFlag.NoItemFlags); self.link_list.addItem(it)
            def entry(text, kind, ident):
                it = QListWidgetItem(text); it.setData(Qt.ItemDataRole.UserRole, (kind, ident)); self.link_list.addItem(it)
            header("Outgoing")
            out = outgoing_links(self.all_notes, self.note)
            for t, n in out:
                entry(f"[[{t}]]  →  {n.title or 'Untitled' if n else 'not found'}", "note", n.id if n else "")
            if not out: self.link_list.addItem("No [[wiki links]] yet — type [[ to link notes.")
            header("Backlinks")
            bl = backlinks_for(self.all_notes, self.note)
            for n in bl: entry(n.title or "Untitled", "note", n.id)
            if not bl: self.link_list.addItem("No notes link here yet.")
            tasks = self.tasks_provider(self.note.id) if self.tasks_provider else []
            if tasks:
                header("Tasks from this note")
                for tid, title, done in tasks: entry(("✓ " if done else "") + title, "task", tid)

    def _show_diff(self, cur, _prev=None) -> None:
        if not cur or not self.note:
            return
        v: NoteVersion = cur.data(Qt.ItemDataRole.UserRole)
        colors = {"add": "#1f883d", "del": "#cf222e", "same": ""}
        rows = "".join(f'<div style="color:{colors[t]}">{"+ " if t=="add" else "- " if t=="del" else "  "}'
                       f'{_html.escape(x)}</div>' for t, x in html_diff_rows(v.content_html, self.editor.toHtml()))
        self.hist_diff.setHtml(rows or "<i>No differences</i>")

    def _restore_selected(self) -> None:
        it = self.hist_list.currentItem()
        if not it or not self.note:
            return
        v: NoteVersion = it.data(Qt.ItemDataRole.UserRole)
        self.title.setText(v.title); self.note.title = v.title; self.titleChanged.emit(v.title)
        self.editor.load_html(v.content_html); self.editor.document().setModified(True); self._commit()
        self.refresh_panels()

    def add_comment(self) -> None:
        if not self.note:
            return
        quote_ = self.editor.textCursor().selectedText().strip()
        text, ok = QInputDialog.getText(self, "Comment", f"Comment on “{quote_[:80]}”" if quote_ else "Comment on this note")
        if ok and text.strip():
            self.store.add_comment(self.note.id, quote_ or "note", text.strip())
            self.show_panel(1)

    def _toggle_comment(self) -> None:
        it = self.cmt_list.currentItem()
        if it and self.note and it.data(Qt.ItemDataRole.UserRole):
            cid = it.data(Qt.ItemDataRole.UserRole)
            cur = next(c for c in self.store.list_comments(self.note.id) if c.id == cid)
            self.store.resolve_comment(self.note.id, cid, not cur.resolved); self.refresh_panels()

    def _link_activated(self, it) -> None:
        data = it.data(Qt.ItemDataRole.UserRole)
        if not data or not data[1]:
            return
        (self.noteSelected if data[0] == "note" else self.openTask).emit(data[1])

    # ---------------- navigation / media ----------------
    def _open_wiki(self, target: str) -> None:
        n = resolve_wiki_target(self.all_notes, target)
        if n:
            self.noteSelected.emit(n.id)

    def _play_media(self, path: str) -> None:
        try:
            MediaDialog(path, self).exec()
        except Exception:
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    # ---------------- find ----------------
    def _show_find(self) -> None:
        self.find_bar.show(); self.find_bar.setFocus(); self.find_bar.selectAll()

    def _find_next(self) -> None:
        t = self.find_bar.text()
        if t and not self.editor.find(t):
            c = self.editor.textCursor(); c.movePosition(QTextCursor.MoveOperation.Start)
            self.editor.setTextCursor(c); self.editor.find(t)

    # ---------------- export / import / share ----------------
    def _safe_name(self) -> str:
        return re.sub(r"[^\w-]+", "-", (self.title.text() or "note")).strip("-").lower() or "note"

    def export_markdown(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Markdown", self._safe_name() + ".md", "Markdown (*.md)")
        if path:
            Path(path).write_text(f"# {self.title.text() or 'Untitled'}\n\n" + _doc_to_md(self.editor.document()), "utf-8")

    def export_html(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export HTML", self._safe_name() + ".html", "HTML (*.html)")
        if path:
            Path(path).write_text(self.editor.toHtml(), "utf-8")

    def export_pdf(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export PDF", self._safe_name() + ".pdf", "PDF (*.pdf)")
        if not path:
            return
        w = QPdfWriter(path); w.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        doc = self.editor.document().clone(); doc.print_(w)

    def _import_md(self, folder: bool) -> None:
        if folder:
            d = QFileDialog.getExistingDirectory(self, "Import folder of .md files")
            files = [str(p) for p in Path(d).rglob("*.md")] if d else []
        else:
            files, _ = QFileDialog.getOpenFileNames(self, "Import markdown", "", "Markdown (*.md)")
        items = [{"title": Path(f).stem, "content_html": markdown_to_html(Path(f).read_text("utf-8", "replace"))}
                 for f in files]
        if items:
            self.importNotes.emit(items)

    def share_note(self) -> None:
        if self.note:
            QGuiApplication.clipboard().setText(f"#note-{self.note.id}")

    def closeEvent(self, e) -> None:
        self._commit(); self.store.flush(); super().closeEvent(e)


# ===========================================================================
# NotesWorkspace — sidebar + editor + persistence (full app widget)
# ===========================================================================
class NotesWorkspace(QWidget):
    def __init__(self, store: Optional[LocalStore] = None, parent=None, dark: bool = False):
        super().__init__(parent)
        self.setObjectName("manasRoot")
        self.setWindowTitle("Manas Notes")
        self.resize(1200, 780)
        self.store = store or LocalStore()
        self.notes: list[Note] = [Note.from_dict(d) for d in self.store.get("notes", [])]
        if not self.notes:
            self.notes = [Note(id="welcome", title="Welcome", content_html=_WELCOME)]
        self.show_trash = False

        self.editor = ManasEditor(self.store, dark=dark)
        self.editor.titleChanged.connect(lambda _: self._touch())
        self.editor.contentChanged.connect(lambda _: self._touch())
        self.editor.noteSelected.connect(self.select_note)
        self.editor.toggleNotes.connect(lambda: self.sidebar.setVisible(not self.sidebar.isVisible()))
        self.editor.importNotes.connect(self.import_items)
        self.editor.tasks_provider = lambda nid: []

        self.sidebar = QWidget(); sl = QVBoxLayout(self.sidebar); sl.setContentsMargins(8, 8, 8, 8)
        self.search = QLineEdit(); self.search.setPlaceholderText("Search notes…"); self.search.textChanged.connect(self.refresh_list)
        self.list = QListWidget(); self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context_menu)
        self.list.currentItemChanged.connect(lambda cur, _: cur and self._open(cur.data(Qt.ItemDataRole.UserRole)))
        new = QToolButton(); new.setText("＋ New page"); new.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        menu = QMenu(new)
        for t in NOTE_TEMPLATES:
            menu.addAction(t["label"], lambda t=t: self.new_note(t))
        new.setMenu(menu); new.clicked.connect(lambda: self.new_note(NOTE_TEMPLATES[0]))
        self.trash_btn = QPushButton("🗑 Trash"); self.trash_btn.setCheckable(True)
        self.trash_btn.toggled.connect(lambda v: (setattr(self, "show_trash", v), self.refresh_list()))
        sl.addWidget(self.search); sl.addWidget(new); sl.addWidget(self.list, 1); sl.addWidget(self.trash_btn)
        self.sidebar.setMinimumWidth(220); self.sidebar.setMaximumWidth(360)

        split = QSplitter(Qt.Orientation.Horizontal); split.addWidget(self.sidebar); split.addWidget(self.editor)
        split.setStretchFactor(1, 1)
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.addWidget(split)
        self.setStyleSheet(build_stylesheet(dark))

        self.refresh_list()
        first = next((n for n in self.notes if not n.trashed), None)
        if first:
            self.select_note(first.id)

    # ---- data ----
    def _persist(self) -> None:
        self.store.set("notes", [n.to_dict() for n in self.notes])

    def _touch(self) -> None:
        self._persist(); self.refresh_list(keep=True)
        self.editor.set_all_notes(self.notes)

    def get(self, nid: str) -> Optional[Note]:
        return next((n for n in self.notes if n.id == nid), None)

    def refresh_list(self, *_args, keep: bool = False) -> None:
        q = self.search.text().strip().lower()
        cur = self.editor.note.id if self.editor.note else None
        notes = [n for n in self.notes if n.trashed == self.show_trash]
        if q:
            notes = [n for n in notes if q in n.title.lower() or q in html_to_plain(n.content_html).lower()]
        notes.sort(key=lambda n: (not n.pinned, -n.updated_at))
        self.list.blockSignals(True); self.list.clear()
        for n in notes:
            it = QListWidgetItem(("📌 " if n.pinned else "") + (n.title or "Untitled"))
            it.setData(Qt.ItemDataRole.UserRole, n.id); self.list.addItem(it)
            if n.id == cur:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)

    def _open(self, nid: str) -> None:
        n = self.get(nid)
        if n and (not self.editor.note or self.editor.note.id != nid):
            self.editor.set_all_notes(self.notes); self.editor.set_note(n)

    def select_note(self, nid: str) -> None:
        n = self.get(nid)
        if not n:
            return
        if n.trashed != self.show_trash:
            self.trash_btn.setChecked(n.trashed)
        self._open(nid); self.refresh_list()

    def new_note(self, tpl: dict) -> Note:
        html = tpl["html"].replace("{{date}}", date.today().strftime("%A, %B %d, %Y"))
        n = Note(title=tpl["title"], content_html=html)
        self.notes.append(n); self.trash_btn.setChecked(False)
        self._persist(); self.refresh_list(); self.select_note(n.id)
        return n

    def import_items(self, items: list[dict]) -> None:
        last = None
        for it in items:
            last = Note(title=it["title"], content_html=it["content_html"]); self.notes.append(last)
        self._persist(); self.refresh_list()
        if last: self.select_note(last.id)

    def _context_menu(self, pos: QPoint) -> None:
        it = self.list.itemAt(pos)
        if not it:
            return
        n = self.get(it.data(Qt.ItemDataRole.UserRole)); m = QMenu(self)
        if n.trashed:
            m.addAction("Restore", lambda: self._set_trash(n, False))
            m.addAction("Delete permanently", lambda: self._purge(n))
        else:
            m.addAction("Unpin" if n.pinned else "Pin", lambda: self._pin(n))
            m.addAction("Duplicate", lambda: self._duplicate(n))
            m.addAction("Move to trash", lambda: self._set_trash(n, True))
        m.exec(self.list.mapToGlobal(pos))

    def _pin(self, n: Note) -> None:
        n.pinned = not n.pinned; self._persist(); self.refresh_list()

    def _duplicate(self, n: Note) -> None:
        c = Note(title=n.title + " (copy)", content_html=n.content_html); self.notes.append(c)
        self._persist(); self.refresh_list(); self.select_note(c.id)

    def _set_trash(self, n: Note, trashed: bool) -> None:
        n.trashed, n.trashed_at = trashed, time.time() if trashed else 0.0
        self._persist(); self.refresh_list()
        nxt = next((x for x in self.notes if not x.trashed), None)
        if trashed and self.editor.note is n and nxt:
            self.select_note(nxt.id)

    def _purge(self, n: Note) -> None:
        if QMessageBox.question(self, "Delete", f"Permanently delete “{n.title}”?") == QMessageBox.StandardButton.Yes:
            self.notes.remove(n); self.store.delete(f"versions:{n.id}"); self.store.delete(f"comments:{n.id}")
            self._persist(); self.refresh_list()

    def closeEvent(self, e) -> None:
        self.editor._commit(); self._persist(); self.store.flush(); super().closeEvent(e)


# ===========================================================================
if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = NotesWorkspace()
    w.show()
    sys.exit(app.exec())
