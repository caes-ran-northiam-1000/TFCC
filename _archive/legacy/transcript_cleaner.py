"""TFCC Studio: fetch a YouTube transcript, clean it into readable text, and cite it.

The Qt-free logic lives in tfcc_core.py. This file is only the interface."""

import os
import sys
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QThread,
    Qt,
    QStandardPaths,
    QSize,
    QTimer,
    Signal,
)

# rama_shell_v4 is not part of this project. Set RAMA_SHELL_SRC to the folder
# that contains it, or place it beside this file.
_RAMA_SRC = os.environ.get("RAMA_SHELL_SRC")
if _RAMA_SRC and Path(_RAMA_SRC).is_dir() and _RAMA_SRC not in sys.path:
    sys.path.insert(0, _RAMA_SRC)

from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextOption,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QStyledItemDelegate,
    QPlainTextEdit,
    QTextBrowser,
    QTextEdit,
    QPushButton,
    QSplitter,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from tfcc_core import (
    HistoryStore,
    build_citation,
    choose_transcript,
    citation_for_format,
    clean_transcript,
    extract_video_id,
    fetch_oembed,
    note_targets_input,
    transcript_to_meta,
    _slug,
    SAMPLE,
)

from rama_shell_v4 import AppShell, IconButton, run


class _TranscriptFetch(QThread):
    """Fetch a YouTube transcript and its metadata off the UI thread.

    The thread has no parent, so closing or cancelling the dialog cannot destroy
    it while it runs. Call cancel() to stop it at its next checkpoint. A network
    call already in progress finishes first.
    """

    done = Signal(dict)  # meta: text, segments, title, author, url, transcript_type, language
    failed = Signal(str)

    def __init__(self, source: str):
        super().__init__()
        self.source = source
        self.video_id = extract_video_id(source) or ""
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            if not self.video_id:
                # Master engine: any URL, file, feed, or pasted text.
                if self._cancelled:
                    return
                from tfcc_core import fetch_any
                meta = fetch_any(self.source)
                if not self._cancelled:
                    self.done.emit(meta)
                return
            from youtube_transcript_api import YouTubeTranscriptApi

            listing = YouTubeTranscriptApi().list(self.video_id)
            if self._cancelled:
                return
            track, kind = choose_transcript(listing)
            language = str(getattr(track, "language_code", "") or "")
            snippets = track.fetch()
            if self._cancelled:
                return
            meta = transcript_to_meta(snippets, self.video_id, kind, language)
            meta.update(fetch_oembed(self.video_id))
            if not self._cancelled:
                self.done.emit(meta)
        except Exception as exc:  # noqa: BLE001 - surface any failure to the UI
            if not self._cancelled:
                self.failed.emit(str(exc))


