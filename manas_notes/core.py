"""
============================================================================
manas_editor.py  (v2) — self-contained PySide6 note editor + notes workspace
============================================================================
Single-file port of ManasEditor.tsx, extended.  Hard dependency: PySide6.
Optional: pygments (code colour), faster-whisper (transcription),
pytesseract+Pillow or the `tesseract` binary (OCR), pypdf or `pdftotext`
(PDF text).  Everything degrades gracefully when an optional piece is missing.

WHAT'S NEW IN v2
----------------
Storage
  * SQLite (WAL) instead of one JSON blob: per-note upserts, versions,
    comments, assets and a FTS5 full-text index (title + body + OCR /
    transcript / PDF text of attached files). Falls back to LIKE search
    if FTS5 is missing. Old store.json data is imported automatically.
  * Images / attachments live as files in  <store>/assets/  and notes
    reference them as  asset:<file>  (no more base64 in the HTML). Old
    data: URIs are migrated on load.
Links
  * [[wiki links]] resolve by note id (anchor href = wiki:<id>); renaming a
    note updates link labels automatically; unresolved links (wiki:?Title)
    upgrade as soon as the target note exists. [[ opens an autocomplete
    popup (with "Create page").
Editing
  * Slash menu + markdown parity: callouts (4 kinds), toggle blocks
    (click the arrow), nested lists with Tab / Shift+Tab, to-do lists.
  * Find & replace (Ctrl+F / Ctrl+H) with match highlight, word count,
    reading time.
  * Block drag handle (⠿) in the gutter + Alt+Shift+↑/↓ to move blocks
    (toggle headers move with their children).
  * Real comment anchors: the commented range is tagged with the comment id,
    highlighted in the body, click a comment to jump to it.
Multimodal
  * Voice notes (QMediaRecorder) -> waveform card + optional transcript.
  * Local transcription (faster-whisper) and OCR (tesseract) run in
    background threads; results are searchable and insertable.
  * Sketch canvas (pen, highlighter, shapes, arrows, text, object eraser,
    undo/redo) and image markup (right-click an image -> Annotate…).
  * Web clipping (readable snapshot + images) and PDF import (page-1
    thumbnail, text extracted & indexed).
  * Attachment preview cards; audio cards play in an inline mini-player.

USAGE
-----
    from workspaces.editor.notes_editor import NotesWorkspace
    app = QApplication([]); w = NotesWorkspace(); w.show(); app.exec()

    # editor only, mirroring the React props:
    ed = ManasEditor(store=LocalStore("~/mynotes"))
    ed.set_all_notes(notes); ed.set_note(note)
    ed.titleChanged / contentChanged / openDiscussion / toggleNotes /
    ed.noteSelected / openTask / importNotes   (signals)
    ed.tasks_provider = lambda note_id: [("t1", "Title", False)]
    ed.create_note   = lambda title: Note(title=title)   # for "[[ -> Create"
============================================================================
"""
from __future__ import annotations

import array
import base64
import difflib
import hashlib
import ipaddress
import html as _html
import importlib.util
import json
import math
import mimetypes
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
import wave
from dataclasses import asdict, dataclass, field, fields
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote, unquote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PySide6.QtCore import (QBuffer, QEvent, QIODevice, QMimeData, QObject, QPoint, QPointF, QRectF,
                            QRegularExpression, QRunnable, QSize, QStandardPaths, Qt, QThreadPool, QTimer,
                            QUrl, Signal)
from PySide6.QtGui import (QBrush, QColor, QDesktopServices, QFont, QFontDatabase, QFontMetrics, QGuiApplication,
                           QImage, QKeySequence, QPageSize, QPainter, QPainterPath, QPalette, QPdfWriter, QPen,
                           QPixmap, QPolygonF, QShortcut, QSyntaxHighlighter, QTextBlockFormat, QTextCharFormat,
                           QTextCursor, QTextDocument, QTextDocumentFragment, QTextFormat, QTextImageFormat,
                           QTextLength, QTextListFormat, QTextTableCellFormat, QTextTableFormat)
from PySide6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPushButton, QScrollArea, QSlider, QSpinBox,
                               QSplitter, QTabWidget, QTextBrowser, QTextEdit, QToolButton, QVBoxLayout, QWidget)

try:  # optional syntax colouring
    from pygments import lex
    from pygments.lexers import get_lexer_by_name
    _HAS_PYGMENTS = True
except Exception:  # pragma: no cover
    _HAS_PYGMENTS = False

__all__ = ["Note", "NoteVersion", "NoteComment", "LocalStore", "RichTextEdit", "ManasEditor", "NotesWorkspace",
           "MediaDialog", "SketchDialog", "VoiceRecorderDialog", "markdown_to_html", "html_to_markdown",
           "NOTE_TEMPLATES", "capabilities"]


# ===========================================================================
# Constants / small helpers
# ===========================================================================
def _pid(prop) -> int:
    return prop.value if hasattr(prop, "value") else int(prop)


P_CODE_LANG = _pid(QTextFormat.Property.BlockCodeLanguage)
P_QUOTE = _pid(QTextFormat.Property.BlockQuoteLevel)
P_USER = _pid(QTextFormat.Property.UserProperty)
UP_INLINE_CODE = P_USER + 1
UP_HIGHLIGHT = P_USER + 2

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg"}
AUDIO_EXT = {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".aac", ".opus"}
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
PDF_EXT = {".pdf"}
HEAD_SCALE = {1: 2.0, 2: 1.5, 3: 1.25}
TOGGLE_OPEN, TOGGLE_CLOSED = "▾ ", "▸ "
CALLOUTS = {"info": ((59, 130, 246, 40), "💡"), "warning": ((245, 158, 11, 48), "⚠️"),
            "success": ((34, 197, 94, 40), "✅"), "danger": ((239, 68, 68, 40), "🛑")}
CARD_W, CARD_H = 520, 88
BLOCK_MD = re.compile(r"^\s*(#{1,6}\s|>\s?|[-*+]\s|\d+[.)]\s|```|\|.*\||(-{3,}|\*{3,}|_{3,})$)", re.M)
INLINE_MD = re.compile(r"(\*\*[^*]+\*\*|__[^_]+__|~~[^~]+~~|`[^`]+`|\[[^\]]+\]\([^)\s]+[^)]*\))")
ASSET_RE = re.compile(r"asset:([\w.\-]+)")
URL_RE = re.compile(r"https?://\S+")


def _now_id(prefix: str) -> str:
    return f"{prefix}-{int(time.time() * 1000):x}-{uuid.uuid4().hex[:4]}"


def looks_like_markdown(text: str) -> bool:
    return bool(text) and bool(BLOCK_MD.search(text) or INLINE_MD.search(text))


def html_to_plain(html: str) -> str:
    html = re.sub(r"(?is)<head.*?</head>|<style.*?</style>", " ", html or "")
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", html))).strip()


def _fmt_dur(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}"


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


# ===========================================================================
# Data model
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

_WELCOME = ("<h2>Welcome to Manas Notes</h2><p>Type <b>/</b> at the start of a line for blocks, <b>[[</b> to link "
            "pages, paste images, drop files, or write markdown like <code># heading</code>.</p>"
            "<ul><li>Right-click images to resize, annotate or OCR</li><li>Drag the ⠿ handle to reorder blocks</li></ul>")


# ===========================================================================
# SQLite store (notes, versions, comments, assets, FTS5)
# ===========================================================================
_DATA_URI = re.compile(r'src="data:(image/[\w.+-]+);base64,([A-Za-z0-9+/=%\s]+)"')


class LocalStore(QObject):
    SCHEMA = """
    CREATE TABLE IF NOT EXISTS notes(id TEXT PRIMARY KEY, title TEXT, content_html TEXT, icon TEXT, pinned INTEGER,
        updated_at REAL, rev INTEGER, instructions TEXT, trashed INTEGER, trashed_at REAL);
    CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY, note_id TEXT, title TEXT, content_html TEXT, ts REAL, rev INTEGER);
    CREATE INDEX IF NOT EXISTS idx_versions_note ON versions(note_id, ts);
    CREATE TABLE IF NOT EXISTS comments(id TEXT PRIMARY KEY, note_id TEXT, quote TEXT, text TEXT, ts REAL, resolved INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS idx_comments_note ON comments(note_id, ts);
    CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, filename TEXT UNIQUE, orig_name TEXT, mime TEXT, size INTEGER,
        note_id TEXT, text TEXT DEFAULT '', kind TEXT DEFAULT '', created REAL);
    CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
    """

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
        self.db_path = base / "manas.db"
        self.db = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(self.SCHEMA)
        try:
            self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5("
                            "id UNINDEXED, title, body, tokenize='unicode61 remove_diacritics 2')")
            self.fts = True
        except sqlite3.OperationalError:
            self.fts = False
        self.db.commit()
        self._migrate_json()

    # ---- kv (compat with the old get/set API) ----
    def get(self, key: str, default=None):
        r = self.db.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(r["value"]) if r else default

    def set(self, key: str, value) -> None:
        with self.db:
            self.db.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            (key, json.dumps(value)))

    def delete(self, key: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM kv WHERE key=?", (key,))

    def flush(self) -> None:
        self.db.commit()

    def close(self) -> None:
        """Flush and close the SQLite connection. Safe to call more than once."""
        db = getattr(self, "db", None)
        if db is not None:
            try:
                db.commit()
                db.close()
            finally:
                self.db = None

    # ---- migration from the v1 JSON store ----
    def _migrate_json(self) -> None:
        old = self.dir / "store.json"
        if not old.exists() or self.db.execute("SELECT 1 FROM notes LIMIT 1").fetchone():
            return
        try:
            data = json.loads(old.read_text("utf-8"))
            for d in data.get("notes", []):
                n = Note.from_dict(d)
                n.content_html = self.migrate_data_uris(n.content_html, n.id)
                self.save_note(n)
            for k, v in data.items():
                if k.startswith("versions:"):
                    for d in v:
                        self.db.execute("INSERT OR IGNORE INTO versions VALUES(?,?,?,?,?,?)",
                                        (d["id"], d["note_id"], d["title"], self.migrate_data_uris(d["content_html"]),
                                         d["ts"], d.get("rev", 0)))
                elif k.startswith("comments:"):
                    for d in v:
                        self.db.execute("INSERT OR IGNORE INTO comments VALUES(?,?,?,?,?,?)",
                                        (d["id"], d["note_id"], d["quote"], d["text"], d["ts"], int(d.get("resolved", 0))))
            self.db.commit()
            old.rename(old.with_suffix(".json.migrated"))
        except Exception as exc:  # pragma: no cover
            print("JSON migration failed:", exc, file=sys.stderr)

    # ---- notes ----
    def load_notes(self) -> list[Note]:
        return [Note(id=r["id"], title=r["title"] or "", content_html=r["content_html"] or "", icon=r["icon"] or "page",
                     pinned=bool(r["pinned"]), updated_at=r["updated_at"] or 0.0, rev=r["rev"] or 0,
                     instructions=r["instructions"] or "", trashed=bool(r["trashed"]), trashed_at=r["trashed_at"] or 0.0)
                for r in self.db.execute("SELECT * FROM notes")]

    def get_note(self, note_id: str) -> Optional[Note]:
        row = self.db.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()
        if row is None:
            return None
        return Note(id=row["id"], title=row["title"] or "", content_html=row["content_html"] or "",
                    icon=row["icon"] or "page", pinned=bool(row["pinned"]),
                    updated_at=row["updated_at"] or 0.0, rev=row["rev"] or 0,
                    instructions=row["instructions"] or "", trashed=bool(row["trashed"]),
                    trashed_at=row["trashed_at"] or 0.0)

    def save_note(self, n: Note) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO notes VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,"
                "content_html=excluded.content_html,icon=excluded.icon,pinned=excluded.pinned,updated_at=excluded.updated_at,"
                "rev=excluded.rev,instructions=excluded.instructions,trashed=excluded.trashed,trashed_at=excluded.trashed_at",
                (n.id, n.title, n.content_html, n.icon, int(n.pinned), n.updated_at, n.rev, n.instructions,
                 int(n.trashed), n.trashed_at))
        self._index(n)

    def delete_note(self, nid: str) -> None:
        with self.db:
            for t in ("notes", "versions", "comments"):
                self.db.execute(f"DELETE FROM {t} WHERE {'id' if t == 'notes' else 'note_id'}=?", (nid,))
            if self.fts:
                self.db.execute("DELETE FROM notes_fts WHERE id=?", (nid,))

    def _index(self, n: Note) -> None:
        if not self.fts:
            return
        body = html_to_plain(n.content_html) + " " + self.note_asset_text(n.content_html)
        with self.db:
            self.db.execute("DELETE FROM notes_fts WHERE id=?", (n.id,))
            self.db.execute("INSERT INTO notes_fts(id,title,body) VALUES(?,?,?)", (n.id, n.title, body))

    def rebuild_index(self) -> int:
        notes = self.load_notes()
        for n in notes:
            self._index(n)
        return len(notes)

    def search(self, q: str) -> list[str]:
        toks = re.findall(r"\w+", q, re.U)
        if not toks:
            return []
        if self.fts:
            try:
                expr = " ".join(f'"{t}"*' for t in toks)
                return [r["id"] for r in self.db.execute(
                    "SELECT id FROM notes_fts WHERE notes_fts MATCH ? ORDER BY rank", (expr,))]
            except sqlite3.OperationalError:
                pass
        like = f"%{q}%"
        return [r["id"] for r in self.db.execute(
            "SELECT DISTINCT n.id FROM notes n LEFT JOIN assets a "
            "ON n.content_html LIKE '%' || a.filename || '%' "
            "WHERE n.title LIKE ? OR n.content_html LIKE ? OR a.text LIKE ?", (like, like, like))]

    # ---- versions ----
    def push_version(self, note: Note) -> Optional[NoteVersion]:
        last = self.db.execute("SELECT title,content_html FROM versions WHERE note_id=? ORDER BY ts DESC LIMIT 1",
                               (note.id,)).fetchone()
        if last and last["content_html"] == note.content_html and last["title"] == note.title:
            return None
        v = NoteVersion(_now_id("ver"), note.id, note.title, note.content_html, time.time(), note.rev)
        with self.db:
            self.db.execute("INSERT INTO versions VALUES(?,?,?,?,?,?)",
                            (v.id, v.note_id, v.title, v.content_html, v.ts, v.rev))
            self.db.execute("DELETE FROM versions WHERE note_id=? AND id NOT IN "
                            "(SELECT id FROM versions WHERE note_id=? ORDER BY ts DESC LIMIT 60)", (note.id, note.id))
        return v

    def list_versions(self, note_id: str) -> list[NoteVersion]:
        return [NoteVersion(r["id"], r["note_id"], r["title"], r["content_html"], r["ts"], r["rev"] or 0)
                for r in self.db.execute("SELECT * FROM versions WHERE note_id=? ORDER BY ts DESC", (note_id,))]

    # ---- comments ----
    def list_comments(self, note_id: str) -> list[NoteComment]:
        return [NoteComment(r["id"], r["note_id"], r["quote"], r["text"], r["ts"], bool(r["resolved"]))
                for r in self.db.execute("SELECT * FROM comments WHERE note_id=? ORDER BY ts DESC", (note_id,))]

    def add_comment(self, note_id: str, quote_: str, text: str, cid: Optional[str] = None) -> NoteComment:
        c = NoteComment(cid or _now_id("cmt"), note_id, quote_[:500], text[:2000], time.time())
        with self.db:
            self.db.execute("INSERT INTO comments VALUES(?,?,?,?,?,0)", (c.id, c.note_id, c.quote, c.text, c.ts))
        return c

    def resolve_comment(self, note_id: str, cid: str, resolved: bool = True) -> None:
        with self.db:
            self.db.execute("UPDATE comments SET resolved=? WHERE id=? AND note_id=?", (int(resolved), cid, note_id))

    def delete_comment(self, note_id: str, cid: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM comments WHERE id=? AND note_id=?", (cid, note_id))

    # ---- assets ----
    def add_asset_bytes(self, data: bytes, name: str, mime: str = "", note_id: str = "", kind: str = "") -> str:
        sha = hashlib.sha256(data).hexdigest()[:24]
        ext = Path(name).suffix.lower() or (mimetypes.guess_extension(mime) if mime else "") or ""
        fn = f"{sha}{ext}"
        p = self.assets / fn
        if not p.exists():
            p.write_bytes(data)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO assets(id,filename,orig_name,mime,size,note_id,kind,created) "
                            "VALUES(?,?,?,?,?,?,?,?)",
                            (fn, fn, name, mime or mimetypes.guess_type(fn)[0] or "", len(data), note_id, kind, time.time()))
        return fn

    def add_asset_file(self, path: str, note_id: str = "", kind: str = "") -> str:
        source = Path(path).expanduser()
        if not source.is_file():
            raise FileNotFoundError(str(source))
        return self.add_asset_bytes(source.read_bytes(), source.name,
                                    mimetypes.guess_type(str(source))[0] or "", note_id, kind)

    def asset_path(self, fn: str) -> Path:
        return self.assets / Path(fn).name

    def asset_row(self, fn: str) -> Optional[sqlite3.Row]:
        return self.db.execute("SELECT * FROM assets WHERE filename=?", (fn,)).fetchone()

    def set_asset_text(self, fn: str, text: str, kind: str = "") -> None:
        with self.db:
            self.db.execute("UPDATE assets SET text=?, kind=COALESCE(NULLIF(?,''),kind) WHERE filename=?", (text, kind, fn))
        # Re-index every note referencing this asset, not merely the currently open note.
        if self.fts:
            for row in self.db.execute("SELECT id,title,content_html FROM notes WHERE content_html LIKE ?", (f"%{fn}%",)):
                n = Note(id=row["id"], title=row["title"] or "", content_html=row["content_html"] or "")
                self._index(n)

    def note_asset_text(self, html: str) -> str:
        ids = set(ASSET_RE.findall(html or ""))
        if not ids:
            return ""
        q = ",".join("?" * len(ids))
        return " ".join(r["text"] for r in self.db.execute(
            f"SELECT text FROM assets WHERE filename IN ({q}) AND text!=''", tuple(ids)))

    def migrate_data_uris(self, html: str, note_id: str = "") -> str:
        if "data:image" not in html:
            return html

        def rep(m):
            try:
                data = base64.b64decode(m.group(2))
                ext = mimetypes.guess_extension(m.group(1)) or ".png"
                return f'src="asset:{self.add_asset_bytes(data, "image" + ext, m.group(1), note_id)}"'
            except Exception:
                return m.group(0)
        return _DATA_URI.sub(rep, html)

    def clean_unused_assets(self) -> int:
        used: set[str] = set()
        for r in self.db.execute("SELECT content_html FROM notes UNION ALL SELECT content_html FROM versions"):
            used.update(ASSET_RE.findall(r[0] or ""))
        removed = 0
        for r in list(self.db.execute("SELECT filename FROM assets")):
            if r["filename"] not in used:
                try:
                    (self.assets / r["filename"]).unlink(missing_ok=True)
                except OSError:
                    pass
                with self.db:
                    self.db.execute("DELETE FROM assets WHERE filename=?", (r["filename"],))
                removed += 1
        return removed


# ===========================================================================
# Markdown / wiki helpers (id-based links)
# ===========================================================================
def wiki_href(note_id: str) -> str:
    return "wiki:" + quote(note_id, safe="")


def wiki_href_title(title: str) -> str:
    return "wiki:?" + quote(title, safe="")


def markdown_to_html(md: str, base_dir: Optional[Path] = None, store: Optional[LocalStore] = None) -> str:
    md = md.replace("\r\n", "\n")
    if base_dir is not None and store is not None:
        def img(m):
            p = (base_dir / unquote(m.group(2))).resolve()
            if not m.group(2).startswith(("http", "asset:", "data:")) and p.is_file():
                return f"![{m.group(1)}](asset:{store.add_asset_file(str(p))})"
            return m.group(0)
        md = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", img, md)
    doc = QTextDocument()
    doc.setMarkdown(md)
    return doc.toHtml()


def _doc_to_md(doc: QTextDocument, title_of: Optional[Callable[[str], Optional[str]]] = None) -> str:
    md = doc.toMarkdown()

    def wiki(m):
        label, val = m.group(1), unquote(m.group(2))
        target = val[1:] if val.startswith("?") else ((title_of(val) if title_of else None) or label)
        return f"[[{target}]]" if label == target else f"[[{target}|{label}]]"
    return re.sub(r"\[([^\]]*)\]\(wiki:([^)]*)\)", wiki, md).strip() + "\n"


def html_to_markdown(html: str) -> str:
    doc = QTextDocument()
    doc.setHtml(html)
    return _doc_to_md(doc)


def extract_wiki_refs(html: str) -> list[tuple[str, str]]:
    """[('id', note_id) | ('title', text)] for every wiki link in a note (anchors + legacy [[text]])."""
    out: dict[tuple[str, str], None] = {}
    for m in re.finditer(r'href="wiki:([^"]+)"', html):
        v = unquote(m.group(1)).strip()
        out[("title", v[1:]) if v.startswith("?") else ("id", v)] = None
    plain = QTextDocument()
    plain.setHtml(html)
    for m in re.finditer(r"\[\[([^\]|]{1,120})(?:\|([^\]]{1,120}))?\]\]", plain.toPlainText()):
        out[("title", m.group(1).strip())] = None
    return [k for k in out if k[1]]


def resolve_wiki_target(notes: list[Note], target: str) -> Optional[Note]:
    t = target.strip().lower()
    live = [n for n in notes if not n.trashed]
    return (next((n for n in live if n.id == target), None)
            or next((n for n in live if (n.title or "Untitled").lower() == t), None)
            or next((n for n in live if t and t in (n.title or "Untitled").lower()), None))


def backlinks_for(notes: list[Note], note: Note) -> list[Note]:
    title = (note.title or "Untitled").lower()
    out = []
    for n in notes:
        if n.id == note.id or n.trashed:
            continue
        for kind, v in extract_wiki_refs(n.content_html):
            if (kind == "id" and v == note.id) or (kind == "title" and v.lower() == title):
                out.append(n)
                break
    return out


def outgoing_links(notes: list[Note], note: Note):
    others = [n for n in notes if n.id != note.id]
    res = []
    for kind, v in extract_wiki_refs(note.content_html):
        n = next((x for x in others if x.id == v), None) if kind == "id" else resolve_wiki_target(others, v)
        res.append((n.title or "Untitled" if n else v, n))
    return res


def html_diff_rows(before_html: str, after_html: str) -> list[tuple[str, str]]:
    def txt(h):
        d = QTextDocument(); d.setHtml(h); return d.toPlainText().splitlines()
    rows = []
    for line in difflib.ndiff(txt(before_html), txt(after_html)):
        tag, text = line[:2], line[2:]
        if tag != "? ":
            rows.append(({"+ ": "add", "- ": "del"}.get(tag, "same"), text))
    return rows


def iter_fragments(doc: QTextDocument):
    b = doc.begin()
    while b.isValid():
        it = b.begin()
        while not it.atEnd():
            yield it.fragment()
            it += 1
        b = b.next()


# ===========================================================================
# Background jobs + optional engines (whisper / OCR / PDF text / web clipper)
# ===========================================================================
class _JobSignals(QObject):
    done = Signal(object)
    failed = Signal(str)


_JOBS: set = set()


class _Job(QRunnable):
    def __init__(self, fn, args):
        super().__init__()
        self.fn, self.args, self.sig = fn, args, _JobSignals()

    def run(self):
        try:
            res = self.fn(*self.args)
        except Exception as exc:  # noqa: BLE001
            self.sig.failed.emit(str(exc))
        else:
            self.sig.done.emit(res)


def run_job(fn, on_done, on_fail=None, *args) -> None:
    job = _Job(fn, args)
    job.setAutoDelete(False)
    _JOBS.add(job)

    def fin(cb):
        def inner(*a):
            _JOBS.discard(job)
            if cb:
                cb(*a)
        return inner
    job.sig.done.connect(fin(on_done))
    job.sig.failed.connect(fin(on_fail))
    QThreadPool.globalInstance().start(job)


def whisper_available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def ocr_available() -> bool:
    return importlib.util.find_spec("pytesseract") is not None or shutil.which("tesseract") is not None


def pdf_text_available() -> bool:
    return (importlib.util.find_spec("pypdf") is not None or importlib.util.find_spec("PyPDF2") is not None
            or shutil.which("pdftotext") is not None)


def capabilities() -> dict:
    return {"fts5": None, "pygments": _HAS_PYGMENTS, "transcription (faster-whisper)": whisper_available(),
            "ocr (tesseract)": ocr_available(), "pdf text": pdf_text_available(),
            "multimedia": importlib.util.find_spec("PySide6.QtMultimedia") is not None}


_WHISPER: dict = {}


def transcribe_audio(path: str, model: str = "base") -> str:
    from faster_whisper import WhisperModel
    m = _WHISPER.get(model) or _WHISPER.setdefault(model, WhisperModel(model, device="cpu", compute_type="int8"))
    segs, _info = m.transcribe(path, vad_filter=True)
    return " ".join(s.text.strip() for s in segs).strip()


def ocr_image(path: str) -> str:
    try:
        import pytesseract
        from PIL import Image
        return pytesseract.image_to_string(Image.open(path)).strip()
    except ImportError:
        out = subprocess.run(["tesseract", path, "stdout"], capture_output=True, text=True, timeout=120)
        return out.stdout.strip()


def pdf_text(path: str) -> str:
    for mod in ("pypdf", "PyPDF2"):
        if importlib.util.find_spec(mod):
            lib = __import__(mod)
            r = lib.PdfReader(path)
            return "\n\n".join((p.extract_text() or "") for p in r.pages).strip()
    if shutil.which("pdftotext"):
        return subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True, timeout=120).stdout.strip()
    raise RuntimeError("No PDF text extractor installed (pip install pypdf)")


# ---- readable web clipper -------------------------------------------------
class _Readable(HTMLParser):
    SKIP = {"script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg", "iframe", "button",
            "template", "select", "dialog"}
    KEEP = {"h1": "h2", "h2": "h2", "h3": "h3", "h4": "h3", "p": "p", "ul": "ul", "ol": "ol", "li": "li",
            "blockquote": "blockquote", "pre": "pre", "code": "code", "strong": "strong", "b": "strong", "em": "em",
            "i": "em", "table": "table", "tr": "tr", "td": "td", "th": "th", "thead": "thead", "tbody": "tbody",
            "figcaption": "p"}

    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base, self.skip, self.art, self.body, self.in_title = base, 0, 0, False, False
        self.title, self.all, self.artout, self.images, self.astack = "", [], [], [], []

    def _e(self, s: str) -> None:
        self.all.append(s)
        if self.art:
            self.artout.append(s)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.in_title = True
        elif tag == "body":
            self.body = True
        elif tag in self.SKIP:
            self.skip += 1
        elif self.skip or not self.body:
            return
        elif tag in ("article", "main"):
            self.art += 1
        elif tag == "br":
            self._e("<br>")
        elif tag == "hr":
            self._e("<hr>")
        elif tag == "img":
            src = a.get("src") or a.get("data-src") or ""
            if len(self.images) < 5 and src and not src.startswith("data:"):
                u = urljoin(self.base, src)
                if u.startswith("http"):
                    self._e(f'<p><img src="@@IMG{len(self.images)}@@" alt="{_html.escape(a.get("alt") or "")}"></p>')
                    self.images.append(u)
        elif tag == "a":
            href = urljoin(self.base, a.get("href") or "")
            ok = href.startswith("http")
            self.astack.append(ok)
            if ok:
                self._e(f'<a href="{_html.escape(href)}">')
        elif tag in self.KEEP:
            self._e(f"<{self.KEEP[tag]}>")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        elif tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif self.skip or not self.body:
            return
        elif tag in ("article", "main"):
            self.art = max(0, self.art - 1)
        elif tag == "a":
            if self.astack and self.astack.pop():
                self._e("</a>")
        elif tag in self.KEEP:
            self._e(f"</{self.KEEP[tag]}>")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif self.body and not self.skip:
            self._e(_html.escape(data))


def _validate_clip_url(url: str) -> None:
    """Reject non-web and non-public destinations to reduce desktop-app SSRF risk."""
    parsed = urlsplit(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError("Only public HTTP(S) URLs can be clipped")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing embedded credentials are not accepted")
    host = parsed.hostname
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80),
                                       type=socket.SOCK_STREAM)
            addresses = list({ipaddress.ip_address(info[4][0]) for info in infos})
        except OSError as exc:
            raise ValueError(f"Could not resolve clipping host: {host}") from exc
    if not addresses or any(not addr.is_global for addr in addresses):
        raise ValueError("Clipping to localhost, private, link-local or reserved network addresses is blocked")


class _SafeClipRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_clip_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_clip(url: str) -> dict:
    _validate_clip_url(url)
    ua = {"User-Agent": "Mozilla/5.0 (ManasNotes web clipper)"}
    opener = build_opener(_SafeClipRedirect())
    with opener.open(Request(url, headers=ua), timeout=15) as r:
        raw = r.read(3_000_000)
        charset = r.headers.get_content_charset() or "utf-8"
    p = _Readable(url)
    p.feed(raw.decode(charset, "replace"))
    art = "".join(p.artout)
    html = art if len(re.sub(r"<[^>]+>", "", art)) > 400 else "".join(p.all)
    images = []
    for i, u in enumerate(p.images):
        try:
            _validate_clip_url(u)
            with opener.open(Request(u, headers=ua), timeout=10) as r:
                data = r.read(2_500_001)
            if len(data) <= 2_500_000:
                images.append((i, data, Path(u.split("?")[0]).name or f"clip{i}.png"))
        except Exception:
            continue
    return {"title": " ".join(p.title.split()) or url, "html": html[:200_000], "images": images}