class _NoteDelegate(QStyledItemDelegate):
    """Rounded note cards: wrapped title (max 2 rows) + muted meta line."""

    MAX_ROWS = 2

    def __init__(self, ui, parent=None):
        super().__init__(parent)
        self.ui = ui
        self._cache: dict = {}

    def _text_width(self, option) -> int:
        view = option.widget
        if view is not None and view.viewport() is not None:
            return max(60, view.viewport().width() - self.ui.s(34))
        return 220

    def _meta_font(self, font):
        meta = QFont(font)
        size = meta.pointSizeF()
        meta.setPointSizeF(size * 0.82 if size > 0 else meta.pixelSize() * 0.82)
        return meta

    def _document(self, text: str, width: int, font, color: str) -> QTextDocument:
        """Wrapped, clipped title document. Cached: sizeHint and paint both ask for it."""
        key = (text, width, font.toString(), color)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        if len(self._cache) > 512:
            self._cache.clear()

        doc = QTextDocument()
        doc.setDefaultFont(font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        option.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        doc.setDefaultTextOption(option)
        doc.setTextWidth(width)
        doc.setPlainText(text)
        # Clip to MAX_ROWS lines by dropping trailing words.
        while doc.lineCount() > self.MAX_ROWS:
            current = doc.toPlainText()
            base = current[:-2] if current.endswith(" …") else current
            if " " not in base:
                break
            cut = base.rsplit(" ", 1)[0].rstrip("…")
            if not cut or cut == base:
                break
            doc.setPlainText(cut + " …")
        # setDefaultStyleSheet only affects HTML, so colour the characters directly.
        # This runs after clipping, because setPlainText resets character formats.
        cursor = QTextCursor(doc)
        cursor.select(QTextCursor.SelectionType.Document)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        cursor.mergeCharFormat(fmt)

        self._cache[key] = doc
        return doc

    def _metrics(self, option, index):
        """Return (title_doc, meta_text, content_height, pill_height)."""
        c = self.ui.colors
        width = self._text_width(option)
        title = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        meta = str(index.data(Qt.ItemDataRole.UserRole + 1) or "")

        title_doc = self._document(title, width, option.font, c["text"])
        title_h = title_doc.size().height()

        meta_h = 0.0
        meta_elided = ""
        if meta:
            meta_font = self._meta_font(option.font)
            meta_elided = QFontMetrics(meta_font).elidedText(
                meta, Qt.TextElideMode.ElideRight, width
            )
            meta_h = QFontMetrics(meta_font).height()

        gap = self.ui.s(4) if meta else 0
        content_h = title_h + gap + meta_h
        pill_h = content_h + 2 * self.ui.s(6)
        return title_doc, meta_elided, meta_font if meta else None, content_h, pill_h, gap

    def sizeHint(self, option, index):
        *_, pill_h, _gap = self._metrics(option, index)
        # pill + 3px top inset + ~30px separation below
        return QSize(self._text_width(option), int(pill_h) + self.ui.s(33))

    def paint(self, painter, option, index) -> None:
        (title_doc, meta_text, meta_font,
         _content_h, pill_h, gap) = self._metrics(option, index)

        painter.save()
        c = self.ui.colors
        inset = 3
        rect = QRectF(
            option.rect.left() + inset,
            option.rect.top() + inset,
            option.rect.width() - 2 * inset,
            pill_h,
        )
        path = QPainterPath()
        path.addRoundedRect(rect, self.ui.s(10), self.ui.s(10))

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected:
            fill = QColor(c["accent"])
            fill.setAlpha(70)
        elif hovered:
            fill = QColor(c["hover"])
        else:
            fill = QColor(c["card"])
        painter.fillPath(path, fill)

        x = option.rect.left() + self.ui.s(14)
        y = option.rect.top() + inset + self.ui.s(6)
        painter.translate(x, y)
        title_doc.drawContents(painter)
        painter.translate(-x, -y)

        if meta_text:
            meta_color = c["accent_text"] if selected else c["muted"]
            painter.setPen(QColor(meta_color))
            painter.setFont(meta_font)
            meta_y = y + title_doc.size().height() + gap
            meta_h = QFontMetrics(meta_font).height()
            painter.drawText(
                QRectF(x, meta_y, self._text_width(option), meta_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                meta_text,
            )
        painter.restore()


class _SquircleCard(QWidget):
    """Theme-aware card painted as a squircle with a chunky border."""

    def __init__(self, ui, parent=None):
        super().__init__(parent)
        self.ui = ui
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        ui.watch(self, self.update)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.ui.colors
        rect = self.rect().adjusted(2, 2, -2, -2)
        radius = min(self.ui.s(18), rect.width() / 2, rect.height() / 2)
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        painter.fillPath(path, QColor(c["card"]))
        pen = QPen(QColor(c["border"]), max(3, self.ui.s(3)))
        painter.setPen(pen)
        painter.drawPath(path)


class _Spinner(QWidget):
    """Small arc spinner painted in the theme accent colour."""

    def __init__(self, color_fn, parent=None):
        super().__init__(parent)
        self._color_fn = color_fn
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self.setFixedSize(26, 26)
        self.hide()

    def start(self) -> None:
        self._timer.start()
        self.show()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def _tick(self) -> None:
        self._angle = (self._angle + 24) % 360
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(self._color_fn()), 2.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(4, 4, self.width() - 8, self.height() - 8,
                        self._angle * 16, 270 * 16)


class _FetchDialog(QDialog):
    """Squircle-themed popup: paste a YouTube link, fetch, spinner while loading."""

    def __init__(self, shell: "TranscriptCleaner"):
        super().__init__(shell)
        self._shell = shell
        self.ui = shell.ui
        self.result_text = ""
        self.page_url = ""
        self.page_title = ""
        self.page_meta: dict = {}
        self._thread: _TranscriptFetch | None = None
        self._drag_offset = None

        self.setWindowTitle("Fetch YouTube transcript")
        self.setModal(True)
        self.setMinimumWidth(self.ui.s(400))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)

        root = QVBoxLayout(self)
        root.setContentsMargins(self.ui.s(22), self.ui.s(20), self.ui.s(22), self.ui.s(18))
        root.setSpacing(self.ui.s(10))

        title = QLabel("Fetch transcript")
        title.setObjectName("fetchDialogTitle")
        hint = QLabel("Paste a YouTube link or video ID")
        hint.setObjectName("fetchDialogHint")
        root.addWidget(title)
        root.addWidget(hint)

        self.url_edit = QLineEdit()
        self.url_edit.setObjectName("fetchUrlInput")
        self.url_edit.setPlaceholderText("https://www.youtube.com/watch?v=…")
        self.url_edit.setClearButtonEnabled(True)
        self.url_edit.returnPressed.connect(self._start_fetch)
        root.addWidget(self.url_edit)

        status_row = QHBoxLayout()
        status_row.setSpacing(self.ui.s(8))
        self.spinner = _Spinner(lambda: self.ui.colors["accent"], self)
        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("fetchDialogStatus")
        status_row.addWidget(self.spinner)
        status_row.addWidget(self.status_label, 1)
        root.addLayout(status_row)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("fetchDialogCancel")
        cancel.clicked.connect(self.reject)
        self.fetch_button = QPushButton("Fetch")
        self.fetch_button.setObjectName("fetchDialogButton")
        self.fetch_button.setDefault(True)
        self.fetch_button.clicked.connect(self._start_fetch)
        buttons.addWidget(cancel)
        buttons.addWidget(self.fetch_button)
        root.addLayout(buttons)

        self.ui.watch(self, self._apply_theme)
        self._apply_theme()
        self.url_edit.setText(shell.input_edit.toPlainText().strip().split("\n", 1)[0])
        self.url_edit.selectAll()

    # -- theme ---------------------------------------------------------------
    def _apply_theme(self) -> None:
        c = self.ui.colors
        self.setStyleSheet(f"""
            QLineEdit#fetchUrlInput {{
                background: {c['input']}; color: {c['text']};
                border: 1px solid {c['border']}; border-radius: {self.ui.s(12)}px;
                padding: {self.ui.s(8)}px {self.ui.s(12)}px;
                selection-background-color: {c['accent']};
            }}
            QLineEdit#fetchUrlInput:focus {{ border: 1px solid {c['accent']}; }}
            QLabel#fetchDialogTitle {{ color: {c['text']}; font-size: {self.ui.s(15)}px;
                font-weight: 600; }}
            QLabel#fetchDialogHint, QLabel#fetchDialogStatus {{ color: {c['muted']};
                font-size: {self.ui.s(11)}px; }}
            QPushButton#fetchDialogButton {{
                background: {c['accent']}; color: {c.get('accent_text', '#ffffff')};
                border: none; border-radius: {self.ui.s(12)}px;
                padding: {self.ui.s(7)}px {self.ui.s(18)}px;
                font-weight: 600;
            }}
            QPushButton#fetchDialogButton:hover {{
                background: {self._lighten(c['accent'], 1.12)}; }}
            QPushButton#fetchDialogButton:disabled {{ background: {c['border']}; color: {c['muted']}; }}
            QPushButton#fetchDialogCancel {{
                background: transparent; color: {c['text']};
                border: 1px solid {c['border']};
                border-radius: {self.ui.s(12)}px;
                padding: {self.ui.s(7)}px {self.ui.s(18)}px;
            }}
            QPushButton#fetchDialogCancel:hover {{ background: {c['hover']}; }}
        """)
        self.update()

    @staticmethod
    def _lighten(hex_color: str, factor: float) -> str:
        col = QColor(hex_color)
        return col.lighter(int(100 * factor)).name()

    # -- squircle chrome ------------------------------------------------------
    def _squircle_path(self) -> QPainterPath:
        rect = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        r = min(self.ui.s(22), rect.width() / 2, rect.height() / 2)
        path.addRoundedRect(rect, r, r)
        return path

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.ui.colors
        path = self._squircle_path()
        painter.fillPath(path, QColor(c["card"]))
        painter.setPen(QPen(QColor(c["border"]), 1))
        painter.drawPath(path)

    def mousePressEvent(self, event) -> None:
        child = self.childAt(event.position().toPoint())
        interactive = (QLineEdit, QPushButton, _Spinner)
        if event.button() == Qt.MouseButton.LeftButton and not isinstance(child, interactive):
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    # -- fetch ------------------------------------------------------------------
    def _set_busy(self, busy: bool, message: str = "") -> None:
        self.url_edit.setEnabled(not busy)
        self.fetch_button.setEnabled(not busy)
        self.fetch_button.setText("Fetching…" if busy else "Fetch")
        self.status_label.setText(message or ("Fetching transcript…" if busy else "Ready"))
        self.status_label.setStyleSheet(
            f"color: {self.ui.colors['muted']}; font-size: {self.ui.s(11)}px;"
        )
        if busy:
            self.spinner.start()
        else:
            self.spinner.stop()

    def _start_fetch(self) -> None:
        if self._thread is not None:
            return
        target = self.url_edit.text().strip()
        if not target:
            self.status_label.setText("Enter a link, file path, or text first.")
            self.url_edit.setFocus()
            return
        self._set_busy(True, f"Fetching {target[:60]}…")
        thread = _TranscriptFetch(target)
        self._thread = thread
        thread.done.connect(self._on_done)
        thread.failed.connect(self._on_failed)
        thread.finished.connect(self._on_finished)
        # The shell keeps the thread alive and waits for it on close.
        self._shell._track_thread(thread)
        thread.finished.connect(lambda t=thread: self._shell._forget_thread(t))
        thread.start()

    def _on_done(self, meta: dict) -> None:
        text = str(meta.get("text", ""))
        if not text.strip():
            self._on_failed("The video returned an empty transcript.")
            return
        self.result_text = text
        self.page_url = str(meta.get("url", "")) or self.url_edit.text().strip()
        self.page_title = str(meta.get("title", ""))
        self.page_meta = meta
        self.accept()

    def _on_failed(self, message: str) -> None:
        self._set_busy(False)
        self.status_label.setText(message)
        self.status_label.setStyleSheet(
            f"color: {self.ui.colors.get('accent', '#ff6b6b')};"
            f" font-size: {self.ui.s(11)}px;"
        )

    def _on_finished(self) -> None:
        self._thread = None

    def reject(self) -> None:
        self._abandon_thread()
        super().reject()

    def _abandon_thread(self) -> None:
        """Stop listening to the running fetch. The shell still waits for it on close."""
        thread = self._thread
        if thread is None:
            return
        self._thread = None
        thread.cancel()
        for signal, slot in (
            (thread.done, self._on_done),
            (thread.failed, self._on_failed),
            (thread.finished, self._on_finished),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass  # already disconnected


class TranscriptCleaner(AppShell):
    app_name = "Transcript Cleaner"
    org = "Rama"

    def setup(self) -> None:
        config = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppConfigLocation
        )
        self.store = HistoryStore(Path(config) / "history.json")
        self._current_note: tuple[str, str] | None = None
        self._current_citation = ""
        self._last_video_title = ""
        self.ui.add_qss("""
            QScrollBar:vertical {
                background: transparent; width: 10px; margin: 2px 2px;
            }
            QScrollBar::handle:vertical {
                background: $border; border-radius: 8px; min-height: 32px;
            }
            QScrollBar::handle:vertical:hover { background: $muted; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0; background: none; border: none;
            }
            QScrollBar:horizontal {
                background: transparent; height: 10px; margin: 2px 2px;
            }
            QScrollBar::handle:horizontal {
                background: $border; border-radius: 8px; min-width: 32px;
            }
            QScrollBar::handle:horizontal:hover { background: $muted; }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
                width: 0; background: none; border: none;
            }
        """)

    # -- left drawer: folders only ---------------------------------------------
    def build_drawer_body(self) -> QWidget:
        body = QWidget()
        layout = QVBoxLayout(body)
        m = self.ui.s(10)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(self.ui.s(8))

        self.ui.add_qss("""
            QListWidget#folderList { background: transparent; border: none;
                outline: none; }
            QListWidget#folderList::item {
                background: $card; color: $text;
                border: 3px solid $border; border-radius: $radius_l;
                padding: $p_m; margin: 3px 2px;
            }
            QListWidget#folderList::item:hover { border-color: $accent; }
            QListWidget#folderList::item:selected {
                background: $accent; color: $accent_text; border-color: $accent;
            }
        """)

        card = _SquircleCard(self.ui, body)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(self.ui.s(12), self.ui.s(12),
                                      self.ui.s(12), self.ui.s(12))
        card_layout.setSpacing(self.ui.s(8))

        title = QLabel("Folders")
        title.setObjectName("drawerSectionTitle")
        card_layout.addWidget(title)

        self.folder_list = QListWidget()
        self.folder_list.setObjectName("folderList")
        self.folder_list.setUniformItemSizes(True)
        self.folder_list.setSpacing(self.ui.s(4))
        self.folder_list.currentItemChanged.connect(self._on_folder_changed)
        card_layout.addWidget(self.folder_list, 1)

        new_btn = QPushButton("+ New folder")
        new_btn.setObjectName("drawerNewFolder")
        new_btn.clicked.connect(self._new_folder)
        card_layout.addWidget(new_btn)

        layout.addWidget(card, 1)

        self._refresh_folders()
        return body

    def _refresh_folders(self) -> None:
        self.folder_list.blockSignals(True)
        self.folder_list.clear()
        for name in self.store.folders:
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.folder_list.addItem(item)
        current = self.folder_list.findItems(self.store.active, Qt.MatchFlag.MatchExactly)
        if current:
            self.folder_list.setCurrentItem(current[0])
        self.folder_list.blockSignals(False)

    def _on_folder_changed(self, current: QListWidgetItem | None, _previous=None) -> None:
        if current is None:
            return
        name = current.data(Qt.ItemDataRole.UserRole)
        self.store.set_active(str(name))
        # Opening a folder always reveals its notes panel.
        if hasattr(self, "notes_panel") and not self._notes_open:
            self._set_notes_open(True)
        self._refresh_notes()

    def _new_folder(self) -> None:
        name, ok = QInputDialog.getText(
            self, "New folder", "Folder name:", text=""
        )
        if ok and self.store.create_folder(name):
            self._refresh_folders()
            items = self.folder_list.findItems(name.strip(), Qt.MatchFlag.MatchExactly)
            if items:
                self.folder_list.setCurrentItem(items[0])

    # -- right panel: notes of the active folder --------------------------------
    def _build_notes_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("notesPanel")
        panel.setMaximumWidth(0)
        panel.setVisible(False)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(self.ui.s(10), self.ui.s(10), self.ui.s(10), self.ui.s(10))
        layout.setSpacing(self.ui.s(8))

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        self.notes_toggle_btn = IconButton(
            "sidebar", self.ui, "Toggle notes panel"
        )
        self.notes_toggle_btn.clicked.connect(
            lambda: self._set_notes_open(not self._notes_open)
        )
        header.addWidget(self.notes_toggle_btn)
        header.addStretch(1)
        layout.addLayout(header)

        self.notes_list = QListWidget()
        self.notes_list.setObjectName("notesList")
        self.notes_list.setItemDelegate(_NoteDelegate(self.ui, self.notes_list))
        self.notes_list.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.notes_list.setViewportMargins(0, 0, 0, self.ui.s(38))
        self.notes_list.itemClicked.connect(self._on_note_clicked)
        layout.addWidget(self.notes_list, 1)

        # Floating delete chip overlaid on the list's bottom-right corner.
        self._notes_delete_btn = QPushButton("Delete", self.notes_list)
        self._notes_delete_btn.setObjectName("notesDeleteOverlay")
        self._notes_delete_btn.setFixedSize(self.ui.s(64), self.ui.s(30))
        self._notes_delete_btn.clicked.connect(self._delete_note)
        self.notes_list.installEventFilter(self)
        self._place_notes_delete()
        self.ui.add_qss("""
            QPushButton#notesDeleteOverlay {
                background: $card; color: $text;
                border: 2px solid $border; border-radius: $radius;
                padding: 4px 10px;
            }
            QPushButton#notesDeleteOverlay:hover { border-color: $accent; }
        """)
        return panel

    def _place_notes_delete(self) -> None:
        btn = getattr(self, "_notes_delete_btn", None)
        lst = getattr(self, "notes_list", None)
        if btn is None or lst is None:
            return
        btn.move(lst.width() - btn.width() - self.ui.s(10),
                 lst.height() - btn.height() - self.ui.s(10))

    def _refresh_notes(self) -> None:
        if self.store.save_error:
            self.set_status(self.store.save_error, 8000)
        if not hasattr(self, "notes_list"):
            return
        folder = self.store.active
        if hasattr(self, "notes_toggle_btn"):
            self.notes_toggle_btn.setToolTip(f"Notes — {folder}")
        self.notes_list.clear()
        for note in self.store.notes(folder):
            item = QListWidgetItem(note["title"])
            item.setToolTip(note.get("url") or note["title"])
            item.setData(Qt.ItemDataRole.UserRole, note["id"])
            created = str(note.get("created", ""))[:10]
            words = len(str(note.get("polished", "")).split())
            item.setData(Qt.ItemDataRole.UserRole + 1, f"{created}  ·  {words} words")
            self.notes_list.addItem(item)

    def _on_note_clicked(self, item: QListWidgetItem) -> None:
        folder = self.store.active
        note_id = item.data(Qt.ItemDataRole.UserRole)
        for note in self.store.notes(folder):
            if note["id"] == note_id:
                self._current_note = (folder, note_id)
                self._current_citation = str(note.get("citation", ""))
                self._last_video_title = note.get("title", "")
                self.input_edit.setPlainText(note["original"])
                self._set_output(note["polished"], markdown=True)
                return

    def _delete_note(self) -> None:
        item = self.notes_list.currentItem()
        if item is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete note",
            f"Delete “{item.text()}”? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        folder = self.store.active
        note_id = item.data(Qt.ItemDataRole.UserRole)
        self.store.delete_note(folder, str(note_id))
        if self._current_note == (folder, note_id):
            self._current_note = None
        self._refresh_notes()

    def _record_history(self, original: str, url: str = "", title: str = "",
                        citation: str = "") -> None:
        folder = self.store.active
        polished = self._output_raw
        note = self.store.add_note(folder, original, polished, url, title, citation)
        self._current_note = (folder, note["id"])
        self._current_citation = citation
        self._refresh_notes()
        self._refresh_folders()

    def _input_matches_current(self) -> bool:
        if self._current_note is None:
            return False
        folder, note_id = self._current_note
        for note in self.store.notes(folder):
            if note["id"] == note_id:
                return note_targets_input(note.get("original"),
                                          self.input_edit.toPlainText())
        return False

    def _update_history_note(self) -> None:
        if self._current_note is None:
            return
        folder, note_id = self._current_note
        polished = self._output_raw
        citation = citation_for_format(self._current_citation or "",
                                       self.markdown_cb.isChecked())
        if citation and citation not in polished:
            polished += citation
        self.store.update_note(folder, note_id, polished=polished)

    def build_main_page(self) -> QWidget:
        # Drop the shell's in-frame header strip and status bar.
        self.header_strip.hide()
        self.status.hide()

        page = QWidget()
        root = QVBoxLayout(page)

        toolbar = QHBoxLayout()
        for label, slot in (
            ("Fetch", self._fetch),
            ("Open .txt", self._open_file),
            ("Load sample", self._load_sample),
            ("Clean", self._clean),
            ("Copy", self._copy),
            ("Save", self._save_file),
            ("Clear", self._clear),
        ):
            btn = QPushButton(label)
            btn.clicked.connect(slot)
            toolbar.addWidget(btn)
        self.markdown_cb = QCheckBox(".md")
        self.markdown_cb.setChecked(True)
        self.markdown_cb.toggled.connect(
            lambda _=False: self._clean(record=False) if self.input_edit.toPlainText().strip() else None
        )
        toolbar.addWidget(self.markdown_cb)
        self.chapters_cb = QCheckBox("Chapters")
        self.chapters_cb.setChecked(True)
        self.chapters_cb.toggled.connect(
            lambda _=False: self._clean(record=False) if self.input_edit.toPlainText().strip() else None
        )
        toolbar.addWidget(self.chapters_cb)
        toolbar.addStretch(1)
        root.addLayout(toolbar)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        left_box = QWidget()
        left = QVBoxLayout(left_box)
        left.addWidget(QLabel("Raw transcript (timestamps + [music] tags)"))
        self.input_edit = QPlainTextEdit()
        self.input_edit.setPlaceholderText("Paste a YouTube/Vimeo transcript here…")
        left.addWidget(self.input_edit)
        splitter.addWidget(left_box)

        right_box = QWidget()
        right = QVBoxLayout(right_box)
        right.addWidget(QLabel("Cleaned text: paragraphs and tags only, no punctuation added"))
        self.output_edit = QTextBrowser()
        self.output_edit.setOpenExternalLinks(True)
        self.output_edit.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        right.addWidget(self.output_edit)
        self._output_raw = ""
        splitter.addWidget(right_box)

        self._count_overlays: dict[QPlainTextEdit, QLabel] = {}
        self._attach_word_count(self.input_edit)
        self._attach_word_count(self.output_edit)

        splitter.setSizes([520, 520])

        mid = QHBoxLayout()
        mid.setSpacing(0)
        mid.addWidget(splitter, 1)
        self.notes_panel = self._build_notes_panel()
        mid.addWidget(self.notes_panel)
        root.addLayout(mid, 1)

        self._notes_anim: QPropertyAnimation | None = None
        self._notes_open = False
        self._refresh_notes()
        self._load_sample()
        return page

    def _set_notes_open(self, visible: bool) -> None:
        self._notes_open = visible
        panel = getattr(self, "notes_panel", None)
        if panel is None:
            return
        anim = self._notes_anim
        if anim is None:
            anim = QPropertyAnimation(panel, b"maximumWidth", self)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.finished.connect(self._on_notes_anim_finished)
            self._notes_anim = anim
        anim.stop()
        anim.setTargetObject(panel)
        anim.setDuration(self.ui.ms("transition_ms"))
        if visible:
            panel.setVisible(True)
            anim.setStartValue(0)
            anim.setEndValue(self._notes_panel_max_width())
        else:
            anim.setStartValue(panel.width())
            anim.setEndValue(0)
        anim.start()

    def _on_notes_anim_finished(self) -> None:
        panel = getattr(self, "notes_panel", None)
        if panel is not None and not self._notes_open:
            panel.hide()

    def _notes_panel_max_width(self) -> int:
        """Panel width tracks the window: 340 logical px, shrinking on small windows."""
        return max(self.ui.s(180), min(self.ui.s(340), self.width() // 3))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        panel = getattr(self, "notes_panel", None)
        if panel is not None and panel.isVisible():
            panel.setMaximumWidth(self._notes_panel_max_width())

    # -- word-count overlays -------------------------------------------------
    def _attach_word_count(self, editor: QPlainTextEdit) -> None:
        label = QLabel(editor)
        label.setObjectName("wordCountOverlay")
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        label.setStyleSheet(
            "background: rgba(0, 0, 0, 110); color: #cccccc;"
            " border-radius: 6px; padding: 2px 8px; font-size: 11px;"
        )
        editor.installEventFilter(self)
        editor.textChanged.connect(lambda: self._update_word_count(editor))
        self._count_overlays[editor] = label
        self._update_word_count(editor)

    def _update_word_count(self, editor: QPlainTextEdit) -> None:
        label = self._count_overlays.get(editor)
        if label is None:
            return
        words = len(editor.toPlainText().split())
        label.setText(f"{words:,} words")
        label.adjustSize()
        self._place_word_count(editor)

    def _place_word_count(self, editor: QPlainTextEdit) -> None:
        label = self._count_overlays.get(editor)
        if label is None:
            return
        label.move(
            editor.width() - label.width() - 12,
            editor.height() - label.height() - 12,
        )

    def eventFilter(self, obj, event):
        overlays = getattr(self, "_count_overlays", None)
        if overlays and event.type() == QEvent.Type.Resize and obj in overlays:
            self._place_word_count(obj)
        if (event.type() == QEvent.Type.Resize
                and obj is getattr(self, "notes_list", None)):
            self._place_notes_delete()
            self.notes_list.updateGeometries()
        return super().eventFilter(obj, event)

    # -- YouTube fetch --------------------------------------------------------
    def _fetch(self) -> None:
        dialog = _FetchDialog(self)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        text, url, title = dialog.result_text, dialog.page_url, dialog.page_title
        meta = dict(dialog.page_meta)
        dialog.deleteLater()
        if not accepted or not text:
            return
        self.input_edit.setPlainText(text)
        self._current_note = None
        self._current_citation = build_citation(meta)
        self._segments = meta.get("segments")
        self._segments_text = text
        self._clean(record=False, citation=self._current_citation)
        self._record_history(text, url, title, self._current_citation)
        self._last_video_title = title
        self.set_status("Transcript fetched, cleaned and saved to history")

    # -- actions -----------------------------------------------------------
    def _open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open transcript", "", "Text files (*.txt *.md *.srt);;All files (*)"
        )
        if path:
            self._current_note = None
            self._current_citation = ""
            self.input_edit.setPlainText(Path(path).read_text(encoding="utf-8", errors="replace"))
            self.set_status(f"Opened {Path(path).name}")

    def _save_file(self) -> None:
        text = self._output_raw
        if not text.strip():
            self.set_status("Nothing to save — run Clean first", 4000)
            return
        base = _slug(self._last_video_title) if self._last_video_title else "essay"
        ext = "md" if self.markdown_cb.isChecked() else "txt"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save essay", f"{base}.{ext}",
            "Markdown (*.md);;Text files (*.txt)",
        )
        if not path:
            return
        try:
            Path(path).write_text(text, encoding="utf-8")
        except OSError as exc:
            self.set_status(f"Could not save {Path(path).name}: {exc}", 8000)
            return
        self.set_status(f"Saved {Path(path).name}")

    def _load_sample(self) -> None:
        self.input_edit.setPlainText(SAMPLE)

    def _set_output(self, text: str, markdown: bool | None = None) -> None:
        """Show the essay as rendered rich text (markdown) or plain text."""
        self._output_raw = text
        md = self.markdown_cb.isChecked() if markdown is None else markdown
        if md:
            self.output_edit.setMarkdown(text)
        else:
            self.output_edit.setPlainText(text)

    def _clean(self, record: bool = True, citation: str | None = None) -> None:
        raw = self.input_edit.toPlainText()
        if not raw.strip():
            self.set_status("Paste or open a transcript first", 4000)
            return
        # Pasting different text after opening a note must not overwrite that note.
        if self._current_note is not None and not self._input_matches_current():
            self._current_note = None
            self._current_citation = ""
        if citation is None:
            citation = self._current_citation if self._current_note is not None else ""

        segments = None
        if getattr(self, "_segments", None) and raw == getattr(self, "_segments_text", None):
            segments = self._segments
        essay = clean_transcript(
            raw,
            keep_chapters=self.chapters_cb.isChecked(),
            markdown=self.markdown_cb.isChecked(),
            segments=segments,
        )
        if self.markdown_cb.isChecked():
            title = self._last_video_title
            if title:
                essay = f"# {title}\n\n{essay}"
        cite = citation_for_format(citation, self.markdown_cb.isChecked())
        self._set_output(essay + cite)
        words = len(self._output_raw.split())

        if self._current_note is not None:
            self._update_history_note()
        elif record:
            self._record_history(raw, title=self._last_video_title)
        self.set_status(f"Cleaned — {words} words")

    def _copy(self) -> None:
        text = self._output_raw
        if text.strip():
            QGuiApplication.clipboard().setText(text)
            self.set_status("Copied to clipboard", 3000)

    def _track_thread(self, thread) -> None:
        self._fetch_threads = getattr(self, "_fetch_threads", []) + [thread]

    def _forget_thread(self, thread) -> None:
        threads = getattr(self, "_fetch_threads", [])
        if thread in threads:
            threads.remove(thread)

    def closeEvent(self, event) -> None:
        # A fetch cannot be interrupted mid-request, so give it time to finish.
        for thread in list(getattr(self, "_fetch_threads", [])):
            thread.cancel()
            thread.wait(15000)
        super().closeEvent(event)

    def _clear(self) -> None:
        self._current_note = None
        self._current_citation = ""
        self.input_edit.clear()
        self.output_edit.clear()
        self._output_raw = ""


if __name__ == "__main__":
    raise SystemExit(run(TranscriptCleaner))