# ---- waveform / duration --------------------------------------------------
def _bins(samples, n: int, scale: float) -> list[float]:
    size = max(1, len(samples) // n)
    peaks = []
    for i in range(n):
        chunk = samples[i * size:(i + 1) * size]
        peaks.append(max((abs(x) for x in chunk), default=0) / scale)
    top = max(peaks) or 1.0
    return [max(0.04, v / top) for v in peaks]


def wav_peaks(path: str, n: int = 96):
    try:
        with wave.open(path, "rb") as w:
            ch, sw, fr, nf = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            data = w.readframes(nf)
        if sw == 2:
            arr = array.array("h")
            arr.frombytes(data[:len(data) // 2 * 2])
            return _bins(arr[::ch], n, 32768.0), nf / float(fr or 1)
        if sw == 1:
            return _bins([b - 128 for b in data[::ch]], n, 128.0), nf / float(fr or 1)
    except Exception:
        pass
    return None


def fallback_peaks(path: str, n: int = 96) -> list[float]:
    h = hashlib.sha1(str(path).encode()).digest() * 8
    return [0.2 + (h[i % len(h)] / 255.0) * 0.7 for i in range(n)]


class PeakDecoder(QObject):
    """Async waveform extraction for non-WAV audio via QAudioDecoder."""
    done = Signal(list, float)

    def __init__(self, path: str, n: int = 96, parent=None):
        super().__init__(parent)
        self.path, self.n, self.samples, self._fin = path, n, array.array("h"), False
        try:
            from PySide6.QtMultimedia import QAudioDecoder, QAudioFormat
            self.dec = QAudioDecoder(self)
            fmt = QAudioFormat()
            fmt.setSampleRate(8000); fmt.setChannelCount(1); fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            self.dec.setAudioFormat(fmt)
            self.dec.setSource(QUrl.fromLocalFile(path))
            self.dec.bufferReady.connect(self._buf)
            self.dec.finished.connect(self._finish)
            self.dec.errorOccurred.connect(lambda *_: self._finish())
            self.dec.start()
            QTimer.singleShot(60_000, self._finish)
        except Exception:
            QTimer.singleShot(0, self._finish)

    def _buf(self):
        try:
            b = self.dec.read()
            if b.isValid():
                raw = bytes(b.data()) if hasattr(b, "data") else b""
                self.samples.frombytes(raw[:len(raw) // 2 * 2])
        except Exception:
            pass

    def _finish(self):
        if self._fin:
            return
        self._fin = True
        if len(self.samples) > self.n:
            self.done.emit(_bins(self.samples, self.n, 32768.0), len(self.samples) / 8000.0)
        else:
            self.done.emit(fallback_peaks(self.path, self.n), 0.0)


# ---- attachment preview cards --------------------------------------------
def pdf_thumbnail(path: str, width: int = 120) -> Optional[QImage]:
    try:
        from PySide6.QtPdf import QPdfDocument
        d = QPdfDocument()
        d.load(path)
        sz = d.pagePointSize(0)
        return d.render(0, QSize(width, max(1, int(width * sz.height() / max(1.0, sz.width())))))
    except Exception:
        return None


def render_card(kind: str, title: str, subtitle: str, peaks: Optional[list[float]] = None,
                thumb: Optional[QImage] = None, ext: str = "") -> QImage:
    S = 2
    img = QImage(CARD_W * S, CARD_H * S, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.scale(S, S)
    p.setPen(QPen(QColor("#d5d8de"), 1)); p.setBrush(QColor("#f5f6f8"))
    p.drawRoundedRect(QRectF(1, 1, CARD_W - 2, CARD_H - 2), 12, 12)
    ico = QRectF(14, 14, 60, 60)
    p.setPen(Qt.PenStyle.NoPen)
    if thumb is not None and not thumb.isNull():
        t = thumb.scaled(60, 60, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        p.drawImage(QPointF(ico.x() + (60 - t.width()) / 2, ico.y() + (60 - t.height()) / 2), t)
    elif kind in ("audio", "video"):
        p.setBrush(QColor("#3b82f6" if kind == "audio" else "#475569"))
        if kind == "audio":
            p.drawEllipse(ico)
        else:
            p.drawRoundedRect(ico, 10, 10)
        tri = QPolygonF([QPointF(35, 30), QPointF(35, 58), QPointF(58, 44)])
        p.setBrush(QColor("white")); p.drawPolygon(tri)
    else:
        p.setBrush(QColor("#e5484d" if kind == "pdf" else "#6b7280"))
        p.drawRoundedRect(ico, 10, 10)
        p.setPen(QColor("white")); f = QFont(); f.setBold(True); f.setPointSizeF(11); p.setFont(f)
        p.drawText(ico, int(Qt.AlignmentFlag.AlignCenter), (ext or kind).upper().lstrip(".")[:4])
    tx = 90
    f = QFont(); f.setBold(True); f.setPointSizeF(10.5); p.setFont(f)
    fm = QFontMetrics(f)
    p.setPen(QColor("#1f2430"))
    p.drawText(QPointF(tx, 28 if peaks else 38), fm.elidedText(title, Qt.TextElideMode.ElideMiddle, CARD_W - tx - 16))
    f2 = QFont(); f2.setPointSizeF(9); p.setFont(f2); p.setPen(QColor("#6b7280"))
    if peaks:
        p.drawText(QPointF(tx, 80), subtitle)
        left, width, mid, amp = tx, CARD_W - tx - 16, 56.0, 14.0
        bw = width / len(peaks)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor("#3b82f6"))
        for i, v in enumerate(peaks):
            h = max(2.0, v * amp * 2)
            p.drawRoundedRect(QRectF(left + i * bw + 0.5, mid - h / 2, max(1.0, bw - 1.5), h), 1, 1)
    else:
        p.drawText(QPointF(tx, 60), subtitle)
    p.end()
    return img


# ===========================================================================
# Document that resolves  asset:<file>  images from the store
# ===========================================================================
class AssetDocument(QTextDocument):
    def __init__(self, store: Optional[LocalStore] = None, parent=None):
        super().__init__(parent)
        self.store = store
        self._cache: dict[str, QImage] = {}

    def loadResource(self, rtype, url):  # noqa: N802
        if self.store is not None and url.scheme() == "asset":
            fn = url.path() or url.toString()[6:]
            if fn in self._cache:
                return self._cache[fn]
            img = QImage(str(self.store.asset_path(fn)))
            if not img.isNull():
                self._cache[fn] = img
                return img
        return super().loadResource(rtype, url)


# ===========================================================================
# Code highlighter (pygments, per line, optional)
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

    def highlightBlock(self, text: str) -> None:  # noqa: N802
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
# Media: video dialog + inline mini-player (audio)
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
        self.play = QPushButton("Pause")
        self.play.clicked.connect(self._toggle)
        self.player.durationChanged.connect(lambda d: self.slider.setRange(0, d))
        self.player.positionChanged.connect(lambda p: (self.slider.blockSignals(True), self.slider.setValue(p),
                                                       self.slider.blockSignals(False)))
        self.slider.sliderMoved.connect(self.player.setPosition)
        row = QHBoxLayout(); row.addWidget(self.play); row.addWidget(self.slider)
        lay = QVBoxLayout(self); lay.addWidget(self.video, 1); lay.addLayout(row)
        self.player.play()

    def _toggle(self):
        from PySide6.QtMultimedia import QMediaPlayer
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause(); self.play.setText("Play")
        else:
            self.player.play(); self.play.setText("Pause")

    def done(self, r):  # noqa: D401
        self.player.stop()
        super().done(r)


class MiniPlayer(QWidget):
    """Inline audio player bar shown at the bottom of the editor."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.player = None
        self.btn = QToolButton(); self.btn.setText("▶"); self.btn.clicked.connect(self._toggle)
        self.name = QLabel(""); self.name.setMinimumWidth(120)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.time = QLabel("0:00 / 0:00")
        close = QToolButton(); close.setText("✕"); close.clicked.connect(self.stop)
        lay = QHBoxLayout(self); lay.setContentsMargins(10, 4, 10, 4)
        for w in (self.btn, self.name, self.slider, self.time, close):
            lay.addWidget(w, 1 if w is self.slider else 0)
        self.hide()

    def _ensure(self):
        if self.player is None:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
            self.player = QMediaPlayer(self)
            self.out = QAudioOutput(self)
            self.player.setAudioOutput(self.out)
            self.player.durationChanged.connect(lambda d: (self.slider.setRange(0, d), self._tick()))
            self.player.positionChanged.connect(lambda _p: self._tick())
            self.player.playbackStateChanged.connect(self._state)
            self.slider.sliderMoved.connect(self.player.setPosition)

    def play_file(self, path: str, title: str = "") -> None:
        self._ensure()
        self.player.setSource(QUrl.fromLocalFile(path))
        self.name.setText(title or Path(path).name)
        self.show(); self.player.play()

    def _toggle(self):
        from PySide6.QtMultimedia import QMediaPlayer
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _state(self, _s):
        from PySide6.QtMultimedia import QMediaPlayer
        self.btn.setText("❚❚" if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState else "▶")

    def _tick(self):
        if not self.player:
            return
        self.slider.blockSignals(True); self.slider.setValue(self.player.position()); self.slider.blockSignals(False)
        self.time.setText(f"{_fmt_dur(self.player.position() / 1000)} / {_fmt_dur(self.player.duration() / 1000)}")

    def stop(self):
        if self.player:
            self.player.stop()
        self.hide()


# ===========================================================================
# Voice recorder
# ===========================================================================
class VoiceRecorderDialog(QDialog):
    def __init__(self, parent=None, can_transcribe: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Record voice note")
        self.resize(360, 190)
        from PySide6.QtMultimedia import QAudioInput, QMediaCaptureSession, QMediaDevices, QMediaFormat, QMediaRecorder
        self._Rec = QMediaRecorder
        self.path = str(Path(tempfile.gettempdir()) / f"manas-voice-{uuid.uuid4().hex[:8]}.wav")
        self.session = QMediaCaptureSession(self)
        self.audio_in = QAudioInput(self)
        self.session.setAudioInput(self.audio_in)
        self.rec = QMediaRecorder(self)
        self.session.setRecorder(self.rec)
        try:
            fmt = QMediaFormat()
            fmt.setFileFormat(QMediaFormat.FileFormat.Wave)
            self.rec.setMediaFormat(fmt)
        except Exception:
            pass
        self.rec.setOutputLocation(QUrl.fromLocalFile(self.path))
        self.rec.durationChanged.connect(lambda ms: self.timer.setText(_fmt_dur(ms / 1000)))
        self.rec.errorOccurred.connect(lambda _e, msg: self.info.setText(f"Error: {msg}"))
        self.rec.recorderStateChanged.connect(self._state)
        self.devices = QComboBox()
        for d in QMediaDevices.audioInputs():
            self.devices.addItem(d.description(), d)
        self.devices.currentIndexChanged.connect(lambda i: i >= 0 and self.audio_in.setDevice(self.devices.itemData(i)))
        self.timer = QLabel("0:00")
        f = self.timer.font(); f.setPointSize(26); self.timer.setFont(f)
        self.timer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info = QLabel("Press record to start")
        self.info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.btn = QPushButton("● Record")
        self.btn.clicked.connect(self._toggle)
        self.transcribe = QCheckBox("Transcribe after saving")
        self.transcribe.setChecked(can_transcribe)
        self.transcribe.setEnabled(can_transcribe)
        if not can_transcribe:
            self.transcribe.setToolTip("pip install faster-whisper")
        self.box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.box.button(QDialogButtonBox.StandardButton.Save).setEnabled(False)
        self.box.accepted.connect(self.accept); self.box.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        for w in (self.devices, self.timer, self.info, self.btn, self.transcribe, self.box):
            lay.addWidget(w)

    def _toggle(self):
        if self.rec.recorderState() == self._Rec.RecorderState.RecordingState:
            self.rec.stop()
        else:
            self.rec.record()

    def _state(self, st):
        rec = st == self._Rec.RecorderState.RecordingState
        self.btn.setText("■ Stop" if rec else "● Record")
        if rec:
            self.info.setText("Recording…")
        elif self.rec.duration() > 0:
            self.info.setText("Recorded. Save to insert.")
            loc = self.rec.actualLocation()
            if loc.isLocalFile():
                self.path = loc.toLocalFile()
            self.box.button(QDialogButtonBox.StandardButton.Save).setEnabled(True)

    def done(self, r):  # noqa: D401
        if self.rec.recorderState() == self._Rec.RecorderState.RecordingState:
            self.rec.stop()
        super().done(r)


# ===========================================================================
# Sketch canvas / image markup
# ===========================================================================
class SketchCanvas(QWidget):
    def __init__(self, base: Optional[QImage] = None, parent=None):
        super().__init__(parent)
        self.base = base if base is not None and not base.isNull() else None
        if self.base:
            sc = min(1.0, 960 / self.base.width(), 600 / self.base.height())
            self.disp = QSize(max(60, int(self.base.width() * sc)), max(60, int(self.base.height() * sc)))
        else:
            self.disp = QSize(880, 520)
        self.setFixedSize(self.disp)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.items: list[dict] = []
        self.redo_stack: list[dict] = []
        self.cur: Optional[dict] = None
        self.tool, self.color, self.pen_w, self.bg = "pen", QColor("#e5484d"), 4, QColor("white")

    # ---- drawing ----
    def _draw_item(self, p: QPainter, it: dict) -> None:
        t, col, w, pts = it["tool"], QColor(it["color"]), it["w"], it["pts"]
        if t == "highlighter":
            col.setAlpha(90)
            pen = QPen(col, w * 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin)
        else:
            pen = QPen(col, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen); p.setBrush(Qt.BrushStyle.NoBrush)
        if t in ("pen", "highlighter"):
            if len(pts) == 1:
                p.drawPoint(pts[0])
            else:
                path = QPainterPath(pts[0])
                for q in pts[1:]:
                    path.lineTo(q)
                p.drawPath(path)
        elif t in ("line", "arrow"):
            a, b = pts[0], pts[-1]
            p.drawLine(a, b)
            if t == "arrow" and a != b:
                ang, size = math.atan2(b.y() - a.y(), b.x() - a.x()), 10 + w * 2
                head = QPolygonF([b, QPointF(b.x() - size * math.cos(ang - 0.45), b.y() - size * math.sin(ang - 0.45)),
                                  QPointF(b.x() - size * math.cos(ang + 0.45), b.y() - size * math.sin(ang + 0.45))])
                p.setBrush(col); p.drawPolygon(head)
        elif t == "rect":
            p.drawRect(QRectF(pts[0], pts[-1]).normalized())
        elif t == "ellipse":
            p.drawEllipse(QRectF(pts[0], pts[-1]).normalized())
        elif t == "text":
            f = QFont(); f.setPointSizeF(10 + w * 2); p.setFont(f)
            p.drawText(pts[0], it["text"])

    def _render(self, p: QPainter, export: bool = False) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 0, self.disp.width(), self.disp.height())
        if self.base:
            p.drawImage(rect, self.base)
        elif self.bg.alpha() > 0:
            p.fillRect(rect, self.bg)
        elif not export:
            p.fillRect(rect, QColor("#e9ebef"))
        for it in self.items + ([self.cur] if self.cur else []):
            self._draw_item(p, it)

    def paintEvent(self, _e):  # noqa: N802
        p = QPainter(self)
        self._render(p)

    def export_image(self) -> QImage:
        tgt = self.base.size() if self.base else self.disp
        img = QImage(tgt, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.scale(tgt.width() / self.disp.width(), tgt.height() / self.disp.height())
        self._render(p, export=True)
        p.end()
        return img

    # ---- interaction ----
    def _hit(self, it: dict, pos: QPointF) -> bool:
        m = it["w"] + 8
        if it["tool"] in ("pen", "highlighter"):
            return any(abs(q.x() - pos.x()) < m and abs(q.y() - pos.y()) < m for q in it["pts"])
        xs, ys = [q.x() for q in it["pts"]], [q.y() for q in it["pts"]]
        extra = 40 if it["tool"] == "text" else 0
        return QRectF(min(xs) - m, min(ys) - m - extra, max(xs) - min(xs) + 2 * m + extra * 3,
                      max(ys) - min(ys) + 2 * m + extra).contains(pos)

    def _erase(self, pos: QPointF) -> None:
        for it in reversed(self.items):
            if self._hit(it, pos):
                self.items.remove(it)
                self.update()
                break

    def mousePressEvent(self, e):  # noqa: N802
        if e.button() != Qt.MouseButton.LeftButton:
            return
        pos = e.position()
        if self.tool == "eraser":
            return self._erase(pos)
        if self.tool == "text":
            txt, ok = QInputDialog.getText(self, "Text", "Label:")
            if ok and txt:
                self.items.append({"tool": "text", "color": QColor(self.color), "w": self.pen_w, "pts": [pos], "text": txt})
                self.redo_stack.clear(); self.update()
            return
        self.cur = {"tool": self.tool, "color": QColor(self.color), "w": self.pen_w, "pts": [pos], "text": ""}

    def mouseMoveEvent(self, e):  # noqa: N802
        pos = e.position()
        if self.tool == "eraser" and e.buttons() & Qt.MouseButton.LeftButton:
            return self._erase(pos)
        if self.cur:
            if self.cur["tool"] in ("pen", "highlighter"):
                self.cur["pts"].append(pos)
            else:
                self.cur["pts"] = [self.cur["pts"][0], pos]
            self.update()

    def mouseReleaseEvent(self, _e):  # noqa: N802
        if self.cur:
            self.items.append(self.cur); self.cur = None; self.redo_stack.clear(); self.update()

    def undo(self):
        if self.items:
            self.redo_stack.append(self.items.pop()); self.update()

    def redo(self):
        if self.redo_stack:
            self.items.append(self.redo_stack.pop()); self.update()

    def clear(self):
        self.items.clear(); self.redo_stack.clear(); self.update()


class SketchDialog(QDialog):
    def __init__(self, parent=None, base: Optional[QImage] = None):
        super().__init__(parent)
        self.setWindowTitle("Annotate image" if base is not None else "Sketch")
        self.canvas = SketchCanvas(base)
        tools = QComboBox()
        for label, key in (("Pen", "pen"), ("Highlighter", "highlighter"), ("Line", "line"), ("Arrow", "arrow"),
                           ("Rectangle", "rect"), ("Ellipse", "ellipse"), ("Text", "text"), ("Eraser (object)", "eraser")):
            tools.addItem(label, key)
        tools.currentIndexChanged.connect(lambda i: setattr(self.canvas, "tool", tools.itemData(i)))
        self.color_btn = QPushButton("Colour")
        self.color_btn.clicked.connect(self._pick)
        self._paint_color_btn()
        width = QSpinBox(); width.setRange(1, 40); width.setValue(4); width.setPrefix("Size ")
        width.valueChanged.connect(lambda v: setattr(self.canvas, "pen_w", v))
        bar = QHBoxLayout()
        for w in (tools, self.color_btn, width):
            bar.addWidget(w)
        for text, fn in (("Undo", self.canvas.undo), ("Redo", self.canvas.redo), ("Clear", self.canvas.clear)):
            b = QPushButton(text); b.clicked.connect(fn); bar.addWidget(b)
        if base is None:
            bg = QComboBox(); bg.addItems(["White", "Transparent", "Dark"])
            bg.currentIndexChanged.connect(self._bg)
            bar.addWidget(bg)
        bar.addStretch(1)
        scroll = QScrollArea(); scroll.setWidget(self.canvas); scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept); box.rejected.connect(self.reject)
        lay = QVBoxLayout(self); lay.addLayout(bar); lay.addWidget(scroll, 1); lay.addWidget(box)
        self.resize(min(1040, self.canvas.width() + 60), min(760, self.canvas.height() + 130))

    def _paint_color_btn(self):
        self.color_btn.setStyleSheet(f"QPushButton {{ border-left: 14px solid {self.canvas.color.name()}; }}")

    def _pick(self):
        c = QColorDialog.getColor(self.canvas.color, self, "Colour")
        if c.isValid():
            self.canvas.color = c; self._paint_color_btn()

    def _bg(self, i):
        self.canvas.bg = [QColor("white"), QColor(0, 0, 0, 0), QColor("#1f2430")][i]; self.canvas.update()

    def image(self) -> QImage:
        return self.canvas.export_image()


# ===========================================================================
# Find & replace bar
# ===========================================================================
class FindBar(QWidget):
    def __init__(self, editor: QTextEdit, parent=None):
        super().__init__(parent)
        self.ed = editor
        self.find = QLineEdit(); self.find.setPlaceholderText("Find")
        self.repl = QLineEdit(); self.repl.setPlaceholderText("Replace with")
        self.case = QCheckBox("Aa"); self.case.setToolTip("Match case")
        self.count = QLabel("")
        prev, nxt = QToolButton(), QToolButton(); prev.setText("↑"); nxt.setText("↓")
        rep, rall = QPushButton("Replace"), QPushButton("All")
        close = QToolButton(); close.setText("✕")
        prev.clicked.connect(lambda: self.step(True)); nxt.clicked.connect(lambda: self.step(False))
        rep.clicked.connect(self.replace_one); rall.clicked.connect(self.replace_all)
        close.clicked.connect(self.close_bar)
        self.find.textChanged.connect(self._highlight)
        self.find.returnPressed.connect(lambda: self.step(False))
        self.case.toggled.connect(self._highlight)
        self.repl.returnPressed.connect(self.replace_one)
        lay = QHBoxLayout(self); lay.setContentsMargins(10, 4, 10, 4)
        for w in (self.find, prev, nxt, self.case, self.count, self.repl, rep, rall, close):
            lay.addWidget(w, 2 if w in (self.find, self.repl) else 0)
        self.hide()

    def _flags(self):
        return QTextDocument.FindFlag.FindCaseSensitively if self.case.isChecked() else QTextDocument.FindFlag(0)

    def open_bar(self, replace: bool = False) -> None:
        sel = self.ed.textCursor().selectedText()
        if sel and "\u2029" not in sel:
            self.find.setText(sel)
        self.show(); self.repl.setVisible(True)
        (self.repl if replace else self.find).setFocus(); self.find.selectAll(); self._highlight()

    def close_bar(self) -> None:
        self.hide(); self.ed.setExtraSelections([]); self.ed.setFocus()

    def _highlight(self) -> None:
        t, doc, sels, n = self.find.text(), self.ed.document(), [], 0
        if t:
            c = QTextCursor(doc)
            while n < 2000:
                c = doc.find(t, c, self._flags())
                if c.isNull():
                    break
                n += 1
                if n <= 400:
                    s = QTextEdit.ExtraSelection(); s.cursor = QTextCursor(c)
                    s.format.setBackground(QColor(255, 213, 0, 120)); sels.append(s)
        self.ed.setExtraSelections(sels)
        self.count.setText(f"{n}{'+' if n >= 2000 else ''} found" if t else "")

    def step(self, backward: bool) -> None:
        t = self.find.text()
        if not t:
            return
        fl = self._flags() | (QTextDocument.FindFlag.FindBackward if backward else QTextDocument.FindFlag(0))
        if not self.ed.find(t, fl):
            c = self.ed.textCursor()
            c.movePosition(QTextCursor.MoveOperation.End if backward else QTextCursor.MoveOperation.Start)
            self.ed.setTextCursor(c)
            self.ed.find(t, fl)

    def replace_one(self) -> None:
        t, c = self.find.text(), self.ed.textCursor()
        sel = c.selectedText()
        if t and c.hasSelection() and (sel == t if self.case.isChecked() else sel.lower() == t.lower()):
            c.insertText(self.repl.text())
        self.step(False); self._highlight()

    def replace_all(self) -> None:
        t, doc = self.find.text(), self.ed.document()
        if not t:
            return
        c = QTextCursor(doc); c.beginEditBlock(); n = 0
        cur = QTextCursor(doc)
        while True:
            cur = doc.find(t, cur, self._flags())
            if cur.isNull():
                break
            cur.insertText(self.repl.text()); n += 1
        c.endEditBlock()
        self.count.setText(f"{n} replaced"); self.ed.setExtraSelections([])

    def keyPressEvent(self, e):  # noqa: N802
        if e.key() == Qt.Key.Key_Escape:
            self.close_bar()
        else:
            super().keyPressEvent(e)


# ===========================================================================
# Block drag handle
# ===========================================================================
class BlockHandle(QLabel):
    pressed = Signal()
    dragged = Signal(QPoint)
    released = Signal(QPoint)

    def __init__(self, parent=None):
        super().__init__("⠿", parent)
        self.setFixedSize(20, 24)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setToolTip("Drag to move block (Alt+Shift+↑/↓)")
        self._down = False
        self.hide()

    def mousePressEvent(self, e):  # noqa: N802
        self._down = True; self.pressed.emit()

    def mouseMoveEvent(self, e):  # noqa: N802
        if self._down:
            self.dragged.emit(e.globalPosition().toPoint())

    def mouseReleaseEvent(self, e):  # noqa: N802
        if self._down:
            self._down = False; self.released.emit(e.globalPosition().toPoint())


# ===========================================================================
# RichTextEdit — the contentEditable surface
# ===========================================================================
SLASH_COMMANDS = [
    ("Text", "paragraph plain", "p"), ("Heading 1", "h1 title", "h1"), ("Heading 2", "h2", "h2"),
    ("Heading 3", "h3", "h3"), ("Bulleted list", "ul bullet", "ul"), ("Numbered list", "ol", "ol"),
    ("To-do list", "task check todo", "task"), ("Quote", "blockquote", "quote"),
    ("Code block", "pre code", "code"), ("Divider", "hr rule", "hr"), ("Table", "grid", "table"),
    ("Toggle", "collapse fold details", "toggle"), ("Callout · info", "note tip", "callout"),
    ("Callout · warning", "caution", "warning"), ("Callout · success", "done", "success"),
    ("Callout · danger", "error alert", "danger"), ("Page link", "wiki mention", "wikilink"),
    ("Image", "picture photo", "image"), ("Attachment", "file audio video pdf", "attach"),
    ("Voice note", "record audio mic", "voice"), ("Sketch", "draw canvas", "sketch"),
    ("Web clip", "url page article", "clip"),
]
_ORDERED_STYLES = {QTextListFormat.Style.ListDecimal, QTextListFormat.Style.ListLowerAlpha,
                   QTextListFormat.Style.ListLowerRoman}
_NO_MARK = QTextBlockFormat.MarkerType.NoMarker


class RichTextEdit(QTextEdit):
    wikiLinkClicked = Signal(str)     # note id, or "?Title" for unresolved links
    assetRequested = Signal(str)      # asset filename (attachment card clicked)
    commentRequested = Signal()
    edited = Signal()
    status = Signal(str)
    assetTextReady = Signal(str)      # OCR / transcript / pdf text stored for this asset

    def __init__(self, store: Optional[LocalStore] = None, parent=None):
        super().__init__(parent)
        self.store = store or LocalStore()
        self.note_id = ""
        self.wiki_candidates: Optional[Callable[[], list[tuple[str, str]]]] = None
        self.wiki_resolver: Optional[Callable[[str], Optional[tuple[str, str]]]] = None
        self.wiki_creator: Optional[Callable[[str], Optional[tuple[str, str]]]] = None
        self.max_image_width = 760
        self._doc = AssetDocument(self.store, self)
        self.setDocument(self._doc)
        self.setAcceptRichText(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setTabStopDistance(32)
        self._doc.setDocumentMargin(8)
        self.setViewportMargins(30, 0, 0, 0)
        self.setPlaceholderText("Type '/' for commands, '[[' to link a page…")
        self._highlighter = CodeHighlighter(self._doc)
        self._mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()
        self._decoders: list[PeakDecoder] = []
        self._slash = self._make_popup("slashMenu")
        self._wikipop = self._make_popup("slashMenu")
        self._wiki_start = 0
        # block drag handle
        self._handle = BlockHandle(self)
        self._indicator = QFrame(self.viewport()); self._indicator.setFixedHeight(2)
        self._indicator.setStyleSheet("background:#3b82f6;"); self._indicator.hide()
        self._hover_pos, self._drag_src, self._drop, self._dragging = 0, 0, None, False
        self._handle.pressed.connect(self._drag_start)
        self._handle.dragged.connect(self._drag_move)
        self._handle.released.connect(self._drag_end)
        self.viewport().installEventFilter(self)
        self.viewport().setMouseTracking(True)
        self.setMouseTracking(True)
        self.textChanged.connect(self.edited)

    def _make_popup(self, name: str) -> QListWidget:
        lw = QListWidget(self.viewport())
        lw.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lw.setObjectName(name)
        lw.hide()
        return lw

    # ===================== loading =====================
    def load_html(self, html: str) -> None:
        self.setHtml(self.store.migrate_data_uris(html or "<p></p>", self.note_id))
        self.apply_toggle_states()
        self.document().clearUndoRedoStacks()
        self.document().setModified(False)

    # ===================== toggle blocks =====================
    @staticmethod
    def is_toggle_header(block) -> bool:
        return block.text().startswith((TOGGLE_OPEN, TOGGLE_CLOSED))

    def apply_toggle_states(self) -> None:
        doc, hide_lvl, b = self.document(), None, self.document().begin()
        while b.isValid():
            ind = b.blockFormat().indent()
            if hide_lvl is not None and ind > hide_lvl:
                b.setVisible(False)
            else:
                hide_lvl = None
                b.setVisible(True)
                if b.text().startswith(TOGGLE_CLOSED):
                    hide_lvl = ind
            b = b.next()
        doc.markContentsDirty(0, max(1, doc.characterCount() - 1))
        self.viewport().update()

    def set_toggle(self, header, open_: bool) -> None:
        c = QTextCursor(header)
        c.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        c.movePosition(QTextCursor.MoveOperation.NextCharacter, QTextCursor.MoveMode.KeepAnchor)
        c.insertText("▾" if open_ else "▸")
        self.apply_toggle_states()

    def insert_toggle(self) -> None:
        c = self.textCursor()
        c.beginEditBlock()
        if c.block().text().strip():
            c.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            c.insertBlock(QTextBlockFormat(), QTextCharFormat())
        ind = c.blockFormat().indent()
        c.insertText(TOGGLE_OPEN)
        head_end = c.position()
        bf = QTextBlockFormat(); bf.setIndent(ind + 1)
        c.insertBlock(bf, QTextCharFormat())
        c.setPosition(head_end)
        c.endEditBlock()
        self.setTextCursor(c)

    def insert_toggle_block(self, title: str, body: str, closed: bool = True,
                            cursor: Optional[QTextCursor] = None) -> None:
        c = cursor or QTextCursor(self.textCursor())
        c.beginEditBlock()
        c.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        c.insertBlock(QTextBlockFormat(), QTextCharFormat())
        c.insertText((TOGGLE_CLOSED if closed else TOGGLE_OPEN) + title)
        for para in [p for p in body.strip()[:8000].split("\n") if p.strip()] or [""]:
            bf = QTextBlockFormat(); bf.setIndent(1)
            c.insertBlock(bf, QTextCharFormat())
            c.insertText(para)
        c.endEditBlock()
        self.apply_toggle_states()

    # ===================== block / list commands =====================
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
            if bf.marker() != _NO_MARK:
                return "task"
            return "ol" if lst.format().style() in _ORDERED_STYLES else "ul"
        return "p"

    def _selected_blocks(self):
        c, doc = self.textCursor(), self.document()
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
            bf.setAlignment(b.blockFormat().alignment()); bf.setIndent(b.blockFormat().indent())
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

    @staticmethod
    def _list_style(kind: str, level: int):
        S = QTextListFormat.Style
        seq = ([S.ListDecimal, S.ListLowerAlpha, S.ListLowerRoman] if kind == "ol"
               else [S.ListDisc, S.ListCircle, S.ListSquare])
        return seq[(max(1, level) - 1) % 3]

    def set_list(self, kind: str, toggle: bool = True, checked: bool = False) -> None:
        blocks = self._selected_blocks()
        marker = QTextBlockFormat.MarkerType.Checked if checked else QTextBlockFormat.MarkerType.Unchecked
        c = self.textCursor()
        c.beginEditBlock()
        if toggle and self.block_kind(blocks[0]) == kind:
            for b in blocks:
                if b.textList():
                    b.textList().remove(b)
                bc = QTextCursor(b); bf = bc.blockFormat()
                bf.setIndent(0); bf.setMarker(_NO_MARK); bc.setBlockFormat(bf)
        else:
            fmt = QTextListFormat()
            fmt.setStyle(self._list_style(kind, 1)); fmt.setIndent(1)
            lst = QTextCursor(blocks[0]).createList(fmt)
            for b in blocks[1:]:
                lst.add(b)
            for b in blocks:
                bc = QTextCursor(b); bf = bc.blockFormat()
                bf.setMarker(marker if kind == "task" else _NO_MARK); bc.setBlockFormat(bf)
        c.endEditBlock()

    def _sibling_list(self, first, level: int, style):
        b = first.previous()
        while b.isValid():
            lst = b.textList()
            if not lst:
                break
            li = lst.format().indent()
            if li == level and lst.format().style() == style:
                return lst
            if li < level:
                break
            b = b.previous()
        return None

    def _indent_list(self, blocks, delta: int) -> None:
        first = blocks[0]
        lvl = first.textList().format().indent()
        new = lvl + delta
        c = self.textCursor()
        c.beginEditBlock()
        if new < 1:
            for b in blocks:
                if b.textList():
                    b.textList().remove(b)
                bc = QTextCursor(b); bf = bc.blockFormat()
                bf.setIndent(0); bf.setMarker(_NO_MARK); bc.setBlockFormat(bf)
        else:
            new = min(new, 6)
            style = self._list_style(self.block_kind(first), new)
            sib = self._sibling_list(first, new, style)
            if sib:
                for b in blocks:
                    sib.add(b)
            else:
                nf = QTextListFormat(); nf.setStyle(style); nf.setIndent(new)
                nl = QTextCursor(first).createList(nf)
                for b in blocks[1:]:
                    nl.add(b)
        c.endEditBlock()

    def _handle_tab(self, back: bool) -> bool:
        c, blocks = self.textCursor(), self._selected_blocks()
        if self.block_kind(blocks[0]) == "code" and not back and not c.hasSelection():
            return False
        tbl = c.currentTable()
        if tbl is not None and not blocks[0].textList():
            cell = tbl.cellAt(c)
            r, col = cell.row(), cell.column()
            if back:
                col -= 1
                if col < 0:
                    r, col = r - 1, tbl.columns() - 1
            else:
                col += 1
                if col >= tbl.columns():
                    r, col = r + 1, 0
                    if r >= tbl.rows():
                        tbl.appendRows(1)
            if r >= 0:
                self.setTextCursor(tbl.cellAt(r, col).firstCursorPosition())
            return True
        in_list = [b for b in blocks if b.textList()]
        if in_list:
            self._indent_list(in_list, -1 if back else 1)
            return True
        c.beginEditBlock()
        for b in blocks:
            bc = QTextCursor(b); bf = bc.blockFormat()
            bf.setIndent(max(0, min(8, bf.indent() + (-1 if back else 1)))); bc.setBlockFormat(bf)
        c.endEditBlock()
        return True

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

    def insert_callout(self, kind: str = "info") -> None:
        rgba, icon = CALLOUTS[kind]
        tf = QTextTableFormat()
        tf.setBorder(0); tf.setCellPadding(10); tf.setCellSpacing(0)
        tf.setWidth(QTextLength(QTextLength.Type.PercentageLength, 100))
        t = self.textCursor().insertTable(1, 1, tf)
        cf = QTextTableCellFormat(); cf.setBackground(QColor(*rgba))
        t.cellAt(0, 0).setFormat(cf)
        cc = t.cellAt(0, 0).firstCursorPosition()
        cc.insertText(icon + " ")
        self.setTextCursor(cc)

    # ===================== inline commands =====================
    def toggle_inline(self, what: str) -> None:
        cur, new = self.currentCharFormat(), QTextCharFormat()
        none = QBrush(Qt.BrushStyle.NoBrush)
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
            new.setBackground(none if on else QBrush(QColor(128, 128, 128, 60)))
        elif what == "highlight":
            on = cur.intProperty(UP_HIGHLIGHT) == 1
            new.setProperty(UP_HIGHLIGHT, 0 if on else 1)
            new.setBackground(none if on else QBrush(QColor(255, 220, 0, 110)))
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
            c.insertText(" ", QTextCharFormat())
        self.setTextCursor(c)
        self.setFocus()

    def clear_formatting(self) -> None:
        c = self.textCursor()
        if not c.hasSelection():
            return
        f = QTextCharFormat()
        f.setFontWeight(QFont.Weight.Normal); f.setFontItalic(False); f.setFontUnderline(False)
        f.setFontStrikeOut(False); f.setAnchor(False); f.setAnchorHref(""); f.setAnchorNames([])
        f.setForeground(self.palette().color(QPalette.ColorRole.Text))
        f.setBackground(QBrush(Qt.BrushStyle.NoBrush)); f.setFontFamilies([self.font().family()])
        c.mergeCharFormat(f)

    # ===================== images =====================
    @staticmethod
    def _png(img: QImage) -> bytes:
        buf = QBuffer(); buf.open(QIODevice.OpenModeFlag.WriteOnly); img.save(buf, "PNG")
        return bytes(buf.data())

    def _insert_image_asset(self, fn: str, size: QSize, cursor: Optional[QTextCursor] = None) -> None:
        w = min(size.width(), self.max_image_width)
        f = QTextImageFormat()
        f.setName("asset:" + fn); f.setWidth(w); f.setHeight(size.height() * w / max(1, size.width()))
        (cursor or self.textCursor()).insertImage(f)

    def insert_image_bytes(self, data: bytes, name: str = "image.png", mime: str = "image/png") -> Optional[str]:
        img = QImage.fromData(data)
        if img.isNull():
            return None
        if img.width() > 1600:
            img = img.scaledToWidth(1600, Qt.TransformationMode.SmoothTransformation)
            data, name, mime = self._png(img), "image.png", "image/png"
        fn = self.store.add_asset_bytes(data, name, mime, self.note_id, "image")
        self._insert_image_asset(fn, img.size())
        self._maybe_ocr(fn)
        return fn

    def insert_image(self, img: QImage) -> None:
        if not img.isNull():
            self.insert_image_bytes(self._png(img))

    def insert_image_file(self, path: str) -> None:
        self.insert_image_bytes(Path(path).read_bytes(), Path(path).name, mimetypes.guess_type(path)[0] or "image/png")

    def pick_image(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Insert image", "", "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)")
        for p in paths:
            self.insert_image_file(p)

    def new_sketch(self) -> None:
        dlg = SketchDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.insert_image(dlg.image())

    def annotate_image(self, ic: QTextCursor) -> None:
        fmt = ic.charFormat().toImageFormat()
        name = fmt.name()
        path = self.store.asset_path(name[6:]) if name.startswith("asset:") else Path(name)
        base = QImage(str(path))
        if base.isNull():
            return self.status.emit("Could not load image for annotation")
        dlg = SketchDialog(self, base)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        out = dlg.image()
        fn = self.store.add_asset_bytes(self._png(out), "annotated.png", "image/png", self.note_id, "image")
        f = QTextImageFormat(fmt)
        w = fmt.width() or min(out.width(), self.max_image_width)
        f.setName("asset:" + fn); f.setWidth(w); f.setHeight(w * out.height() / max(1, out.width()))
        ic.setCharFormat(f)
        self._maybe_ocr(fn)

    # ---- OCR / background text extraction ----
    def _maybe_ocr(self, fn: str) -> None:
        if ocr_available():
            self.ocr_now(fn, None)

    def ocr_now(self, fn: str, cursor: Optional[QTextCursor]) -> None:
        if not ocr_available():
            return self.status.emit("OCR unavailable — install tesseract (and optionally pytesseract + Pillow)")
        nid = self.note_id
        row = self.store.asset_row(fn)
        if cursor is not None and row is not None and row["text"]:
            return self.insert_toggle_block("Recognized text", row["text"], True, cursor)

        def done(text):
            if text:
                self.store.set_asset_text(fn, text, "ocr"); self.assetTextReady.emit(fn)
                self.status.emit(f"Text recognized ({len(text)} chars, searchable)")
                if cursor is not None and nid == self.note_id:
                    self.insert_toggle_block("Recognized text", text, True, cursor)
            elif cursor is not None:
                self.status.emit("No text found in image")
        run_job(ocr_image, done, lambda m: self.status.emit("OCR failed: " + m), str(self.store.asset_path(fn)))

    def _text_done(self, fn: str, text: str, kind: str) -> None:
        if text:
            self.store.set_asset_text(fn, text, kind); self.assetTextReady.emit(fn)
            self.status.emit(f"Indexed {len(text)} characters from attachment")

    # ===================== attachments / audio / pdf =====================
    def _insert_card(self, fn: str, kind: str, title: str, subtitle: str, peaks=None, thumb=None,
                     cursor: Optional[QTextCursor] = None, ext: str = "") -> None:
        img = render_card(kind, title, subtitle, peaks, thumb, ext)
        pfn = self.store.add_asset_bytes(self._png(img), "card.png", "image/png", self.note_id, "preview")
        f = QTextImageFormat()
        f.setName("asset:" + pfn); f.setWidth(CARD_W); f.setHeight(CARD_H)
        f.setAnchor(True); f.setAnchorHref("asset:" + fn)
        c = cursor or self.textCursor()
        c.insertImage(f)
        c.insertText(" ", QTextCharFormat())

    def attach_file(self, path: str, transcribe: bool = False) -> None:
        p = Path(path)
        ext = p.suffix.lower()
        fn = self.store.add_asset_file(str(p), self.note_id, "attachment")
        ap, size, cur = self.store.asset_path(fn), _fmt_size(p.stat().st_size), QTextCursor(self.textCursor())
        if ext in AUDIO_EXT:
            self._attach_audio(fn, p.name, cur, size, transcribe)
        elif ext in VIDEO_EXT:
            self._insert_card(fn, "video", p.name, size, cursor=cur, ext=ext)
        elif ext in PDF_EXT:
            self._insert_card(fn, "pdf", p.name, size, thumb=pdf_thumbnail(str(ap)), cursor=cur, ext=ext)
            if pdf_text_available():
                self.status.emit("Extracting PDF text…")
                run_job(pdf_text, lambda t: self._text_done(fn, t, "pdf"),
                        lambda m: self.status.emit("PDF text failed: " + m), str(ap))
            else:
                self.status.emit("Install pypdf to index PDF text")
        else:
            self._insert_card(fn, "file", p.name, size, cursor=cur, ext=ext)

    def _attach_audio(self, fn: str, name: str, cur: QTextCursor, size: str, transcribe: bool) -> None:
        ap = str(self.store.asset_path(fn))
        wp = wav_peaks(ap) if ap.lower().endswith(".wav") else None

        def place(peaks, dur):
            sub = (f"{_fmt_dur(dur)} · " if dur else "") + size
            self._insert_card(fn, "audio", name, sub, peaks, cursor=cur)
            if transcribe:
                self.transcribe_asset(fn, cur)
        if wp:
            place(*wp)
        else:
            dec = PeakDecoder(ap, parent=self)
            self._decoders.append(dec)

            def fin(peaks, dur):
                place(peaks, dur)
                if dec in self._decoders:
                    self._decoders.remove(dec)
                dec.deleteLater()
            dec.done.connect(fin)

    def pick_attachment(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Attach files")
        for p in paths:
            self.attach_file(p)

    def transcribe_asset(self, fn: str, cursor: Optional[QTextCursor] = None) -> None:
        if not whisper_available():
            return self.status.emit("Install faster-whisper to transcribe (pip install faster-whisper)")
        row = self.store.asset_row(fn)
        cur, nid = cursor or QTextCursor(self.textCursor()), self.note_id
        if row is not None and row["text"] and row["kind"] == "transcript":
            return self.insert_toggle_block("Transcript", row["text"], True, cur)
        self.status.emit("Transcribing…")

        def done(text):
            if not text:
                return self.status.emit("No speech detected")
            self.store.set_asset_text(fn, text, "transcript"); self.assetTextReady.emit(fn)
            if nid == self.note_id:
                self.insert_toggle_block("Transcript", text, True, cur)
            self.status.emit("Transcript ready (searchable)")
        run_job(transcribe_audio, done, lambda m: self.status.emit("Transcription failed: " + m),
                str(self.store.asset_path(fn)))

    def record_voice(self) -> None:
        try:
            dlg = VoiceRecorderDialog(self, whisper_available())
        except Exception as exc:
            return self.status.emit(f"Audio recording unavailable: {exc}")
        if dlg.exec() == QDialog.DialogCode.Accepted and Path(dlg.path).exists():
            self.attach_file(dlg.path, transcribe=dlg.transcribe.isChecked())

    # ===================== web clipping =====================
    def clip_url(self, url: Optional[str] = None) -> None:
        if not url:
            url, ok = QInputDialog.getText(self, "Web clip", "Page URL:")
            if not ok or not url.strip():
                return
        url = url.strip()
        if not url.startswith("http"):
            url = "https://" + url
        cur, nid = QTextCursor(self.textCursor()), self.note_id
        self.status.emit("Clipping page…")
        run_job(fetch_clip, lambda r: self._insert_clip(r, url, cur, nid),
                lambda m: self.status.emit("Clip failed: " + m), url)

    def _insert_clip(self, res: dict, url: str, cur: QTextCursor, nid: str) -> None:
        if nid != self.note_id:
            return
        html = res["html"]
        for idx, data, name in res["images"]:
            img = QImage.fromData(data)
            if img.isNull():
                continue
            fn = self.store.add_asset_bytes(data, name, "", nid, "image")
            w = min(img.width(), self.max_image_width)
            html = html.replace(f'src="@@IMG{idx}@@"', f'src="asset:{fn}" width="{w}" height="{int(img.height() * w / img.width())}"')
        html = re.sub(r'<p><img src="@@IMG\d+@@"[^>]*></p>', "", html)
        host = re.sub(r"^https?://([^/]+).*", r"\1", url)
        head = (f"<h2>{_html.escape(res['title'])}</h2><p><i>Clipped from <a href=\"{_html.escape(url)}\">"
                f"{_html.escape(host)}</a> on {date.today():%b %d, %Y}</i></p>")
        cur.beginEditBlock()
        cur.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        cur.insertBlock(QTextBlockFormat(), QTextCharFormat())
        cur.insertHtml(head + html)
        cur.endEditBlock()
        self.status.emit("Page clipped")

    # ===================== clipboard / drop =====================
    def insert_markdown(self, text: str) -> None:
        tmp = QTextDocument(); tmp.setMarkdown(text)
        self.textCursor().insertFragment(QTextDocumentFragment(tmp))

    def canInsertFromMimeData(self, s: QMimeData) -> bool:  # noqa: N802
        return s.hasImage() or s.hasUrls() or super().canInsertFromMimeData(s)

    def insertFromMimeData(self, s: QMimeData) -> None:  # noqa: N802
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
                    path = u.toLocalFile()
                    (self.insert_image_file if Path(path).suffix.lower() in IMAGE_EXT else self.attach_file)(path)
                else:
                    self.add_link(u.toString())
                handled = True
            if handled:
                return
        if s.hasText() and not s.hasHtml():
            text = s.text()
            if re.fullmatch(r"https?://\S+", text.strip()):
                return self.add_link(text.strip())
            if looks_like_markdown(text):
                return self.insert_markdown(text)
        super().insertFromMimeData(s)

    # ===================== popups: slash + wiki =====================
    def _detect_slash(self) -> None:
        c = self.textCursor(); blk = c.block()
        txt = blk.text().replace("\u00a0", " ")
        if c.hasSelection() or self.block_kind(blk) == "code" or not re.fullmatch(r"/[\w-]*", txt):
            return self._slash.hide()
        q = txt[1:].lower()
        items = [s for s in SLASH_COMMANDS if not q or q in s[0].lower() or q in s[1]]
        if not items:
            return self._slash.hide()
        self._fill_popup(self._slash, [(cmd, label) for label, _kw, cmd in items])

    def _fill_popup(self, pop: QListWidget, items: list[tuple[object, str]]) -> None:
        pop.clear()
        for data, label in items:
            it = QListWidgetItem(label); it.setData(Qt.ItemDataRole.UserRole, data); pop.addItem(it)
        pop.setCurrentRow(0)
        r = self.cursorRect()
        pop.setFixedSize(230, min(len(items), 8) * 26 + 6)
        pop.move(r.left(), r.bottom() + 4)
        pop.show(); pop.raise_()

    def _popup_key(self, pop: QListWidget, k, apply) -> bool:
        n = pop.count()
        if k == Qt.Key.Key_Down:
            pop.setCurrentRow((pop.currentRow() + 1) % n)
        elif k == Qt.Key.Key_Up:
            pop.setCurrentRow((pop.currentRow() - 1) % n)
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab):
            apply(pop.currentItem().data(Qt.ItemDataRole.UserRole))
        elif k == Qt.Key.Key_Escape:
            pop.hide()
        else:
            return False
        return True

    def _apply_slash(self, cmd: str) -> None:
        c = self.textCursor()
        c.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        c.removeSelectedText(); self.setTextCursor(c); self._slash.hide()
        table = {"hr": self.insert_divider, "table": self.insert_table, "image": self.pick_image,
                 "attach": self.pick_attachment, "toggle": self.insert_toggle, "voice": self.record_voice,
                 "sketch": self.new_sketch, "clip": self.clip_url, "wikilink": lambda: self.textCursor().insertText("[["),
                 **{k: (lambda k=k: self.insert_callout(k)) for k in CALLOUTS}}
        table.get(cmd, lambda: self.set_block(cmd))()
        self.setFocus()

    def _detect_wiki(self) -> None:
        c = self.textCursor(); blk = c.block()
        if c.hasSelection() or not self.wiki_candidates or self.block_kind(blk) == "code":
            return self._wikipop.hide()
        m = re.search(r"\[\[([^\]\n|]*)$", blk.text()[:c.positionInBlock()])
        if not m:
            return self._wikipop.hide()
        q = m.group(1).strip()
        self._wiki_start = c.position() - len(m.group(0))
        cands = self.wiki_candidates()
        items = [(("id", i, t), t) for i, t in cands if q.lower() in t.lower()][:8]
        if q and self.wiki_creator and not any(t.lower() == q.lower() for _i, t in cands):
            items.append((("new", q, q), f"＋ Create “{q}”"))
        if not items:
            return self._wikipop.hide()
        self._fill_popup(self._wikipop, items)

    def _apply_wiki(self, data) -> None:
        kind, a, b = data
        c = self.textCursor(); end = c.position()
        c.setPosition(self._wiki_start); c.setPosition(end, QTextCursor.MoveMode.KeepAnchor); c.removeSelectedText()
        self._wikipop.hide()
        if kind == "new":
            res = self.wiki_creator(a) if self.wiki_creator else None
            if not res:
                return
            a, b = res
        self.insert_wiki_link(c, a, b)
        self.setTextCursor(c)

    # ===================== wiki links (id based) =====================
    def insert_wiki_link(self, c: QTextCursor, nid: str, title: str, alias: Optional[str] = None,
                         unresolved: bool = False) -> None:
        f = QTextCharFormat()
        f.setAnchor(True); f.setAnchorHref(wiki_href_title(title) if unresolved else wiki_href(nid))
        f.setForeground(QColor("#8b5cf6")); f.setFontUnderline(True)
        if alias:
            f.setAnchorNames(["alias"])
        c.insertText(alias or title, f)
        c.insertText(" ", QTextCharFormat())

    def linkify_wiki(self) -> None:
        """[[Title]] / [[Title|label]] -> anchor wiki:<id> (or wiki:?Title when the page doesn't exist yet)."""
        doc = self.document()
        rx = QRegularExpression(r"\[\[([^\]|]{1,120})(?:\|([^\]]{1,120}))?\]\]")
        cur, edits = QTextCursor(doc), []
        while True:
            cur = doc.find(rx, cur)
            if cur.isNull():
                break
            if cur.charFormat().isAnchor() or self.block_kind(cur.block()) == "code":
                continue
            m = rx.match(cur.selectedText())
            edits.append((cur.selectionStart(), cur.selectionEnd(), m.captured(1).strip(), m.captured(2).strip()))
        if not edits:
            return
        c = QTextCursor(doc)
        c.beginEditBlock()
        for s, e, target, label in reversed(edits):
            c.setPosition(s); c.setPosition(e, QTextCursor.MoveMode.KeepAnchor); c.removeSelectedText()
            res = self.wiki_resolver(target) if self.wiki_resolver else None
            if res:
                self.insert_wiki_link(c, res[0], res[1], alias=label or None)
            else:
                self.insert_wiki_link(c, "", target, alias=label or None, unresolved=True)
        c.endEditBlock()

    def sync_wiki(self, titles: dict[str, str]) -> bool:
        """Refresh link labels after renames and upgrade unresolved links whose page now exists."""
        edits = []
        for fr in iter_fragments(self.document()):
            cf = fr.charFormat()
            href = cf.anchorHref()
            if not href.startswith("wiki:"):
                continue
            val, alias, text = unquote(href[5:]), "alias" in cf.anchorNames(), fr.text()
            s, e = fr.position(), fr.position() + fr.length()
            if val.startswith("?"):
                res = self.wiki_resolver(val[1:]) if self.wiki_resolver else None
                if res:
                    edits.append((s, e, QTextCharFormat(cf), res[0], text if alias else res[1]))
            elif val in titles and not alias and text != titles[val]:
                edits.append((s, e, QTextCharFormat(cf), val, titles[val]))
        if not edits:
            return False
        c = QTextCursor(self.document())
        c.beginEditBlock()
        for s, e, cf, nid, label in reversed(edits):
            cf.setAnchorHref(wiki_href(nid))
            c.setPosition(s); c.setPosition(e, QTextCursor.MoveMode.KeepAnchor)
            c.insertText(label, cf)
        c.endEditBlock()
        return True

    # ===================== comment anchors =====================
    _CMT_BG = QColor(255, 200, 0, 70)

    def tag_comment(self, cid: str) -> bool:
        c = self.textCursor()
        if not c.hasSelection():
            return False
        probe = QTextCursor(self.document()); probe.setPosition(c.selectionStart() + 1)
        names = [n for n in probe.charFormat().anchorNames() if n != f"cmt:{cid}"]
        f = QTextCharFormat()
        f.setAnchor(True); f.setAnchorNames(names + [f"cmt:{cid}"]); f.setBackground(self._CMT_BG)
        c.mergeCharFormat(f)
        return True

    def _comment_frags(self, cid: str):
        name = f"cmt:{cid}"
        return [(fr.position(), fr.position() + fr.length(), fr.charFormat())
                for fr in iter_fragments(self.document()) if name in fr.charFormat().anchorNames()]

    def jump_to_comment(self, cid: str) -> None:
        spans = self._comment_frags(cid)
        if not spans:
            return self.status.emit("Comment anchor no longer exists in the text")
        c = QTextCursor(self.document())
        c.setPosition(spans[0][0]); c.setPosition(spans[-1][1], QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(c); self.ensureCursorVisible(); self.setFocus()

    def set_comment_visual(self, cid: str, on: bool) -> None:
        for s, e, _cf in self._comment_frags(cid):
            c = QTextCursor(self.document()); c.setPosition(s); c.setPosition(e, QTextCursor.MoveMode.KeepAnchor)
            f = QTextCharFormat(); f.setBackground(QBrush(self._CMT_BG) if on else QBrush(Qt.BrushStyle.NoBrush))
            c.mergeCharFormat(f)

    def untag_comment(self, cid: str) -> None:
        name = f"cmt:{cid}"
        for s, e, cf in self._comment_frags(cid):
            c = QTextCursor(self.document()); c.setPosition(s); c.setPosition(e, QTextCursor.MoveMode.KeepAnchor)
            names = [n for n in cf.anchorNames() if n != name]
            f = QTextCharFormat()
            f.setAnchorNames(names); f.setBackground(QBrush(Qt.BrushStyle.NoBrush))
            if not names and not cf.anchorHref():
                f.setAnchor(False)
            c.mergeCharFormat(f)

    # ===================== keyboard =====================
    def _clear_block_text(self) -> None:
        c = self.textCursor()
        c.movePosition(QTextCursor.MoveOperation.StartOfBlock, QTextCursor.MoveMode.KeepAnchor)
        c.removeSelectedText(); self.setTextCursor(c)

    def _space_rule(self) -> bool:
        c = self.textCursor()
        if c.hasSelection() or not c.atBlockEnd() or self.block_kind(c.block()) == "code":
            return False
        t, kind = c.block().text(), None
        if re.fullmatch(r"#{1,3}", t): kind = f"h{len(t)}"
        elif t in ("-", "*", "+"): kind = "ul"
        elif re.fullmatch(r"\d+[.)]", t): kind = "ol"
        elif t == ">": kind = "quote"
        elif t in ("[]", "[ ]", "[x]", "[X]"): kind = "task"
        elif t == ">>": kind = "toggle"
        if not kind:
            return False
        c.beginEditBlock(); self._clear_block_text()
        if kind in ("ul", "ol", "task"):
            self.set_list(kind, toggle=False, checked=t.lower() == "[x]")
        elif kind == "toggle":
            self.insert_toggle()
        else:
            self.set_block(kind)
        c.endEditBlock()
        return True

    def _enter_rule(self) -> bool:
        c = self.textCursor()
        if c.hasSelection():
            return False
        t, kind = c.block().text().strip(), self.block_kind(c.block())
        m = re.fullmatch(r"```([\w+-]*)", t)
        if m and kind != "code":
            self._clear_block_text(); self.set_block("code", m.group(1) or "text"); return True
        if re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", t) and kind == "p":
            self._clear_block_text(); self.insert_divider(); return True
        if not t and kind in ("code", "quote"):
            self.set_block("p"); return True
        return False

    def keyPressEvent(self, e) -> None:  # noqa: N802
        k, mods = e.key(), e.modifiers()
        if self._slash.isVisible() and self._popup_key(self._slash, k, self._apply_slash):
            return
        if self._wikipop.isVisible() and self._popup_key(self._wikipop, k, self._apply_wiki):
            return
        alt, shift, ctrl = (bool(mods & Qt.KeyboardModifier.AltModifier), bool(mods & Qt.KeyboardModifier.ShiftModifier),
                            bool(mods & Qt.KeyboardModifier.ControlModifier))
        if alt and shift and k in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            return self.move_current_block(-1 if k == Qt.Key.Key_Up else 1)
        if k in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab) and not ctrl:
            if self._handle_tab(k == Qt.Key.Key_Backtab or shift):
                return
        if not (ctrl or alt) and k == Qt.Key.Key_Space and self._space_rule():
            return
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not shift:
            if self._enter_rule():
                return
            prev = self.block_kind(self.textCursor().block())
            super().keyPressEvent(e)
            if prev in ("h1", "h2", "h3"):
                self.set_block("p")
            self._detect_slash(); self._detect_wiki()
            return
        super().keyPressEvent(e)
        self._detect_slash(); self._detect_wiki()

    # ===================== mouse / links / focus =====================
    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            pos = e.position().toPoint()
            blk = self.cursorForPosition(pos).block()
            left = self.cursorRect(QTextCursor(blk)).left()
            if blk.blockFormat().marker() != _NO_MARK and left - 38 <= pos.x() < left:
                c = QTextCursor(blk); bf = c.blockFormat()
                chk = bf.marker() == QTextBlockFormat.MarkerType.Checked
                bf.setMarker(QTextBlockFormat.MarkerType.Unchecked if chk else QTextBlockFormat.MarkerType.Checked)
                c.setBlockFormat(bf); e.accept(); return
            if self.is_toggle_header(blk) and left <= pos.x() <= left + 18:
                self.set_toggle(blk, blk.text().startswith(TOGGLE_CLOSED)); e.accept(); return
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        super().mouseReleaseEvent(e)
        if e.button() != Qt.MouseButton.LeftButton or self.textCursor().hasSelection():
            return
        href = self.anchorAt(e.position().toPoint())
        if not href:
            return
        if href.startswith("wiki:"):
            self.wikiLinkClicked.emit(unquote(href[5:]))
        elif href.startswith("asset:"):
            self.assetRequested.emit(href[6:])
        elif e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            QDesktopServices.openUrl(QUrl(href))

    def focusOutEvent(self, e) -> None:  # noqa: N802
        self._slash.hide(); self._wikipop.hide()
        self.linkify_wiki()
        super().focusOutEvent(e)

    # ===================== context menu =====================
    def _image_cursor(self, pos: QPoint) -> Optional[QTextCursor]:
        base = self.cursorForPosition(pos)
        for mv in (QTextCursor.MoveOperation.Right, QTextCursor.MoveOperation.Left):
            c = QTextCursor(base)
            c.movePosition(mv, QTextCursor.MoveMode.KeepAnchor)
            if c.hasSelection() and c.charFormat().isImageFormat():
                return c
        return None

    def contextMenuEvent(self, e) -> None:  # noqa: N802
        menu = self.createStandardContextMenu()
        ic = self._image_cursor(e.pos())
        if self.textCursor().hasSelection():
            menu.addSeparator()
            menu.addAction("Comment on selection", self.commentRequested.emit)
        if ic:
            fmt = ic.charFormat().toImageFormat()
            href = fmt.anchorHref()
            menu.addSeparator()
            if href.startswith("asset:"):               # attachment card
                fn = href[6:]
                ext = Path(fn).suffix.lower()
                menu.addAction("Open", lambda: self.assetRequested.emit(fn))
                if ext in AUDIO_EXT:
                    menu.addAction("Transcribe / insert transcript", lambda: self.transcribe_asset(fn, QTextCursor(ic)))
                row = self.store.asset_row(fn)
                if row is not None and row["text"] and row["kind"] != "transcript":
                    menu.addAction("Insert extracted text below",
                                   lambda: self.insert_toggle_block("Extracted text", row["text"], True, QTextCursor(ic)))
                menu.addAction("Save copy as…", lambda: self._save_asset_as(fn))
            else:                                       # inline picture
                ratio = (fmt.height() / fmt.width()) if fmt.width() else 1
                sub = menu.addMenu("Image size")
                for pct in (25, 50, 75, 100):
                    sub.addAction(f"{pct}%", lambda p=pct: self._resize_image(ic, p, ratio))
                sub.addAction("Custom width…", lambda: self._resize_custom(ic, ratio))
                menu.addAction("Annotate…", lambda: self.annotate_image(ic))
                name = fmt.name()
                if name.startswith("asset:"):
                    menu.addAction("Recognize text (OCR) → insert below", lambda: self.ocr_now(name[6:], QTextCursor(ic)))
                    menu.addAction("Save image as…", lambda: self._save_asset_as(name[6:]))
            menu.addAction("Remove", ic.removeSelectedText)
        menu.exec(e.globalPos())

    def _save_asset_as(self, fn: str) -> None:
        row = self.store.asset_row(fn)
        dest, _ = QFileDialog.getSaveFileName(self, "Save copy", row["orig_name"] if row else fn)
        if dest:
            shutil.copy2(self.store.asset_path(fn), dest)

    def _resize_image(self, c: QTextCursor, pct: int, ratio: float) -> None:
        w = self.max_image_width * pct / 100
        f = QTextImageFormat(c.charFormat().toImageFormat()); f.setWidth(w); f.setHeight(w * ratio)
        c.setCharFormat(f)

    def _resize_custom(self, c: QTextCursor, ratio: float) -> None:
        w, ok = QInputDialog.getInt(self, "Image width", "Pixels:", 400, 16, 4000)
        if ok:
            f = QTextImageFormat(c.charFormat().toImageFormat()); f.setWidth(w); f.setHeight(w * ratio)
            c.setCharFormat(f)

    # ===================== block moving (handle + Alt+Shift+Up/Down) =====================
    def eventFilter(self, obj, ev) -> bool:  # noqa: N802
        if obj is self.viewport() and not self._dragging:
            t = ev.type()
            if t == QEvent.Type.MouseMove:
                self._update_handle(ev.position().toPoint())
            elif t == QEvent.Type.Leave and not self._handle.underMouse():
                self._handle.hide()
        return super().eventFilter(obj, ev)

    def _block_top(self, blk) -> tuple[float, float]:
        r = self.document().documentLayout().blockBoundingRect(blk)
        return r.top() - self.verticalScrollBar().value(), r.height()

    def _update_handle(self, pos: QPoint) -> None:
        blk = self.cursorForPosition(pos).block()
        if not blk.isValid() or not blk.isVisible() or QTextCursor(blk).currentTable() is not None:
            return self._handle.hide()
        top, _h = self._block_top(blk)
        origin = self.viewport().mapTo(self, QPoint(0, int(top)))
        self._handle.move(4, origin.y() + 1)
        self._handle.show(); self._handle.raise_()
        self._hover_pos = blk.position()

    def _group(self, src) -> list:
        grp, lvl = [src], None
        if self.is_toggle_header(src):
            lvl, kind = src.blockFormat().indent(), "t"
        elif src.textList():
            lvl, kind = src.textList().format().indent(), "l"
        if lvl is None:
            return grp
        b = src.next()
        while b.isValid():
            if kind == "t" and b.blockFormat().indent() > lvl:
                grp.append(b)
            elif kind == "l" and b.textList() and b.textList().format().indent() > lvl:
                grp.append(b)
            else:
                break
            b = b.next()
        return grp

    def _drag_start(self) -> None:
        self._dragging, self._drag_src, self._drop = True, self._hover_pos, None

    def _drag_move(self, gpos: QPoint) -> None:
        vp = self.viewport().mapFromGlobal(gpos)
        blk = self.cursorForPosition(QPoint(12, max(0, vp.y()))).block()
        if not blk.isValid():
            return
        top, h = self._block_top(blk)
        after = vp.y() > top + h / 2
        self._drop = (blk.position(), after)
        y = int(top + (h if after else 0))
        self._indicator.setGeometry(0, y, self.viewport().width(), 2)
        self._indicator.show(); self._indicator.raise_()

    def _drag_end(self, _gpos: QPoint) -> None:
        self._indicator.hide()
        self._dragging = False
        if self._drop:
            doc = self.document()
            src, dst = doc.findBlock(self._drag_src), doc.findBlock(self._drop[0])
            grp = self._group(src)
            if dst.position() not in [g.position() for g in grp] and QTextCursor(dst).currentTable() is None:
                self.move_blocks(grp, dst, self._drop[1])
        self._drop = None
        self._handle.hide()

    def move_current_block(self, delta: int) -> None:
        b = self.textCursor().block()
        if QTextCursor(b).currentTable() is not None:
            return
        grp = self._group(b)
        dst = b.previous() if delta < 0 else grp[-1].next()
        if dst.isValid() and QTextCursor(dst).currentTable() is None:
            self.move_blocks(grp, dst, delta > 0)

    def move_blocks(self, srcs: list, dst, after: bool) -> None:
        doc = self.document()
        cur = QTextCursor(doc)
        cur.beginEditBlock()
        data = []
        for i, s in enumerate(srcs):
            s.setUserState(7000 + i)
            c = QTextCursor(s)
            c.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            data.append((s.blockFormat(), s.charFormat(), QTextDocumentFragment(c), not s.text()))
        anchor, place_after = dst, after
        for i, (bf, cf, frag, empty) in enumerate(data):
            c = QTextCursor(anchor)
            if place_after:
                c.movePosition(QTextCursor.MoveOperation.EndOfBlock)
                c.insertBlock()
            else:
                c.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                c.insertBlock()
                c.movePosition(QTextCursor.MoveOperation.PreviousBlock)
            c.setBlockFormat(bf); c.setBlockCharFormat(cf)
            if not empty:
                c.insertFragment(frag)
            c.block().setUserState(9000 + i)
            anchor, place_after = c.block(), True
        olds = []
        b = doc.begin()
        while b.isValid():
            if 7000 <= b.userState() < 7100:
                olds.append(b)
            b = b.next()
        for b in reversed(olds):
            c = QTextCursor(doc)
            if b.next().isValid():
                c.setPosition(b.position()); c.setPosition(b.next().position(), QTextCursor.MoveMode.KeepAnchor)
            else:
                start = b.position() - 1 if b.previous().isValid() else b.position()
                c.setPosition(start); c.setPosition(b.position() + b.length() - 1, QTextCursor.MoveMode.KeepAnchor)
            c.removeSelectedText()
        first_pos, b = None, doc.begin()
        while b.isValid():
            if 9000 <= b.userState() < 9100:
                if first_pos is None:
                    first_pos = b.position()
                b.setUserState(-1)
            b = b.next()
        cur.endEditBlock()
        if first_pos is not None:
            c = QTextCursor(doc); c.setPosition(first_pos); self.setTextCursor(c)
        self.apply_toggle_states()

# ===========================================================================
# p4 — application-facing editor and reusable notes workspace
# ===========================================================================
class ManasEditor(QWidget):
    """Embeddable note editor. Owns no database unless one is supplied."""
    titleChanged = Signal(str)
    contentChanged = Signal(str)
    openDiscussion = Signal()
    toggleNotes = Signal()
    noteSelected = Signal(str)
    openTask = Signal(str)
    importNotes = Signal(list)
    status = Signal(str)

    def __init__(self, store: Optional[LocalStore] = None, parent=None):
        super().__init__(parent)
        self.store = store or LocalStore(parent=self)
        self._owns_store = store is None
        self.note: Optional[Note] = None
        self._notes: list[Note] = []
        self._loading = False
        self.title_edit = QLineEdit(self)
        self.title_edit.setMaxLength(255)
        self.title_edit.setPlaceholderText("Untitled")
        self.title_edit.setObjectName("manasNoteTitle")
        self.editor = RichTextEdit(self.store, self)
        self.find_bar = FindBar(self.editor, self)
        self.mini_player = MiniPlayer(self)
        self._build_ui()
        self.title_edit.textChanged.connect(self._title_edited)
        self.editor.edited.connect(self._body_edited)
        self.editor.status.connect(self.status)
        self.editor.wikiLinkClicked.connect(self.noteSelected)
        self.editor.assetRequested.connect(self._play_asset)
        self.editor.assetTextReady.connect(lambda _fn: self._refresh_search_index())
        self.editor.commentRequested.connect(self.openDiscussion)
        QShortcut(QKeySequence.StandardKey.Find, self, activated=lambda: self.find_bar.open_bar(False))
        QShortcut(QKeySequence("Ctrl+H"), self, activated=lambda: self.find_bar.open_bar(True))
        QShortcut(QKeySequence("Alt+Shift+Up"), self, activated=lambda: self.editor.move_current_block(-1))
        QShortcut(QKeySequence("Alt+Shift+Down"), self, activated=lambda: self.editor.move_current_block(1))
        # macOS-style editing shortcuts, scoped to this editor's subtree.
        # (Save is handled by autosave + the "…" menu — no Cmd+S here so it
        # doesn't clash with the host window's own save shortcut.)
        for key, fn in (
            (QKeySequence.StandardKey.Undo, self.editor.undo),
            (QKeySequence.StandardKey.Redo, self.editor.redo),
            (QKeySequence("Ctrl+N"), self._new_note),
            (QKeySequence("Ctrl+D"), self._duplicate_note),
            (QKeySequence("Ctrl+="), lambda: self._zoom(1)),
            (QKeySequence("Ctrl+-"), lambda: self._zoom(-1)),
            (QKeySequence("Ctrl+0"), lambda: self._zoom(0)),
            (QKeySequence("Ctrl+]"), lambda: self._indent(1)),
            (QKeySequence("Ctrl+["), lambda: self._indent(-1)),
        ):
            sc = QShortcut(key, self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        # autosave: persist shortly after the last edit so notes are never lost
        self._autosave = QTimer(self)
        self._autosave.setSingleShot(True)
        self._autosave.setInterval(800)
        self._autosave.timeout.connect(self._autosave_save)
        self.contentChanged.connect(lambda *_: self._autosave.start())
        self.titleChanged.connect(lambda *_: self._autosave.start())

    def _tbtn(self, glyph: str, tip: str, callback,
              checkable: bool = False) -> QToolButton:
        b = QToolButton(self)
        b.setObjectName("manasTool")
        b.setText(glyph)
        b.setToolTip(tip)
        b.setCheckable(checkable)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setFixedSize(30, 26)
        b.clicked.connect(callback)
        return b

    def _sep(self, vertical: bool = True) -> QFrame:
        s = QFrame(self)
        s.setObjectName("manasSepV" if vertical else "manasSepH")
        return s

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.topbar = QWidget(self); self.topbar.setObjectName("manasTopbar")
        top = QVBoxLayout(self.topbar)
        top.setContentsMargins(10, 4, 10, 4); top.setSpacing(2)

        # row 1 — block types & inline formatting, clean glyphs only
        row1 = QHBoxLayout(); row1.setSpacing(2)
        ed = self.editor
        for glyph, tip, cb in (
            ("¶", "Paragraph", lambda: ed.set_block("p")),
            ("H1", "Heading 1", lambda: ed.set_block("h1")),
            ("H2", "Heading 2", lambda: ed.set_block("h2")),
            ("H3", "Heading 3", lambda: ed.set_block("h3")),
            ("❯", "Quote", lambda: ed.set_block("quote")),
            ("</>", "Code block", lambda: ed.set_block("code")),
        ):
            row1.addWidget(self._tbtn(glyph, tip, cb))
        row1.addWidget(self._sep())
        for glyph, tip, kind in (
            ("B", "Bold", "bold"),
            ("I", "Italic", "italic"),
            ("U", "Underline", "underline"),
            ("S", "Strikethrough", "strike"),
        ):
            row1.addWidget(self._tbtn(glyph, tip,
                                      lambda k=kind: ed.toggle_inline(k)))
        row1.addStretch(1)

        # row 2 — ellipsis overflow for secondary actions, then templates & note
        row2 = QHBoxLayout(); row2.setSpacing(2)
        self.more_button = self._tbtn("…", "More actions", lambda: None)
        spec = [
            ("h", "Insert"),
            ("Image…", ed.pick_image),
            ("Table", ed.insert_table),
            ("To-do list", lambda: ed.set_list("task")),
            ("Sketch", ed.new_sketch),
            ("s",),
            ("Attach file…", ed.pick_attachment),
            ("Record voice", ed.record_voice),
            ("Clip URL", ed.clip_url),
            ("Add link", ed.add_link),
            ("Comment", self.openDiscussion.emit),
            ("Clear formatting", ed.clear_formatting),
            ("s",),
            ("Undo", ed.undo),
            ("Redo", ed.redo),
            ("s",),
            ("Duplicate note", self._duplicate_note),
            ("Export as Markdown…", self._export_md),
            ("s",),
            ("Larger text", lambda: self._zoom(1)),
            ("Smaller text", lambda: self._zoom(-1)),
            ("Actual size", lambda: self._zoom(0)),
            ("s",),
            ("Save", self._save_now),
        ]
        try:
            from components.squircle.menu import SquircleContextMenu
            more = SquircleContextMenu(self.more_button)
            for it in spec:
                if it[0] == "h":
                    more.add_header(it[1])
                elif it[0] == "s":
                    more.add_separator()
                else:
                    more.add_action(it[0], it[1])
            self.more_button.clicked.connect(lambda: more.popup(
                self.more_button.mapToGlobal(
                    QPoint(0, self.more_button.height() + 4))))
        except Exception:  # noqa: BLE001 — squircle unavailable
            more = QMenu(self.more_button)
            for it in spec:
                if it[0] == "h":
                    more.addSection(it[1])
                elif it[0] == "s":
                    more.addSeparator()
                else:
                    more.addAction(it[0], it[1])
            self.more_button.setMenu(more)
            self.more_button.setPopupMode(
                QToolButton.ToolButtonPopupMode.InstantPopup)
        row2.addWidget(self.more_button)
        row2.addWidget(self._sep())
        # template picker
        self.template_button = QToolButton(self)
        self.template_button.setObjectName("manasTool")
        self.template_button.setText("Templates ▾")
        self.template_button.setToolTip("Insert a template")
        self.template_button.setFixedHeight(26)
        menu = QMenu(self.template_button)
        for t in NOTE_TEMPLATES:
            menu.addAction(t["label"], lambda d=t: self._apply_template(d))
        self.template_button.setMenu(menu)
        self.template_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        row2.addWidget(self.template_button)
        row2.addWidget(self._sep())
        # new note + word count + status
        self.new_note_btn = self._tbtn("＋", "New note", self._new_note)
        row2.addWidget(self.new_note_btn)
        self.stats_label = QLabel("", self)
        self.stats_label.setObjectName("manasStats")
        row2.addWidget(self.stats_label)
        row2.addStretch(1)
        self.status_label = QLabel("", self)
        self.status_label.setObjectName("manasStatus")
        row2.addWidget(self.status_label)
        top.addLayout(row1); top.addLayout(row2)
        root.addWidget(self.topbar)

        # title row — the note title stays editable here
        title_row = QHBoxLayout(); title_row.setContentsMargins(12, 6, 12, 0)
        title_row.setSpacing(6)
        title_row.addWidget(self.title_edit, 1)
        root.addLayout(title_row)

        root.addWidget(self.find_bar)
        root.addWidget(self.editor, 1)
        root.addWidget(self.mini_player)
        self.setFocusProxy(self.editor)
        self.setStyleSheet((self.styleSheet() or "") + """
            QWidget#manasNoteTitle, QWidget { border: none; }
            QTextEdit, QPlainTextEdit { border: none; outline: none; }
        """)
        self.status.connect(lambda m: self.status_label.setText(str(m)))
        self.setStyleSheet("""
            QWidget#manasTopbar { background: #ffffff; border-bottom: none; }
            QToolButton#manasTool { border: none; border-radius: 6px; padding: 2px 6px; color: palette(text); }
            QTextEdit, QPlainTextEdit, QAbstractScrollArea, QFrame { border: none; outline: none; }
            QScrollArea, QScrollBar { border: none; background: transparent; }
            QToolButton#manasTool:hover { background: palette(midlight); }
            QToolButton#manasTool:checked { background: palette(highlight); color: palette(highlighted-text); }
            QToolButton#manasTool:disabled { color: palette(disabled, window-text); }
            QFrame#manasSepV { background: palette(mid); max-width: 1px; min-width: 1px; margin: 3px 4px; }
            QLabel#manasStats { color: palette(mid, window-text); font-size: 11px; padding-right: 8px; }
            QLabel#manasStatus { color: palette(mid, window-text); font-size: 11px; padding-left: 8px; }
        """)

    def _title_edited(self, value: str):
        if not self._loading:
            self.titleChanged.emit(value)

    def _body_edited(self):
        if not self._loading:
            self.contentChanged.emit(self.editor.toHtml())
            self._update_metrics()

    def _update_metrics(self):
        text = self.editor.toPlainText()
        words = len(re.findall(r"\b[\w'-]+\b", text, re.UNICODE))
        mins = max(1, int(math.ceil(words / 220))) if words else 0
        self.setToolTip(f"{words:,} words · {mins} min read")
        if hasattr(self, "stats_label"):
            self.stats_label.setText(f"{words:,} words · {mins} min")

    def _refresh_search_index(self):
        if self.note:
            self.note.content_html = self.editor.toHtml()
            self.store.save_note(self.note)

    def _play_asset(self, fn: str):
        row = self.store.asset_row(fn)
        if row is None:
            return self.status.emit("Attachment not found")
        path = self.store.asset_path(fn)
        if not path.exists():
            return self.status.emit("Attachment file is missing")
        if row["mime"].startswith("audio/") or path.suffix.lower() in AUDIO_EXT:
            self.mini_player.play_file(str(path), row["orig_name"])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _apply_template(self, t: dict):
        self._save_now()
        title = (t.get("title") or "New Page")
        html = (t.get("html") or "<p></p>").replace("{{date}}", _now_id("d")[:10])
        n = Note(title=title, content_html=html)
        self.store.save_note(n)
        self._notes = self.store.load_notes()
        self.set_all_notes(self._notes)
        self.set_note(n)
        self.status.emit(f"Template: {t.get('label','')}")

    def _autosave_save(self):
        if self.note is not None and not self._loading:
            self._save_now()

    def _zoom(self, d: int):
        """Ctrl+= / Ctrl+- / Ctrl+0 — scale the editor's base font size."""
        cur = self.editor.font().pointSizeF()
        base = 12.0 if cur <= 0 else cur
        size = {0: 12.0}.get(d, base + d) if d != 0 else 12.0
        # zoom(0) resets; ± steps from current
        if d == 0:
            size = 12.0
        else:
            size = max(9.0, min(36.0, base + d))
        f = QFont(self.editor.font())
        f.setPointSizeF(size)
        self.editor.setFont(f)
        self.editor.document().setDefaultFont(f)

    def _indent(self, d: int):
        doc = self.editor.document()
        cur = QTextCursor(doc)
        cur.beginEditBlock()
        c = self.editor.textCursor()
        first, last = doc.findBlock(c.selectionStart()), doc.findBlock(c.selectionEnd())
        blk = first
        while blk.isValid():
            bc = QTextCursor(blk)
            bf = bc.blockFormat()
            bf.setIndent(max(0, min(8, bf.indent() + d)))
            bc.setBlockFormat(bf)
            if blk == last:
                break
            blk = blk.next()
        cur.endEditBlock()

    def _duplicate_note(self):
        if self.note is None:
            return self._new_note()
        self._save_now()
        n = Note(title=(self.note.title or "Untitled") + " copy",
                 content_html=self.editor.toHtml())
        self.store.save_note(n)
        self._notes = self.store.load_notes()
        self.set_all_notes(self._notes)
        self.set_note(n)
        self.status.emit("Note duplicated")

    def _export_md(self):
        from PySide6.QtWidgets import QFileDialog
        if self.note is None:
            return
        self._save_now()
        name = re.sub(r'[\\/:*?"<>|]+', "_", self.current_title())[:60] or "Note"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export note", f"{name}.md", "Markdown (*.md)")
        if path:
            Path(path).write_text(
                self.editor.document().toMarkdown(), encoding="utf-8")
            self.status.emit("Exported Markdown")

    def _save_now(self):
        if self.note is not None:
            self.note.title = self.current_title()
            self.note.content_html = self.editor.toHtml()
            self.note.updated_at = time.time()
            self.note.rev += 1
            self.store.push_version(self.note)
            self.store.save_note(self.note)
            self.store.flush()
            self.status.emit("Note saved")

    def _new_note(self):
        self._save_now()   # never lose edits on the note being left behind
        n = Note(title="Untitled")
        self.store.save_note(n)
        self._notes = self.store.load_notes()
        self.set_all_notes(self._notes)
        self.set_note(n)
        self.title_edit.setFocus()
        self.status.emit("New note created")

    def _toggle_pin(self):
        if not hasattr(self, "pin_btn"):
            return
        if self.note is None:
            return
        self.note.pinned = not self.note.pinned
        self.store.save_note(self.note)
        if hasattr(self, "pin_btn"):
            self.pin_btn.setChecked(self.note.pinned)
        self.status.emit("Pinned" if self.note.pinned else "Unpinned")

    def _trash_note(self):
        if self.note is None:
            return
        self._save_now()
        self.note.trashed = True
        self.note.trashed_at = time.time()
        self.store.save_note(self.note)
        self.status.emit("Moved to trash")
        nxt = next((n for n in self.store.load_notes() if not n.trashed), None)
        self._notes = self.store.load_notes()
        self.set_all_notes(self._notes)
        self.set_note(nxt)

    def set_all_notes(self, notes: list[Note]):
        self._notes = list(notes or [])
        by_id = {n.id: n for n in self._notes}
        by_title = {n.title.casefold(): n for n in self._notes}
        self.editor.wiki_candidates = lambda: [(n.id, n.title) for n in self._notes if not n.trashed]
        self.editor.wiki_resolver = lambda target: ((by_id[target].id, by_id[target].title) if target in by_id else
            ((by_title[target.casefold()].id, by_title[target.casefold()].title) if target.casefold() in by_title else None))
        self.editor.wiki_creator = self._create_linked_note
        self.editor.sync_wiki({n.id: n.title for n in self._notes})

    def _create_linked_note(self, title: str):
        n = Note(title=title.strip() or "New Page")
        self.store.save_note(n)
        self._notes.append(n)
        self.set_all_notes(self._notes)
        return n.id, n.title

    def set_note(self, note: Optional[Note]):
        self._loading = True
        self.note = note
        self.title_edit.setText(note.title if note else "")
        self.editor.note_id = note.id if note else ""
        self.editor.load_html(note.content_html if note else "<p></p>")
        self._loading = False
        if hasattr(self, "pin_btn"):
            self.pin_btn.setChecked(bool(note and note.pinned))
            self.trash_btn.setEnabled(note is not None and not note.trashed)
        self._update_metrics()

    def current_html(self) -> str:
        return self.editor.toHtml()

    def current_title(self) -> str:
        return self.title_edit.text().strip() or "Untitled"

    def focus_editor(self):
        self.editor.setFocus()

    def closeEvent(self, event):  # noqa: N802
        self.mini_player.stop()
        if self._owns_store:
            self.store.close()
        super().closeEvent(event)


class NotesWorkspace(QWidget):
    """Ready-to-use local notes application, backed by LocalStore."""
    noteCreated = Signal(str)
    noteChanged = Signal(str)
    noteDeleted = Signal(str)
    noteSelected = Signal(str)
    status = Signal(str)

    def __init__(self, store: Optional[LocalStore] = None, parent=None, *, store_path=None,
                 autosave_ms: int = 450, show_trash: bool = False):
        super().__init__(parent)
        self.store = store or LocalStore(store_path, self)
        self._owns_store = store is None
        self._show_trash = show_trash
        self._current_id: Optional[str] = None
        self._dirty = False
        self._build_ui()
        self._autosave = QTimer(self); self._autosave.setSingleShot(True)
        self._autosave.setInterval(max(100, autosave_ms)); self._autosave.timeout.connect(self.save_current)
        self.editor.titleChanged.connect(self._schedule_save)
        self.editor.contentChanged.connect(self._schedule_save)
        self.editor.noteSelected.connect(self.open_note)
        self.editor.status.connect(self.status)
        self.editor.openDiscussion.connect(self._new_comment)
        self.search.textChanged.connect(self.refresh_list)
        self.refresh_list()
        notes = self._visible_notes()
        if notes:
            self.open_note(notes[0].id)
        else:
            self.create_note()

    def _build_ui(self):
        root = QHBoxLayout(self); root.setContentsMargins(8, 8, 8, 8)
        side = QVBoxLayout()
        actions = QHBoxLayout()
        self.new_button = QPushButton("＋ New"); self.new_button.clicked.connect(self.create_note)
        self.template_button = QToolButton(); self.template_button.setText("Templates ▾")
        menu = QMenu(self)
        for t in NOTE_TEMPLATES:
            a = menu.addAction(t["label"]); a.triggered.connect(lambda _=False, tid=t["id"]: self.create_note(tid))
        self.template_button.setMenu(menu); self.template_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.trash_button = QPushButton("Trash"); self.trash_button.setCheckable(True)
        self.trash_button.toggled.connect(self._toggle_trash)
        actions.addWidget(self.new_button); actions.addWidget(self.template_button); actions.addWidget(self.trash_button)
        side.addLayout(actions)
        self.search = QLineEdit(); self.search.setPlaceholderText("Search notes…")
        side.addWidget(self.search)
        self.note_list = QListWidget(); self.note_list.currentItemChanged.connect(self._item_changed)
        side.addWidget(self.note_list, 1)
        self.delete_button = QPushButton("Move to trash"); self.delete_button.clicked.connect(self.trash_current)
        self.restore_button = QPushButton("Restore"); self.restore_button.clicked.connect(self.restore_current)
        side.addWidget(self.delete_button); side.addWidget(self.restore_button)
        self.history_button = QPushButton("Version history"); self.history_button.clicked.connect(self.show_history)
        self.comments_button = QPushButton("Comments"); self.comments_button.clicked.connect(self.show_comments)
        self.links_button = QPushButton("Links & backlinks"); self.links_button.clicked.connect(self.show_links)
        self.pin_button = QPushButton("Pin / unpin"); self.pin_button.clicked.connect(self.toggle_pin)
        self.import_button = QPushButton("Import Markdown…"); self.import_button.clicked.connect(self.import_markdown_files)
        self.export_button = QPushButton("Export Markdown…"); self.export_button.clicked.connect(self.export_current_markdown)
        for w in (self.history_button, self.comments_button, self.links_button, self.pin_button,
                  self.import_button, self.export_button):
            side.addWidget(w)
        left = QWidget(self); left.setLayout(side); left.setMinimumWidth(220); left.setMaximumWidth(340)
        root.addWidget(left)
        self.editor = ManasEditor(self.store, self)
        root.addWidget(self.editor, 1)
        self.status_label = QLabel(""); self.status.connect(self.status_label.setText)
        side.addWidget(self.status_label)

    def _visible_notes(self) -> list[Note]:
        return [n for n in self.store.load_notes() if n.trashed == self._show_trash]

    def refresh_list(self, *_):
        query = self.search.text().strip()
        notes = self._visible_notes()
        if query:
            ids = set(self.store.search(query))
            notes = [n for n in notes if n.id in ids or query.casefold() in n.title.casefold()]
        notes.sort(key=lambda n: (not n.pinned, -n.updated_at))
        self.note_list.blockSignals(True); self.note_list.clear()
        selected = None
        for n in notes:
            item = QListWidgetItem(("📌 " if n.pinned else "") + (n.title or "Untitled"))
            item.setData(Qt.ItemDataRole.UserRole, n.id)
            item.setToolTip(time.strftime("Updated %Y-%m-%d %H:%M", time.localtime(n.updated_at)))
            self.note_list.addItem(item)
            if n.id == self._current_id:
                selected = item
        if selected:
            self.note_list.setCurrentItem(selected)
        self.note_list.blockSignals(False)
        self.editor.set_all_notes(self.store.load_notes())
        self.restore_button.setVisible(self._show_trash)
        self.delete_button.setVisible(not self._show_trash)

    def _item_changed(self, current, _previous):
        if current:
            nid = current.data(Qt.ItemDataRole.UserRole)
            if nid and nid != self._current_id:
                self.save_current()
                self.open_note(nid)

    def open_note(self, note_id: str):
        note = next((n for n in self.store.load_notes() if n.id == note_id), None)
        if note is None:
            return
        self._current_id = note_id
        self.editor.set_all_notes(self.store.load_notes())
        self.editor.set_note(note)
        self.noteSelected.emit(note_id)
        self.note_list.blockSignals(True)
        for i in range(self.note_list.count()):
            it = self.note_list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == note_id:
                self.note_list.setCurrentItem(it); break
        self.note_list.blockSignals(False)

    def _schedule_save(self, *_):
        self._dirty = True
        self._autosave.start()

    def save_current(self):
        if not self._dirty or not self._current_id:
            return
        note = next((n for n in self.store.load_notes() if n.id == self._current_id), None)
        if note is None:
            return
        note.title = self.editor.current_title()
        note.content_html = self.store.migrate_data_uris(self.editor.current_html(), note.id)
        note.updated_at = time.time(); note.rev += 1
        self.store.push_version(note)
        self.store.save_note(note)
        self._dirty = False
        self.noteChanged.emit(note.id)
        self.refresh_list()

    def create_note(self, template_id: str = "blank"):
        self.save_current()
        t = next((x for x in NOTE_TEMPLATES if x["id"] == template_id), NOTE_TEMPLATES[0])
        html = t["html"].replace("{{date}}", date.today().isoformat())
        note = Note(title=t["title"], content_html=html)
        self.store.save_note(note)
        self._current_id = note.id
        self.refresh_list(); self.open_note(note.id)
        self.noteCreated.emit(note.id)
        return note

    def trash_current(self):
        if not self._current_id: return
        n = next((x for x in self.store.load_notes() if x.id == self._current_id), None)
        if n:
            n.trashed = True; n.trashed_at = time.time(); n.updated_at = time.time()
            self.store.save_note(n); self.noteDeleted.emit(n.id)
            self._current_id = None; self.refresh_list()
            notes = self._visible_notes()
            if notes: self.open_note(notes[0].id)
            else: self.editor.set_note(None)

    def restore_current(self):
        if not self._current_id: return
        n = next((x for x in self.store.load_notes() if x.id == self._current_id), None)
        if n:
            n.trashed = False; n.trashed_at = 0; n.updated_at = time.time()
            self.store.save_note(n); self._current_id = None; self.refresh_list()

    def _toggle_trash(self, enabled: bool):
        self.save_current(); self._show_trash = enabled; self._current_id = None
        self.refresh_list(); notes = self._visible_notes()
        if notes: self.open_note(notes[0].id)
        else: self.editor.set_note(None)

    def _new_comment(self):
        c = self.editor.editor.textCursor()
        if not c.hasSelection():
            return self.status.emit("Select text first, then add a comment")
        text, ok = QInputDialog.getMultiLineText(self, "New comment", "Comment:")
        if not ok or not text.strip(): return
        n = next((x for x in self.store.load_notes() if x.id == self._current_id), None)
        if not n: return
        comment = self.store.add_comment(n.id, c.selectedText(), text.strip())
        self.editor.editor.tag_comment(comment.id)
        n.content_html = self.editor.current_html(); n.updated_at = time.time(); n.rev += 1
        self.store.save_note(n); self.status.emit("Comment added")

    def export_current_markdown(self, path: Optional[str] = None):
        n = next((x for x in self.store.load_notes() if x.id == self._current_id), None)
        if not n: return
        path = path or QFileDialog.getSaveFileName(self, "Export Markdown", f"{n.title}.md", "Markdown (*.md)")[0]
        if not path: return
        Path(path).write_text(f"# {n.title}\n\n{html_to_markdown(n.content_html)}", encoding="utf-8")
        self.status.emit(f"Exported {path}")

    def import_markdown_files(self, paths: Optional[list[str]] = None):
        paths = paths or QFileDialog.getOpenFileNames(self, "Import Markdown", "", "Markdown (*.md)")[0]
        made = []
        for path in paths:
            p = Path(path)
            if p.is_file() and p.suffix.lower() == ".md":
                md = p.read_text("utf-8", errors="replace")
                title = md.splitlines()[0].lstrip("# ").strip() if md.strip() else p.stem
                note = Note(title=title or p.stem, content_html=markdown_to_html(md, store=self.store))
                self.store.save_note(note); made.append(note.to_dict())
        if made:
            self.refresh_list(); self.importNotes.emit(made); self.status.emit(f"Imported {len(made)} notes")
        return made

    def toggle_pin(self):
        if not self._current_id: return
        n = self.store.get_note(self._current_id)
        if n:
            n.pinned = not n.pinned; n.updated_at = time.time()
            self.store.save_note(n); self.refresh_list()
            self.status.emit("Note pinned" if n.pinned else "Note unpinned")

    def show_history(self):
        self.save_current()
        if not self._current_id: return
        versions = self.store.list_versions(self._current_id)
        dlg = QDialog(self); dlg.setWindowTitle("Version history"); dlg.resize(760, 520)
        layout = QVBoxLayout(dlg); listing = QListWidget(dlg); preview = QTextBrowser(dlg)
        split = QSplitter(Qt.Orientation.Horizontal, dlg); split.addWidget(listing); split.addWidget(preview)
        layout.addWidget(split, 1)
        for v in versions:
            item = QListWidgetItem(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(v.ts))} · {v.title}")
            item.setData(Qt.ItemDataRole.UserRole, v.id); listing.addItem(item)
        def preview_version(item):
            v = next((x for x in versions if x.id == item.data(Qt.ItemDataRole.UserRole)), None)
            if v: preview.setHtml(v.content_html)
        listing.currentItemChanged.connect(lambda cur, _old: cur and preview_version(cur))
        if listing.count(): listing.setCurrentRow(0)
        row = QHBoxLayout(); restore = QPushButton("Restore selected version"); close = QPushButton("Close")
        row.addWidget(restore); row.addStretch(1); row.addWidget(close); layout.addLayout(row)
        def do_restore():
            item = listing.currentItem()
            if not item: return
            v = next((x for x in versions if x.id == item.data(Qt.ItemDataRole.UserRole)), None)
            if not v: return
            n = self.store.get_note(self._current_id)
            if not n: return
            self.store.push_version(n)
            n.title, n.content_html = v.title, v.content_html
            n.updated_at = time.time(); n.rev += 1; self.store.save_note(n)
            self.open_note(n.id); self.status.emit("Version restored"); dlg.accept()
        restore.clicked.connect(do_restore); close.clicked.connect(dlg.reject)
        dlg.exec()

    def show_comments(self):
        if not self._current_id: return
        comments = self.store.list_comments(self._current_id)
        dlg = QDialog(self); dlg.setWindowTitle("Comments"); dlg.resize(620, 420)
        layout = QVBoxLayout(dlg); listing = QListWidget(dlg); layout.addWidget(listing, 1)
        def label(c):
            state = "Resolved" if c.resolved else "Open"
            return f"{state} · {time.strftime('%Y-%m-%d %H:%M', time.localtime(c.ts))} · {c.text[:100]}"
        for c in comments:
            item = QListWidgetItem(label(c)); item.setData(Qt.ItemDataRole.UserRole, c.id); listing.addItem(item)
        row = QHBoxLayout(); jump = QPushButton("Jump to anchor"); resolve = QPushButton("Resolve / reopen")
        delete = QPushButton("Delete"); close = QPushButton("Close")
        for w in (jump, resolve, delete): row.addWidget(w)
        row.addStretch(1); row.addWidget(close); layout.addLayout(row)
        def selected():
            item = listing.currentItem()
            return next((c for c in comments if item and c.id == item.data(Qt.ItemDataRole.UserRole)), None)
        def jump_to():
            c = selected()
            if c: dlg.accept(); self.editor.editor.jump_to_comment(c.id)
        def toggle_resolved():
            c = selected()
            if c:
                self.store.resolve_comment(c.note_id, c.id, not c.resolved)
                c.resolved = not c.resolved
                listing.currentItem().setText(label(c))
        def delete_comment():
            c = selected()
            if c:
                self.editor.editor.untag_comment(c.id)
                self.store.delete_comment(c.note_id, c.id)
                comments.remove(c); listing.takeItem(listing.currentRow())
                n = self.store.get_note(c.note_id)
                if n: n.content_html = self.editor.current_html(); self.store.save_note(n)
        jump.clicked.connect(jump_to); resolve.clicked.connect(toggle_resolved)
        delete.clicked.connect(delete_comment); close.clicked.connect(dlg.reject)
        dlg.exec()

    def show_links(self):
        if not self._current_id: return
        notes = self.store.load_notes(); note = self.store.get_note(self._current_id)
        if not note: return
        outgoing = outgoing_links(notes, note); incoming = backlinks_for(notes, note)
        dlg = QDialog(self); dlg.setWindowTitle("Links and backlinks"); dlg.resize(560, 420)
        layout = QVBoxLayout(dlg); view = QTextBrowser(dlg)
        rows = ["<h3>Outgoing links</h3><ul>"]
        for target, linked in outgoing:
            rows.append(f"<li>{_html.escape(target)} → {_html.escape(linked.title if linked else 'Unresolved')}</li>")
        rows.append("</ul><h3>Backlinks</h3><ul>")
        for linked in incoming:
            rows.append(f"<li>{_html.escape(linked.title)}</li>")
        rows.append("</ul>")
        view.setHtml("".join(rows)); layout.addWidget(view, 1)
        close = QPushButton("Close"); close.clicked.connect(dlg.accept); layout.addWidget(close)
        dlg.exec()

    def closeEvent(self, event):  # noqa: N802
        self._autosave.stop(); self.save_current()
        if self._owns_store: self.store.close()
        super().closeEvent(event)
