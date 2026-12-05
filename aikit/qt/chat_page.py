"""Independent conversational workspace for AIKit."""
from __future__ import annotations

from datetime import datetime
from html import escape
from pathlib import Path
import re
import time
import unicodedata
from urllib.parse import quote

from PySide6.QtCore import (
    QEasingCurve, QEvent, QRectF, QSize, Qt, QPropertyAnimation, QTimer,
    Signal, QUrl,
)
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QFontMetrics, QPainter, QPainterPath,
    QPalette, QTextDocument,
)
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QGridLayout, QMessageBox, QMenu,
    QPlainTextEdit, QPushButton, QSplitter, QStyledItemDelegate,
    QScrollArea, QSizePolicy, QStyle, QStyleOptionViewItem, QTextBrowser,
    QVBoxLayout, QWidget, QStackedWidget,
)

from components.squircle.ui import SquircleButton, theme as squircle_theme
from ..core.doc_tools import DocumentTools
from ..core.markdown_renderer import MarkdownRenderer
from ..core.prompts import CHAT_SUFFIX, build_note_system, build_style
from ..core.tools import CompositeToolSet
from .loader import SvgLoader
from .runtime import AgentController


_PREVIEW_ROLE = Qt.ItemDataRole.UserRole + 1
_UPDATED_ROLE = Qt.ItemDataRole.UserRole + 2
_UNREAD_ROLE = Qt.ItemDataRole.UserRole + 3


class _ChatMarkdownBrowser(QTextBrowser):
    """A Markdown panel that grows with its contents inside the chat scroll area."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setOpenExternalLinks(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setStyleSheet("QTextBrowser { background: transparent; border: 0; }")
        self._sizing = False

    def set_document_html(self, html: str) -> None:
        self.setHtml(html)
        self._fit_document()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_document()

    def _fit_document(self) -> None:
        if self._sizing:
            return
        width = self.viewport().width()
        if width <= 0:
            return
        self._sizing = True
        self.document().setTextWidth(width)
        height = max(28, int(self.document().size().height()) + 8)
        if abs(self.height() - height) > 2:
            self.setFixedHeight(height)
        self._sizing = False


class _NativeChatTranscript(QScrollArea):
    """Scrollable message cards with real Qt action footers."""

    _native_action_footers = True

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(26, 76, 26, 172)
        self.content_layout.setSpacing(12)
        self.content_layout.addStretch(1)
        self.setWidget(self.content)
        self.setAccessibleName("Conversation transcript canvas")
        self.setStyleSheet("QScrollArea { background: transparent; border: 0; }")

    def clear_cards(self) -> None:
        while self.content_layout.count():
            item = self.content_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.content_layout.addStretch(1)

    def add_card(self, widget: QWidget) -> None:
        self.content_layout.insertWidget(
            max(0, self.content_layout.count() - 1), widget)


def _relative_time(timestamp: float, now: float | None = None) -> str:
    """Return a compact, stable label for a conversation's last activity."""
    try:
        age = max(0, (now if now is not None else time.time())
                  - float(timestamp))
    except (TypeError, ValueError):
        return "—"
    if age < 60:
        return "just now"
    if age < 3600:
        return f"{int(age // 60)}m ago"
    if age < 86400:
        return f"{int(age // 3600)}h ago"
    if age < 7 * 86400:
        return f"{int(age // 86400)}d ago"
    try:
        return datetime.fromtimestamp(float(timestamp)).strftime("%b %d")
    except (OverflowError, OSError, ValueError):
        return "—"


def _suggest_response_markdown_filename(
        markdown: str, directory: Path | None = None) -> str:
    """Create a short, collision-aware Markdown filename from response text."""
    heading = ""
    in_fence = False
    fence_char = ""
    fence_length = 0
    for line in str(markdown).splitlines():
        fence = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
        if fence:
            marker = fence.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_length = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_length:
                in_fence = False
            continue
        if in_fence:
            continue
        match = re.match(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", line)
        if match and match.group(1).strip("# "):
            heading = match.group(1).strip()
            break

    source = heading or str(markdown)
    source = re.sub(r"(?s)(```.*?(?:```|$)|~~~.*?(?:~~~|$))", " ", source)
    source = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", source)
    source = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", source)
    source = re.sub(r"<[^>]*>", " ", source)
    source = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", source)
    source = re.sub(r"(?m)^\s*[-*+]\s+", "", source)
    source = re.sub(r"(?m)^\s*>\s?", "", source)
    source = re.sub(r"[*_~`]+", "", source)
    source = re.sub(r"\s+", " ", source).strip()
    if not heading and source:
        source = re.split(r"(?<=[.!?])\s+", source, maxsplit=1)[0]

    stem = unicodedata.normalize("NFKC", source).casefold()
    stem = re.sub(r"[_\s]+", "-", stem)
    stem = re.sub(r"[^\w-]+", "-", stem)
    stem = re.sub(r"-{2,}", "-", stem).strip("-")[:64].rstrip("-")
    if not stem:
        stem = "response"
    if stem.upper() in {"CON", "PRN", "AUX", "NUL",
                        *(f"COM{n}" for n in range(1, 10)),
                        *(f"LPT{n}" for n in range(1, 10))}:
        stem = f"response-{stem}"

    directory = Path.cwd() if directory is None else Path(directory)
    filename = f"{stem}.md"
    suffix = 2
    while (directory / filename).exists():
        marker = f"-{suffix}"
        filename = f"{stem[:64 - len(marker)].rstrip('-')}{marker}.md"
        suffix += 1
    return filename


class _ConversationDelegate(QStyledItemDelegate):
    """Compact two-line conversation card with an activity time and unread dot."""

    def sizeHint(self, option: QStyleOptionViewItem, index):
        return QSize(option.rect.width(), 50)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        painter.save()
        rect = option.rect.adjusted(4, 2, -4, -2)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        card = QPainterPath()
        card.addRoundedRect(QRectF(rect), 12, 12)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        palette = option.palette
        fill = QColor(palette.color(QPalette.ColorRole.AlternateBase))
        fill.setAlpha(90 if hovered else 45)
        painter.fillPath(card, fill)
        if selected:
            highlight = QColor(palette.color(QPalette.ColorRole.Highlight))
            highlight.setAlpha(70)
            painter.fillPath(card, highlight)
        outline = QColor(palette.color(QPalette.ColorRole.Highlight if selected
                                       else QPalette.ColorRole.Mid))
        outline.setAlpha(120 if selected else 45)
        painter.setPen(outline)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(card)
        if selected:
            title_color = palette.color(QPalette.ColorRole.HighlightedText)
            sub_color = title_color
        else:
            title_color = palette.color(QPalette.ColorRole.Text)
            sub_color = palette.color(QPalette.ColorRole.PlaceholderText)

        title = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        preview = str(index.data(_PREVIEW_ROLE) or "")
        updated = str(index.data(_UPDATED_ROLE) or "")
        unread = bool(index.data(_UNREAD_ROLE))
        font = option.font
        if unread:
            font.setBold(True)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        left = rect.left() + 10
        if unread:
            painter.setBrush(QColor(palette.color(QPalette.ColorRole.Highlight)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(left, rect.top() + 13, 7, 7)
            left += 13
        right = rect.right() - 9
        time_width = QFontMetrics(option.font).horizontalAdvance(updated)
        painter.setPen(sub_color)
        painter.drawText(right - time_width, rect.top() + 5, time_width,
                         metrics.height(), Qt.AlignmentFlag.AlignRight
                         | Qt.AlignmentFlag.AlignVCenter, updated)
        painter.setPen(title_color)
        title_width = max(0, right - left - time_width - 8)
        painter.drawText(left, rect.top() + 5, title_width, metrics.height(),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         metrics.elidedText(title, Qt.TextElideMode.ElideRight,
                                            title_width))
        sub_font = QFont(option.font)
        sub_font.setBold(False)
        sub_font.setPointSizeF(max(7.0, sub_font.pointSizeF() - 1))
        painter.setFont(sub_font)
        painter.setPen(sub_color)
        sub_metrics = QFontMetrics(sub_font)
        sub_rect = rect.adjusted(10, metrics.height() + 8, -9, -3)
        if unread:
            sub_rect.adjust(13, 0, 0, 0)
        painter.drawText(sub_rect, Qt.AlignmentFlag.AlignLeft
                         | Qt.AlignmentFlag.AlignVCenter,
                         sub_metrics.elidedText(preview,
                                                Qt.TextElideMode.ElideRight,
                                                sub_rect.width()))
        painter.restore()


class _SquircleCombo(QWidget):
    """QComboBox-compatible API over squircle_select.SquircleSelect — the
    same squircle dropdowns used across Studio, with a painted popup."""

    currentIndexChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        from components.squircle import select as squircle_select
        self._ss = squircle_select
        self._items: list[tuple[str, object]] = []
        self._sel = squircle_select.SquircleSelect(parent=self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._sel)
        self._sel.currentIndexChanged.connect(
            lambda i: self.currentIndexChanged.emit(i))
        self.setSizePolicy(self._sel.sizePolicy())
        self.setMinimumHeight(self._sel.minimumHeight())

    def _push(self) -> None:
        opts = [self._ss.Option(t, v) for t, v in self._items]
        cur = self._sel.currentIndex()
        self._sel.setOptions(opts, current=cur if 0 <= cur < len(opts) else -1)

    def addItem(self, text: str, data: object = None) -> None:
        self._items.append((text, data))
        first = len(self._items) == 1
        self._push()
        if first:
            self.setCurrentIndex(0)

    def clear(self) -> None:
        self._items.clear()
        self._sel.setOptions([], current=-1)

    def count(self) -> int:
        return len(self._items)

    def findData(self, data: object) -> int:
        for i, (_t, v) in enumerate(self._items):
            if v == data:
                return i
        return -1

    def currentIndex(self) -> int:
        return self._sel.currentIndex()

    def currentText(self) -> str:
        return self._sel.currentText()

    def currentData(self):
        return self._sel.currentValue()

    def setCurrentIndex(self, i: int) -> None:
        self._sel.setCurrentIndex(i)

    def setCurrentText(self, text: str) -> None:
        for i, (t, _v) in enumerate(self._items):
            if t == text:
                self.setCurrentIndex(i)
                return

    def sizeHint(self):
        return self._sel.sizeHint()

    def minimumSizeHint(self):
        return self._sel.minimumSizeHint()


class _CenteredComposer(QWidget):
    """Keep the composer at 70% of the available canvas width."""

    def __init__(self, composer: QWidget, parent: QWidget | None = None):
        super().__init__(parent)
        self._composer = composer
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(composer, 0, Qt.AlignmentFlag.AlignHCenter)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.width() > 0:
            self._composer.setFixedWidth(round(self.width() * 0.7))


class AIChatPage(QWidget):
    """A persistent multi-conversation workspace independent of any editor."""

    def __init__(self, kit, parent=None):
        super().__init__(parent)
        self.kit = kit
        self.controller = AgentController(kit, self)
        self.editor_adapter = None
        self._conversation_id = ""
        self._stream_text = ""
        self._busy = False
        self._enter_sends = True
        self._current_prompt = ""
        self._failed_request: tuple[str, str] | None = None
        self._active_conversation_id = ""
        self._unread_conversations: set[str] = set()
        self._known_assistant_ids: dict[str, str] = {}
        self._sidebar_collapsed = False
        self._markdown_renderer = MarkdownRenderer(theme=squircle_theme.name)
        self._markdown_palette = QPalette()
        self._sidebar_animation: QPropertyAnimation | None = None
        self._edit_conversation_id = ""
        self._edit_message_id = ""
        self._renaming = False
        self._expanded_reasoning: set[str] = set()
        self._speech_timer = QTimer(self)
        self._speech_timer.setInterval(500)
        self._speech_timer.timeout.connect(self._refresh_speech_actions)
        
        # Debounced streaming
        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.timeout.connect(self._flush_stream)
        self._pending_delta = ""
        self._debounce_ms = int(self.kit.config.get("generation.stream_debounce_ms", 50))

        self.setObjectName("AIKitChatPage")
        self.setStyleSheet("""
            QWidget#AIKitChatPage { background: palette(window); color: palette(text); }
            QListWidget { border: 0; background: palette(base); padding: 4px; }
            QTextBrowser { border: 0; background: transparent; padding: 0; }
            QPlainTextEdit { border: 1px solid palette(mid); border-radius: 12px; padding: 8px; }
            QPushButton { padding: 6px 12px; }
            QFrame#AIChatStatusBar, QFrame#AIChatInlineEdit {
                background: palette(base); border: 1px solid palette(mid); border-radius: 12px;
            }
            QFrame#AIChatStatusBar[severity="error"] { border-color: palette(highlight); }
            QSplitter#aiSplit::handle { background: transparent; }
            QSplitter#aiSplit::handle:hover { background: transparent; }
        """)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        sidebar = QWidget()
        sidebar.setMinimumWidth(180)
        sidebar.setMaximumWidth(420)
        self._sidebar_width = 220
        side = QVBoxLayout(sidebar)
        self._side_layout = side
        side.setContentsMargins(6, 6, 6, 6)
        side.setSpacing(6)
        side.setAlignment(Qt.AlignmentFlag.AlignTop)
        side_head = QHBoxLayout()
        # Toggle first so it keeps one fixed x-position in both states.
        self._side_toggle = SquircleButton("‹", variant="ghost", radius=10)
        self._side_toggle.setToolTip("Collapse conversations")
        self._side_toggle.setFixedSize(32, 32)
        self._side_toggle.clicked.connect(self._toggle_sidebar)
        side_head.addWidget(self._side_toggle)
        self.side_title = QLabel("Conversations")
        side_head.addWidget(self.side_title, 1)
        self.new_button = SquircleButton("+", variant="ghost", radius=10)
        self.new_button.setToolTip("New conversation")
        self.new_button.setFixedSize(32, 32)
        side_head.addWidget(self.new_button)
        side.addLayout(side_head)
        self._rename_editor = QLineEdit()
        self._rename_editor.setPlaceholderText("Conversation name")
        self._rename_editor.hide()
        side.addWidget(self._rename_editor)
        self._rename_actions_widget = QWidget(sidebar)
        rename_actions = QHBoxLayout(self._rename_actions_widget)
        rename_actions.setContentsMargins(0, 0, 0, 0)
        rename_actions.addStretch(1)
        self._rename_cancel_button = SquircleButton(
            "Cancel", variant="ghost", radius=10, parent=self._rename_actions_widget)
        self._rename_save_button = SquircleButton(
            "Save", variant="filled", radius=10, parent=self._rename_actions_widget)
        rename_actions.addWidget(self._rename_cancel_button)
        rename_actions.addWidget(self._rename_save_button)
        self._rename_actions_widget.hide()
        side.addWidget(self._rename_actions_widget)
        
        # Search box
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search conversations…")
        self.search_box.textChanged.connect(self._on_search_changed)
        side.addWidget(self.search_box)
        
        # Filter dropdown
        try:
            self.filter_combo = _SquircleCombo()
        except Exception:  # noqa: BLE001 — squircle selector unavailable
            self.filter_combo = QComboBox()
        self.filter_combo.addItem("All conversations")
        self.filter_combo.addItem("Recent (7 days)")
        self.filter_combo.addItem("With images")
        self.filter_combo.currentIndexChanged.connect(self._on_filter_changed)
        side.addWidget(self.filter_combo)
        
        self.conversation_list = QListWidget()
        self.conversation_list.setItemDelegate(_ConversationDelegate(self.conversation_list))
        self.conversation_list.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.conversation_list.setAccessibleName("Conversations")
        self.conversation_list.setToolTip(
            "Use the arrow keys to navigate conversations and Enter to open one.")
        self.conversation_list.setSpacing(3)
        self.conversation_list.setUniformItemSizes(True)
        self.conversation_list.setStyleSheet(
            "QListWidget { border: 0; background: transparent; padding: 2px; }")
        self.conversation_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.conversation_list.customContextMenuRequested.connect(self._conversation_menu)
        side.addWidget(self.conversation_list, 1)
        self._side_extras = [self.side_title, self.new_button, self.search_box,
                             self.filter_combo,
                             self.conversation_list, self._rename_editor,
                             self._rename_actions_widget]
        self._sidebar = sidebar
        self._sidebar.setMinimumWidth(180)
        self._sidebar.setMaximumWidth(420)

        main = QWidget()
        main_layout = QGridLayout(main)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.setRowStretch(0, 1)
        main_layout.setColumnStretch(0, 1)
        self._main_canvas_layout = main_layout
        self._top_overlay = QFrame()
        self._top_overlay.setObjectName("AIChatTopOverlay")
        self._top_overlay.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._top_overlay.setStyleSheet(
            "QFrame#AIChatTopOverlay { background: palette(window); "
            "border: 1px solid palette(mid); border-radius: 14px; }")
        controls = QHBoxLayout(self._top_overlay)
        controls.setContentsMargins(10, 7, 10, 7)
        controls.setSpacing(8)
        try:
            self.provider_combo = _SquircleCombo()
            self.model_combo = _SquircleCombo()
        except Exception:  # noqa: BLE001 — squircle_select unavailable
            self.provider_combo = QComboBox()
            self.model_combo = QComboBox()
        self.provider_combo.setToolTip("Provider")
        self.provider_combo.setMinimumWidth(150)
        controls.addWidget(self.provider_combo)
        self.model_combo.setToolTip("Model")
        self.model_combo.setMinimumWidth(190)
        controls.addWidget(self.model_combo, 1)

        self.transcript = _NativeChatTranscript()
        self._connect_transcript_actions()
        self._content_stack = QStackedWidget()
        self._content_stack.setObjectName("AIChatTranscriptStack")
        self._content_stack.setAccessibleName("Conversation transcript canvas")
        self._content_stack.setStyleSheet(
            "QStackedWidget#AIChatTranscriptStack { background: transparent; border: 0; }")
        self._content_stack.addWidget(self.transcript)
        self._empty_state = self._build_empty_state()
        self._content_stack.addWidget(self._empty_state)
        self.canvas_frame = QFrame()
        self.canvas_frame.setObjectName("AIChatCanvasFrame")
        self.canvas_frame.setStyleSheet(
            "QFrame#AIChatCanvasFrame { background: transparent; border: 0; }")
        canvas_layout = QVBoxLayout(self.canvas_frame)
        canvas_layout.setContentsMargins(0, 0, 0, 0)
        canvas_layout.addWidget(self._content_stack, 1)
        main_layout.addWidget(self.canvas_frame, 0, 0)
        main_layout.addWidget(
            self._top_overlay, 0, 0,
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        loader_row = QWidget()
        loader_row.setFixedHeight(26)
        loader_row.hide()
        lr = QHBoxLayout(loader_row)
        lr.setContentsMargins(4, 0, 4, 0)
        lr.setSpacing(0)
        self.loader = SvgLoader(size=22)
        lr.addWidget(self.loader)
        self.stream_status = QLabel("")
        self.stream_status.setStyleSheet("color: palette(placeholderText); font-size: 11px;")
        lr.addWidget(self.stream_status)
        lr.addStretch(1)
        self._loader_row = loader_row
        try:
            from rama_shell_v5._composer import Composer
            self._composer_shell = Composer(
                placeholder="Message AI…")
            self._composer_shell.submitted.connect(lambda text, _att: self._composer_submit(text))
            self._composer_shell.stopRequested.connect(self.controller.cancel)
            self.composer = self._composer_shell.prompt
        except Exception:
            self.composer = QPlainTextEdit()
            self.composer.setPlaceholderText("Message AI…")
            self.composer.setFixedHeight(92)
            self.composer.installEventFilter(self)
            composer_area = QWidget()
            composer_layout = QVBoxLayout(composer_area)
            composer_layout.setContentsMargins(0, 0, 0, 0)
            composer_layout.setSpacing(2)
            composer_layout.addWidget(self.composer)
            composer_footer = QHBoxLayout()
            composer_footer.addStretch(1)
            self._fallback_send_button = SquircleButton(
                "Send", variant="filled", radius=12)
            self._fallback_send_button.clicked.connect(self._fallback_send_or_stop)
            composer_footer.addWidget(self._fallback_send_button)
            composer_layout.addLayout(composer_footer)
        self._composer_widget = (
            self._composer_shell if hasattr(self, "_composer_shell") else composer_area)
        self._composer_container = _CenteredComposer(self._composer_widget)
        self._bottom_overlay = QWidget()
        self._bottom_overlay.setObjectName("AIChatBottomOverlay")
        self._bottom_overlay.setStyleSheet(
            "QWidget#AIChatBottomOverlay { background: transparent; }")
        bottom_layout = QVBoxLayout(self._bottom_overlay)
        bottom_layout.setContentsMargins(0, 0, 0, 16)
        bottom_layout.setSpacing(6)
        self._status_bar = QFrame(self._bottom_overlay)
        self._status_bar.setObjectName("AIChatStatusBar")
        status_layout = QHBoxLayout(self._status_bar)
        status_layout.setContentsMargins(10, 4, 10, 4)
        status_layout.setSpacing(8)
        self._status_label = QLabel()
        self._status_label.setWordWrap(True)
        status_layout.addWidget(self._status_label, 1)
        self._status_actions = QHBoxLayout()
        self._status_actions.setSpacing(6)
        status_layout.addLayout(self._status_actions)
        self._status_bar.hide()
        bottom_layout.addWidget(self._status_bar)
        self._edit_panel = QFrame(self._bottom_overlay)
        self._edit_panel.setObjectName("AIChatInlineEdit")
        edit_layout = QVBoxLayout(self._edit_panel)
        edit_layout.setContentsMargins(10, 8, 10, 8)
        edit_header = QHBoxLayout()
        edit_header.addWidget(QLabel("Edit previous message"))
        edit_header.addStretch(1)
        self._edit_cancel_button = SquircleButton(
            "Cancel", variant="ghost", radius=10, parent=self._edit_panel)
        edit_header.addWidget(self._edit_cancel_button)
        edit_layout.addLayout(edit_header)
        self._inline_editor = QPlainTextEdit(self._edit_panel)
        self._inline_editor.setFixedHeight(76)
        edit_layout.addWidget(self._inline_editor)
        edit_actions = QHBoxLayout()
        edit_actions.addStretch(1)
        self._edit_save_button = SquircleButton(
            "Save and regenerate", variant="filled", radius=10,
            parent=self._edit_panel)
        edit_actions.addWidget(self._edit_save_button)
        edit_layout.addLayout(edit_actions)
        self._edit_panel.hide()
        bottom_layout.addWidget(self._edit_panel)
        bottom_layout.addWidget(loader_row)
        bottom_layout.addWidget(self._composer_container)
        main_layout.addWidget(self._bottom_overlay, 0, 0, Qt.AlignmentFlag.AlignBottom)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("aiSplit")
        self.splitter.setHandleWidth(10)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.addWidget(sidebar)
        self.splitter.addWidget(main)
        self.splitter.setSizes([self._sidebar_width, 900])
        self.splitter.splitterMoved.connect(self._on_splitter_moved)
        root.addWidget(self.splitter, 1)
        self.setTabOrder(self.search_box, self.conversation_list)

        self.new_button.clicked.connect(self.new_conversation)
        self._rename_cancel_button.clicked.connect(self._cancel_rename)
        self._rename_save_button.clicked.connect(self._save_rename)
        self._edit_cancel_button.clicked.connect(self._cancel_inline_edit)
        self._edit_save_button.clicked.connect(self._save_inline_edit)
        self.conversation_list.currentItemChanged.connect(self._on_conversation_selected)
        self.provider_combo.currentIndexChanged.connect(self._provider_changed)
        self.model_combo.currentIndexChanged.connect(self._model_changed)
        self.controller.text_delta.connect(self._on_delta)
        self.controller.tool_event.connect(self._on_tool_event)
        self.controller.run_finished.connect(self._on_finished)
        self.controller.run_failed.connect(self._on_failed)
        self.controller.busy_changed.connect(self._on_busy)
        self._tool_events = []  # Store tool events for display
        self._message_action_buttons: dict[tuple[str, str], SquircleButton] = {}
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self._hide_status)
        squircle_theme.changed.connect(self._apply_chat_theme)
        palette_changed = getattr(QApplication.instance(), "paletteChanged", None)
        if palette_changed is not None:
            palette_changed.connect(self._apply_chat_theme)

        unsubscribe = self.kit.conversations.subscribe(self.refresh_conversations)
        self.destroyed.connect(lambda _obj=None, unsubscribe=unsubscribe: unsubscribe())
        self.kit.bridge.settings_changed.connect(self.refresh_providers)
        self.kit.bridge.engine_changed.connect(self._on_engine_changed)
        self.refresh_providers()
        self.refresh_conversations()
        items = self.kit.conversations.list()
        if items:
            self._load_conversation(items[0]["id"])
        else:
            self.new_conversation()
        self._apply_chat_theme()

    def bind_editor(self, adapter) -> None:
        """Attach the currently open document so the chat can operate on it via tools."""
        self.editor_adapter = adapter

    def unbind_editor(self) -> None:
        self.editor_adapter = None

    def _apply_chat_theme(self, *_args) -> None:
        tokens = squircle_theme.t
        palette = QPalette(QApplication.palette())
        colors = {
            QPalette.ColorRole.Window: tokens.bg,
            QPalette.ColorRole.Base: tokens.panel,
            QPalette.ColorRole.AlternateBase: tokens.hover,
            QPalette.ColorRole.Button: tokens.panel,
            QPalette.ColorRole.Text: tokens.text,
            QPalette.ColorRole.ButtonText: tokens.text,
            QPalette.ColorRole.PlaceholderText: tokens.text_muted,
            QPalette.ColorRole.Mid: tokens.border,
            QPalette.ColorRole.Highlight: tokens.accent,
            QPalette.ColorRole.HighlightedText: tokens.accent_text,
        }
        for role, color in colors.items():
            palette.setColor(role, QColor(color))
        self.setPalette(palette)
        self._markdown_palette = palette
        self._markdown_renderer.theme = squircle_theme.name
        for widget in (self.transcript, getattr(self.transcript, "browser", None)):
            if isinstance(widget, QWidget):
                widget.setPalette(palette)
        rich_page = getattr(self.transcript, "rich_page", None)
        if rich_page is not None:
            rich_page.set_theme(squircle_theme.name)
        if hasattr(self, "_conversation_id") and self._conversation_id:
            conv = self.kit.conversations.load(self._conversation_id) or {}
            self._render(
                conv.get("messages", []),
                self._stream_text if self._busy else "",
                self._tool_events if self._busy else [],
            )

    def _show_status(self, message: str, *, error: bool = False,
                     actions: tuple[tuple[str, object], ...] = (),
                     timeout_ms: int = 5500) -> None:
        self._status_timer.stop()
        while self._status_actions.count():
            item = self._status_actions.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._status_label.setText(message)
        self._status_bar.setProperty("severity", "error" if error else "info")
        self._status_bar.style().unpolish(self._status_bar)
        self._status_bar.style().polish(self._status_bar)
        for label, callback in actions:
            button = SquircleButton(
                label, variant="filled" if error else "outline", radius=10,
                parent=self._status_bar)
            button.clicked.connect(
                lambda _checked=False, fn=callback: (self._hide_status(), fn()))
            self._status_actions.addWidget(button)
        self._status_bar.show()
        if timeout_ms > 0 and not actions:
            self._status_timer.start(timeout_ms)

    def _hide_status(self) -> None:
        self._status_timer.stop()
        self._status_bar.hide()

    _SIDEBAR_COLLAPSED_W = 44

    def _build_empty_state(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.addStretch(1)
        title = QLabel("What would you like to work on?")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 22px; font-weight: 600;")
        layout.addWidget(title)
        subtitle = QLabel("Ask a question, explore an idea, or get help with a document.")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setStyleSheet("color: palette(placeholderText);")
        layout.addWidget(subtitle)
        self.provider_status = QLabel()
        self.provider_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.provider_status.setWordWrap(True)
        self.provider_status.setStyleSheet(
            "color: palette(placeholderText); padding: 8px;")
        layout.addWidget(self.provider_status)
        suggestions_title = QLabel("Try one of these")
        suggestions_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        suggestions_title.setStyleSheet("font-weight: 600; padding-top: 12px;")
        layout.addWidget(suggestions_title)
        suggestions = (
            "Summarize this topic in a few clear points.",
            "Help me brainstorm a practical next step.",
            "Explain this concept with a simple example.",
        )
        for prompt in suggestions:
            button = SquircleButton(prompt, variant="outline", radius=14)
            button.setMaximumWidth(520)
            button.clicked.connect(
                lambda _checked=False, value=prompt: self._suggest_prompt(value))
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(2)
        return page

    def _suggest_prompt(self, prompt: str) -> None:
        if hasattr(self, "_composer_shell"):
            self._composer_shell.set_text(prompt)
            self._composer_shell.focus_input()
        else:
            self.composer.setPlainText(prompt)
            self.composer.setFocus()

    def _update_empty_state(self, messages: list) -> None:
        if self._content_stack.indexOf(self.transcript) < 0:
            # Studio may replace the default viewer with its full VRIE canvas.
            self._content_stack.addWidget(self.transcript)
        empty = not messages
        self._content_stack.setCurrentWidget(
            self._empty_state if empty else self.transcript)
        if not empty:
            return
        if self.provider_combo.count():
            provider_name = self.provider_combo.currentText()
            model = self.model_combo.currentText() or "choose a model"
            self.provider_status.setText(
                f"Ready · {provider_name} · {model}")
        else:
            self.provider_status.setText(
                "No AI provider is configured. Add a provider and API key in Settings to start chatting.")

    @staticmethod
    def _message_action_uri(action: str, message_id: str) -> str:
        return f"tfcc-chat-action://{action}/{quote(str(message_id), safe='')}"

    @staticmethod
    def _speech_action() -> tuple[str, str]:
        from rama_shell_v5.context_panel import is_speaking
        return ("Stop", "stop-speaking") if is_speaking() else (
            "Read Aloud", "read-aloud")

    def _connect_transcript_actions(self) -> None:
        action_signal = getattr(self.transcript, "actionRequested", None)
        if action_signal is not None:
            if not getattr(self.transcript, "_aikit_chat_actions_connected", False):
                action_signal.connect(self._handle_message_action)
                self.transcript._aikit_chat_actions_connected = True
            return
        browser = (self.transcript if isinstance(self.transcript, QTextBrowser)
                   else getattr(self.transcript, "browser", None))
        if isinstance(browser, QTextBrowser):
            browser.setOpenExternalLinks(False)
            if not getattr(browser, "_aikit_chat_actions_connected", False):
                browser.anchorClicked.connect(self._handle_transcript_link)
                browser._aikit_chat_actions_connected = True

    def _handle_transcript_link(self, url: QUrl) -> None:
        if url.scheme() == "tfcc-chat-action":
            self._handle_message_action(url.host(), url.path().lstrip("/"))
        else:
            QDesktopServices.openUrl(url)

    def _handle_message_action(self, action: str, message_id: str) -> None:
        actions = {
            "copy-prompt": ("user", self._copy_message),
            "copy-markdown": ("assistant", self._copy_message),
        }
        if action in actions:
            expected_role, callback = actions[action]
            callback(message_id, expected_role)
        elif action == "save-markdown":
            self._save_message_markdown(message_id)
        elif action == "regenerate-message" and not self._busy:
            self._regenerate_message(message_id)
        elif action == "read-aloud":
            self._read_aloud(message_id)
        elif action == "stop-speaking":
            self._stop_speaking()
        elif action == "edit-prompt" and not self._busy:
            self._edit_message(message_id)
        elif action == "toggle-reasoning":
            if message_id in self._expanded_reasoning:
                self._expanded_reasoning.remove(message_id)
            else:
                self._expanded_reasoning.add(message_id)
            conv = self.kit.conversations.load(self._conversation_id) or {}
            self._render(
                conv.get("messages", []),
                self._stream_text if self._busy else "",
                self._tool_events if self._busy else [],
            )

    def _copy_message(self, message_id: str, role: str) -> None:
        conv = self.kit.conversations.load(self._conversation_id) or {"messages": []}
        message = next((item for item in conv["messages"]
                        if str(item.get("id", "")) == message_id
                        and item.get("role") == role), None)
        if message:
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(str(message.get("text", "")))
            self._show_status(
                "Copied response Markdown." if role == "assistant"
                else "Copied prompt.")

    def _regenerate_message(self, assistant_id: str) -> None:
        conv = self.kit.conversations.load(self._conversation_id) or {"messages": []}
        messages = conv.get("messages", [])
        assistant_index = next(
            (i for i, message in enumerate(messages)
             if str(message.get("id", "")) == assistant_id
             and message.get("role") == "assistant"), -1)
        user_index = next(
            (i for i in range(assistant_index - 1, -1, -1)
             if messages[i].get("role") == "user"), -1)
        if user_index < 0:
            return
        prompt = str(messages[user_index].get("text", ""))
        while len(messages) > user_index + 1:
            self.kit.conversations.pop_last(self._conversation_id)
            messages.pop()
        self._start_prompt(prompt, append_user=False)

    def _save_message_markdown(self, message_id: str) -> None:
        conv = self.kit.conversations.load(self._conversation_id) or {"messages": []}
        message = next(
            (item for item in conv.get("messages", [])
             if str(item.get("id", "")) == message_id
             and item.get("role") == "assistant"), None)
        if message is None:
            self._show_status("This response is no longer available.", error=True)
            return
        response_markdown = str(message.get("text", ""))
        suggested_name = _suggest_response_markdown_filename(
            response_markdown, Path.cwd())
        suggested_path = str(Path.cwd() / suggested_name)
        path, _ = QFileDialog.getSaveFileName(
            self, "Save response as Markdown", suggested_path,
            "Markdown files (*.md)")
        if not path:
            self._show_status("Save cancelled.")
            return
        if not path.lower().endswith(".md"):
            path += ".md"
        try:
            with open(path, "w", encoding="utf-8") as file:
                file.write(response_markdown)
        except OSError as exc:
            self._show_status(f"Could not save response: {exc}", error=True,
                              timeout_ms=0)
            return
        self._show_status(f"Response saved to {path}.")

    def _read_aloud(self, message_id: str) -> None:
        from rama_shell_v5.context_panel import is_speaking, speak, stop_speaking
        if is_speaking():
            stop_speaking()
            self._speech_timer.stop()
            self._show_status("Speech stopped.")
            self._render_current_messages()
            return
        conv = self.kit.conversations.load(self._conversation_id) or {"messages": []}
        messages = conv.get("messages", [])
        message = next(
            (item for item in messages
             if str(item.get("id", "")) == message_id
             and item.get("role") == "assistant"), None)
        if message is None and not message_id:
            message = next(
                (item for item in reversed(messages)
                 if item.get("role") == "assistant"), None)
        if message is None:
            self._show_status("This response is no longer available.", error=True)
            return
        document = QTextDocument()
        document.setMarkdown(str(message.get("text", "")))
        text = document.toPlainText().strip()
        if not text:
            self._show_status("This response has no text to read.")
            return
        speak(text)
        self._speech_timer.start()
        self._show_status("Reading response aloud.")
        self._render_current_messages()

    def _stop_speaking(self) -> None:
        from rama_shell_v5.context_panel import stop_speaking
        stop_speaking()
        self._speech_timer.stop()
        self._show_status("Speech stopped.")
        self._render_current_messages()

    def _refresh_speech_actions(self) -> None:
        from rama_shell_v5.context_panel import is_speaking
        if is_speaking():
            return
        self._speech_timer.stop()
        self._render_current_messages()

    def _render_current_messages(self) -> None:
        conv = self.kit.conversations.load(self._conversation_id) or {}
        self._render(
            conv.get("messages", []),
            self._stream_text if self._busy else "",
            self._tool_events if self._busy else [],
        )

    def _on_splitter_moved(self, position: int, _index: int) -> None:
        if not self._sidebar_collapsed and position >= 180:
            self._sidebar_width = min(position, 420)

    def _toggle_sidebar(self) -> None:
        collapsed = not self._sidebar_collapsed
        self._sidebar_collapsed = collapsed
        self._side_toggle.setText("›" if collapsed else "‹")
        self._side_toggle.setToolTip(
            "Expand conversations" if collapsed else "Collapse conversations")
        for w in self._side_extras:
            if w in (self._rename_editor, self._rename_actions_widget):
                w.setVisible(not collapsed and self._renaming)
            elif w is self.side_title:
                w.setVisible(not collapsed and not self._renaming)
            else:
                w.setVisible(not collapsed)
        # A hidden widget keeps its stretch factor and the box layout then
        # spreads the remaining items out — zero it while collapsed so the
        # toggle button stays in the same spot.
        self._side_layout.setStretchFactor(
            self.conversation_list, 0 if collapsed else 1)
        if collapsed:
            sizes = self.splitter.sizes()
            if sizes and sizes[0] >= 180:
                self._sidebar_width = min(sizes[0], 420)
            target_width = self._SIDEBAR_COLLAPSED_W
        else:
            target_width = min(max(self._sidebar_width, 180), 420)
        if self._sidebar_animation is not None:
            self._sidebar_animation.stop()
        start_width = max(self._sidebar.width(), 1)
        self._sidebar.setMinimumWidth(0)
        self._sidebar.setMaximumWidth(start_width)
        animation = QPropertyAnimation(self._sidebar, b"maximumWidth", self)
        animation.setDuration(220)
        animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        animation.setStartValue(start_width)
        animation.setEndValue(target_width)
        self._sidebar_animation = animation

        def finish() -> None:
            if collapsed:
                self._sidebar.setMinimumWidth(target_width)
                self._sidebar.setMaximumWidth(target_width)
            else:
                self._sidebar.setMinimumWidth(180)
                self._sidebar.setMaximumWidth(420)
                total = self.splitter.width() - self.splitter.handleWidth()
                if total > target_width:
                    self.splitter.setSizes([target_width, total - target_width])
                else:
                    self._sidebar.resize(target_width, self._sidebar.height())

        animation.finished.connect(finish)
        animation.start()
        self._side_toggle.setAccessibleName(
            "Expand conversations" if collapsed else "Collapse conversations")

    def refresh_providers(self) -> None:
        current = self.provider_combo.currentData()
        self.provider_combo.blockSignals(True)
        self.provider_combo.clear()
        active_pid, active_model = self.kit.current_engine()
        providers = self.kit.configured_providers()
        for pid, label in self.kit.available_providers():
            if pid in providers:
                self.provider_combo.addItem(label, pid)
        if current:
            idx = self.provider_combo.findData(current)
        else:
            idx = self.provider_combo.findData(active_pid)
        if idx >= 0:
            self.provider_combo.setCurrentIndex(idx)
        self.provider_combo.blockSignals(False)
        self._populate_models(active_model)
        if hasattr(self, "_content_stack"):
            conv = self.kit.conversations.load(self._conversation_id) or {}
            self._update_empty_state(conv.get("messages", []))

    def _on_engine_changed(self, provider_id: str, model: str) -> None:
        index = self.provider_combo.findData(provider_id)
        if index >= 0:
            self.provider_combo.setCurrentIndex(index)
            self._populate_models(model)
        conv = self.kit.conversations.load(self._conversation_id) or {}
        self._update_empty_state(conv.get("messages", []))

    def _provider_changed(self, _index: int) -> None:
        self._populate_models("")

    def _populate_models(self, preferred: str) -> None:
        pid = self.provider_combo.currentData()
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItem("Auto", "auto")
        if pid:
            models = self.kit.models_for(pid)
            default = self.kit.config.get(f"providers.{pid}.default_model", "")
            for model in models:
                self.model_combo.addItem(model, model)
            target = preferred or default or "auto"
            idx = self.model_combo.findData(target)
            if idx < 0 and self.model_combo.count():
                idx = 0
            if idx >= 0:
                self.model_combo.setCurrentIndex(idx)
        self.model_combo.blockSignals(False)

    def _model_changed(self, _index: int) -> None:
        pass

    def _selected_engine(self) -> tuple[str, str]:
        pid = self.provider_combo.currentData()
        model = self.model_combo.currentData()
        if pid:
            if (not model or model == "auto"
                    or str(model).startswith(("Auto", "Run Process"))):
                model = (self.kit.config.get(f"providers.{pid}.default_model", "")
                         or (self.kit.models_for(pid) or [""])[0])
            if model:
                return str(pid), str(model)
        return self.kit.current_engine()

    def refresh_conversations(self) -> None:
        current = self._conversation_id
        search_query = self.search_box.text().lower().strip()
        filter_type = self.filter_combo.currentText()
        self.conversation_list.blockSignals(True)
        self.conversation_list.clear()
        
        import time
        now = time.time()
        week_ago = now - (7 * 24 * 60 * 60)
        
        for conv in self.kit.conversations.list():
            conv_data = self.kit.conversations.load(conv["id"])
            messages = conv_data.get("messages", []) if conv_data else []
            latest_assistant = next(
                (str(message.get("id", "")) for message in reversed(messages)
                 if message.get("role") == "assistant"), "")
            previous_assistant = self._known_assistant_ids.get(conv["id"])
            if previous_assistant is None:
                self._known_assistant_ids[conv["id"]] = latest_assistant
            elif latest_assistant and latest_assistant != previous_assistant:
                if conv["id"] != self._conversation_id:
                    self._unread_conversations.add(conv["id"])
                self._known_assistant_ids[conv["id"]] = latest_assistant
            preview = next(
                (str(message.get("text", "")).strip().replace("\n", " ")
                 for message in reversed(messages) if message.get("text", "").strip()),
                "No messages yet")
            
            # Filter by dropdown
            if filter_type == "Recent (7 days)":
                if conv.get("updated", 0) < week_ago:
                    continue
            elif filter_type == "With images":
                if not conv_data or not any(m.get("images") for m in conv_data.get("messages", [])):
                    continue
            
            # Filter by search query
            if search_query and conv_data:
                title = conv["title"] or ""
                messages_text = " ".join(m.get("text", "") for m in conv_data.get("messages", []))
                if search_query not in title.lower() and search_query not in messages_text.lower():
                    continue
            
            item = QListWidgetItem(conv["title"] or "New chat")
            item.setData(Qt.ItemDataRole.UserRole, conv["id"])
            item.setData(_PREVIEW_ROLE, preview)
            item.setData(_UPDATED_ROLE, _relative_time(conv.get("updated", 0), now))
            item.setData(_UNREAD_ROLE, conv["id"] in self._unread_conversations)
            item.setToolTip(
                f"{conv['title'] or 'New chat'}\n{preview}\n"
                f"Updated {_relative_time(conv.get('updated', 0), now)}")
            self.conversation_list.addItem(item)
            if conv["id"] == current:
                self.conversation_list.setCurrentItem(item)
        self.conversation_list.blockSignals(False)

    def _on_search_changed(self, text: str) -> None:
        """Handle search box text changes."""
        self.refresh_conversations()

    def _on_filter_changed(self, index: int) -> None:
        """Handle filter dropdown changes."""
        self.refresh_conversations()

    def new_conversation(self) -> None:
        conv = self.kit.conversations.create()
        self._load_conversation(conv["id"])
        self.refresh_conversations()

    def _load_conversation(self, conv_id: str) -> None:
        conv = self.kit.conversations.load(conv_id)
        if not conv:
            return
        self._conversation_id = conv_id
        self._stream_text = ""
        self._unread_conversations.discard(conv_id)
        messages = conv.get("messages", [])
        latest_assistant = next(
            (str(message.get("id", "")) for message in reversed(messages)
             if message.get("role") == "assistant"), "")
        self._known_assistant_ids[conv_id] = latest_assistant
        self._render(messages)
        for row in range(self.conversation_list.count()):
            item = self.conversation_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == conv_id:
                item.setData(_UNREAD_ROLE, False)
                self.conversation_list.blockSignals(True)
                self.conversation_list.setCurrentItem(item)
                self.conversation_list.blockSignals(False)
                break

    def _on_conversation_selected(self, current, _previous) -> None:
        if current is not None and not self._busy:
            self._load_conversation(current.data(Qt.ItemDataRole.UserRole))

    def rename_conversation(self) -> None:
        conv = self.kit.conversations.load(self._conversation_id)
        if not conv:
            return
        self._renaming = True
        self.side_title.hide()
        self._rename_editor.setText(conv.get("title", ""))
        self._rename_editor.show()
        self._rename_actions_widget.show()
        self._rename_editor.setFocus()
        self._rename_editor.selectAll()

    def _cancel_rename(self) -> None:
        self._renaming = False
        self._rename_editor.hide()
        self._rename_actions_widget.hide()
        if not self._sidebar_collapsed:
            self.side_title.show()

    def _save_rename(self) -> None:
        title = self._rename_editor.text().strip()
        if not title:
            self._show_status("Enter a conversation name.", error=True)
            self._rename_editor.setFocus()
            return
        self.kit.conversations.rename(self._conversation_id, title)
        self._cancel_rename()
        self._show_status("Conversation renamed.")

    def delete_conversation(self) -> None:
        if not self._conversation_id:
            return
        conversation_id = self._conversation_id
        self._show_status(
            "Delete this conversation? This action cannot be undone.",
            error=True,
            actions=(("Delete", lambda: self._delete_conversation(conversation_id)),
                     ("Cancel", self._hide_status)),
        )

    def _delete_conversation(self, conversation_id: str) -> None:
        self.kit.conversations.delete(conversation_id)
        if self._conversation_id == conversation_id:
            self._conversation_id = ""
            remaining = self.kit.conversations.list()
            if remaining:
                self._load_conversation(remaining[0]["id"])
            else:
                self.new_conversation()
        else:
            self.refresh_conversations()
        self._show_status("Conversation deleted.")

    @staticmethod
    def _message_time(message: dict) -> str:
        try:
            return datetime.fromtimestamp(float(message.get("ts", 0))).strftime("%H:%M")
        except (OverflowError, OSError, TypeError, ValueError):
            return ""

    def _transcript_markdown(self, messages, pending: str = "",
                             tool_events: list | None = None) -> str:
        """Build semantic Markdown for VRIE, never pre-rendered HTML."""
        parts = []
        for message in messages:
            role = "You" if message.get("role") == "user" else "Assistant"
            timestamp = self._message_time(message)
            suffix = f" · {timestamp}" if timestamp else ""
            content = str(message.get("text", "")).strip()
            if message.get("images"):
                content = f"*{len(message['images'])} image attachment(s)*\n\n{content}".strip()
            if not content:
                content = "*(empty message)*"
            entry = f"#### {role}{suffix}\n\n{content}"
            if message.get("reasoning"):
                message_id = str(message.get("id", ""))
                expanded = message_id in self._expanded_reasoning
                label = "Hide reasoning" if expanded else "Show reasoning"
                toggle_uri = self._message_action_uri(
                    "toggle-reasoning", message_id)
                entry += f"\n\n[{label}]({toggle_uri})"
                if expanded:
                    entry += f"\n\n{message['reasoning']}"
            if message.get("total_tokens"):
                entry += f"\n\n*{message['total_tokens']} tokens*"
            parts.append(entry)
        if tool_events:
            names = list(dict.fromkeys(
                str(event.get("name", "tool")) for event in tool_events))
            label = ", ".join(names)
            parts.append(
                f"> **Tools {'running' if self._busy else 'used'}:** {label}")
        if pending or self._busy:
            status = "Streaming" if pending else "Thinking"
            content = pending.strip() or "Waiting for the first response token…"
            parts.append(f"#### Assistant · {status}\n\n{content} ▍")
        return "\n\n".join(parts)

    def _markdown(self, messages, pending: str = "", tool_events: list = None) -> str:
        """Render messages to HTML with enhanced markdown support."""
        parts = []
        total_tokens = 0
        context_limit = int(self.kit.config.get("generation.context_limit", 128000))
        warning_threshold = int(context_limit * 0.8)
        
        for message in messages:
            user_message = message.get("role") == "user"
            role = "You" if user_message else "Assistant"
            timestamp = self._message_time(message)
            timestamp_html = (
                f'<span class="message-time">{timestamp}</span>' if timestamp else "")
            content = message.get("text", "")
            
            # Render images if present
            images = message.get("images", [])
            if images:
                content = f"*{len(images)} image attachment(s)*\n\n" + content
            
            # Render reasoning chain if present (for o1/o3 models)
            reasoning_html = ""
            if message.get("reasoning"):
                message_id = str(message.get("id", ""))
                expanded = message_id in self._expanded_reasoning
                label = "Hide reasoning" if expanded else "Show reasoning"
                toggle_uri = self._message_action_uri(
                    "toggle-reasoning", message_id)
                reasoning_html = (
                    '<div class="reasoning-details">'
                    f'<a href="{escape(toggle_uri, quote=True)}" '
                    f'class="reasoning-summary">{label}</a>')
                if expanded:
                    rendered_reasoning = self._markdown_renderer.render(
                        str(message["reasoning"]), include_images=False)
                    reasoning_html += (
                        f'<div class="reasoning-content">{rendered_reasoning}</div>')
                reasoning_html += "</div>"
            
            # Render markdown to HTML
            rendered_content = self._markdown_renderer.render(content, include_images=False)
            # Add token usage if available
            metadata = ""
            if message.get("total_tokens"):
                total_tokens += message["total_tokens"]
                pt = message.get("prompt_tokens", 0)
                ct = message.get("completion_tokens", 0)
                tt = message["total_tokens"]
                metadata = f'<div class="message-metadata">{tt} tokens ({pt} + {ct})</div>'
            
            role_class = "user-message" if user_message else "assistant-message"
            card_color = squircle_theme.t.pressed if user_message else squircle_theme.t.panel
            card_border = squircle_theme.t.accent if user_message else squircle_theme.t.border
            parts.append(
                f'<div class="message-block {role_class}" style="margin:14px 0;padding:16px;'
                f'border:1px solid {card_border};border-radius:16px;background:{card_color};">'
                f'<h3 class="message-role" style="font-size:13px;font-weight:600;'
                f'margin:0 0 10px;color:{squircle_theme.t.text}">'
                f'{role}{timestamp_html}</h3>'
                f'{reasoning_html}{rendered_content}{metadata}</div>')
        
        # Keep tool activity available without repeating argument/result payloads.
        if tool_events:
            names = list(dict.fromkeys(
                escape(str(event.get("name", "tool"))) for event in tool_events))
            state = "running" if self._busy else "used"
            parts.append(
                f'<details class="tool-event"><summary>Tools {state} '
                f'({len(tool_events)})</summary><p>{", ".join(names)}</p></details>')
        
        if pending:
            rendered_pending = self._markdown_renderer.render(pending, include_images=False)
            parts.append(
                '<div class="message-block assistant-message streaming-message">'
                '<h3 class="message-role">Assistant <span class="streaming-label">Streaming</span></h3>'
                f'{rendered_pending}<span class="streaming-cursor">▍</span></div>')
        elif self._busy:
            parts.append(
                '<div class="message-block assistant-message streaming-message">'
                '<h3 class="message-role">Assistant <span class="streaming-label">Thinking</span></h3>'
                '<p>Waiting for the first response token…</p></div>')
        
        html = "\n".join(parts)
        
        # Add conversation total at the top with warning if near limit
        if total_tokens > 0:
            warning = ""
            if total_tokens >= warning_threshold:
                percentage = int((total_tokens / context_limit) * 100)
                warning = f' <span class="warning">{percentage}% of context limit</span>'
            total_html = f'<div class="conversation-tokens">Total: {total_tokens} tokens{warning}</div>'
            html = total_html + html
        
        return html

    def _markdown_document(self, source: str) -> str:
        rendered = self._markdown_renderer.render(source, include_images=False)
        css = self._markdown_renderer.get_css(self._markdown_palette)
        css = css.removeprefix("<style>").removesuffix("</style>")
        tokens = squircle_theme.t
        return (
            "<html><head><style>"
            f"body {{ margin: 0; color: {tokens.text}; background: transparent; "
            "font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; "
            "line-height: 1.6; }"
            f"{css}</style></head><body>{rendered}</body></html>")

    def _add_native_action_footer(self, card: QFrame, message: dict) -> None:
        role = message.get("role")
        message_id = str(message.get("id", ""))
        if not message_id or role not in ("assistant", "user"):
            return
        if role == "assistant":
            actions = [
                ("Copy markdown", "copy-markdown"),
                ("Save .md", "save-markdown"),
                ("Regenerate", "regenerate-message"),
                self._speech_action(),
            ]
        else:
            actions = [("Copy prompt", "copy-prompt"),
                       ("Edit prompt", "edit-prompt")]

        footer = QFrame(card)
        footer.setObjectName("AIChatMessageActionFooter")
        row = QHBoxLayout(footer)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(6)
        for label, action in actions:
            button = SquircleButton(
                label, variant="outline", radius=9, parent=footer)
            button.setAccessibleName(f"{label} for {role} message")
            button.setEnabled(
                not (action in ("regenerate-message", "edit-prompt")
                     and self._busy))
            button.clicked.connect(
                lambda _checked=False, action=action, mid=message_id:
                self._handle_message_action(action, mid))
            row.addWidget(button)
            self._message_action_buttons[(message_id, action)] = button
        row.addStretch(1)
        footer.setStyleSheet(
            "QFrame#AIChatMessageActionFooter { "
            f"border: 1px solid {squircle_theme.t.border}; "
            f"border-radius: 12px; background: {squircle_theme.t.hover}; }}")
        card.layout().addWidget(footer)

    def _build_native_message_card(self, message: dict, *, pending: str = "",
                                  thinking: bool = False) -> QFrame:
        user_message = message.get("role") == "user"
        card = QFrame(self.transcript.content)
        card.setObjectName(
            "AIChatUserMessage" if user_message else "AIChatAssistantMessage")
        card.setStyleSheet(
            f"QFrame#{card.objectName()} {{ border: 1px solid "
            f"{squircle_theme.t.accent if user_message else squircle_theme.t.border}; "
            f"border-radius: 16px; background: "
            f"{squircle_theme.t.pressed if user_message else squircle_theme.t.panel}; }}")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 13, 16, 13)
        layout.setSpacing(8)
        role = "You" if user_message else "Assistant"
        if thinking:
            status = "Streaming" if pending else "Thinking"
            role = f"{role} · {status}"
        timestamp = self._message_time(message)
        header = QHBoxLayout()
        identity = QLabel(role, card)
        identity.setStyleSheet(
            f"color: {squircle_theme.t.text}; font-weight: 600; font-size: 13px;")
        header.addWidget(identity)
        header.addStretch(1)
        if timestamp:
            time_label = QLabel(timestamp, card)
            time_label.setStyleSheet(
                f"color: {squircle_theme.t.text_muted}; font-size: 11px;")
            header.addWidget(time_label)
        layout.addLayout(header)

        content = str(message.get("text", "")).strip()
        if message.get("images"):
            content = (f"*{len(message['images'])} image attachment(s)*\n\n"
                       f"{content}").strip()
        if pending:
            content = pending
        elif thinking:
            content = "Waiting for the first response token…"
        elif not content:
            content = "*(empty message)*"
        body = _ChatMarkdownBrowser(card)
        body.setPalette(self._markdown_palette)
        body.set_document_html(self._markdown_document(content))
        layout.addWidget(body)

        reasoning = str(message.get("reasoning", "")).strip()
        message_id = str(message.get("id", ""))
        if reasoning and message_id:
            expanded = message_id in self._expanded_reasoning
            toggle = SquircleButton(
                "Hide reasoning" if expanded else "Show reasoning",
                variant="ghost", radius=8, parent=card)
            toggle.clicked.connect(
                lambda _checked=False, mid=message_id:
                self._toggle_message_reasoning(mid))
            layout.addWidget(toggle, 0, Qt.AlignmentFlag.AlignLeft)
            if expanded:
                reasoning_view = _ChatMarkdownBrowser(card)
                reasoning_view.setPalette(self._markdown_palette)
                reasoning_view.set_document_html(self._markdown_document(reasoning))
                layout.addWidget(reasoning_view)

        if message.get("total_tokens"):
            metadata = QLabel(f"{message['total_tokens']} tokens", card)
            metadata.setStyleSheet(
                f"color: {squircle_theme.t.text_muted}; font-size: 11px;")
            layout.addWidget(metadata)
        if not thinking:
            self._add_native_action_footer(card, message)
        return card

    def _toggle_message_reasoning(self, message_id: str) -> None:
        if message_id in self._expanded_reasoning:
            self._expanded_reasoning.remove(message_id)
        else:
            self._expanded_reasoning.add(message_id)
        self._render_current_messages()

    def _render_native_transcript(self, messages, pending: str = "",
                                  tool_events: list | None = None) -> None:
        self.transcript.clear_cards()
        self._message_action_buttons.clear()
        total_tokens = sum(int(message.get("total_tokens", 0) or 0)
                           for message in messages)
        if total_tokens:
            limit = int(self.kit.config.get("generation.context_limit", 128000))
            warning = " · approaching context limit" if total_tokens >= limit * .8 else ""
            summary = QLabel(f"Conversation tokens: {total_tokens}{warning}",
                             self.transcript.content)
            summary.setStyleSheet(
                f"color: {squircle_theme.t.text_muted}; font-size: 12px; "
                f"background: {squircle_theme.t.hover}; border-radius: 10px; "
                "padding: 7px 10px;")
            self.transcript.add_card(summary)
        for message in messages:
            self.transcript.add_card(self._build_native_message_card(message))
        if tool_events:
            names = list(dict.fromkeys(
                str(event.get("name", "tool")) for event in tool_events))
            activity = QLabel(
                f"Tools {'running' if self._busy else 'used'}: {', '.join(names)}",
                self.transcript.content)
            activity.setWordWrap(True)
            activity.setStyleSheet(
                f"color: {squircle_theme.t.text_muted}; padding: 8px; "
                f"background: {squircle_theme.t.hover}; border-radius: 10px;")
            self.transcript.add_card(activity)
        if pending or self._busy:
            streaming_message = {
                "role": "assistant", "text": pending,
            }
            self.transcript.add_card(self._build_native_message_card(
                streaming_message, pending=pending, thinking=not bool(pending)))

    def _render(self, messages, pending: str = "", tool_events: list = None) -> None:
        self._connect_transcript_actions()
        self._update_empty_state(messages)
        html = self._markdown(messages, pending, tool_events or [])
        
        # Add CSS for enhanced rendering
        css = self._markdown_renderer.get_css(self._markdown_palette)
        css = css.removeprefix("<style>").removesuffix("</style>")
        t = squircle_theme.t
        full_html = f"""
        <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; line-height: 1.6; color: {t.text}; background: transparent; }}
        {css}
        .message-block {{ margin: 14px 0; padding: 16px; border: 1px solid {t.border}; border-radius: 16px; background: {t.panel}; animation: chat-fade-in .18s ease-out both; }}
        .user-message {{ background: {t.pressed}; border-color: {t.accent}; }}
        .message-role {{ font-size: 13px; font-weight: 600; margin: 0 0 10px 0; color: {t.text}; }}
        .message-time {{ float: right; font-size: 11px; font-weight: 400; color: {t.text_muted}; }}
        .streaming-label {{ color: {t.accent}; font-size: 11px; font-weight: 500; }}
        .streaming-cursor {{ color: {t.accent}; animation: chat-cursor-blink 1s steps(2) infinite; }}
        .message-metadata {{ font-size: 11px; color: {t.text_muted}; margin-top: 8px; }}
        .conversation-tokens {{ font-size: 12px; color: {t.text_muted}; padding: 8px 12px; background: {t.hover}; border-radius: 10px; margin-bottom: 16px; }}
        .warning {{ color: {t.accent}; font-weight: 600; }}
        .reasoning-details, .tool-event {{ margin: 10px 0; color: {t.text_muted}; }}
        .reasoning-summary, .tool-event summary {{ cursor: pointer; color: {t.text_muted}; font-size: 12px; font-weight: 600; user-select: none; }}
        .reasoning-content {{ margin-top: 8px; padding: 12px; background: {t.hover}; border-radius: 10px; font-size: 13px; }}
        @keyframes chat-fade-in {{ from {{ opacity: .7; transform: translateY(3px); }} to {{ opacity: 1; transform: translateY(0); }} }}
        @keyframes chat-cursor-blink {{ 50% {{ opacity: 0; }} }}
        </style>
        {html}
        """
        self._chat_document = full_html
        
        # Smart auto-scroll: detect if user was near bottom before render
        if hasattr(self.transcript, "browser"):
            bar = self.transcript.browser.verticalScrollBar()
        else:
            bar = self.transcript.verticalScrollBar()
        
        was_at_bottom = bar.value() >= bar.maximum() - 100
        current_value = bar.value()
        
        if getattr(self.transcript, "_native_action_footers", False):
            self._render_native_transcript(messages, pending, tool_events or [])
        elif hasattr(self.transcript, "set_transcript"):
            self.transcript.set_transcript(
                full_html,
                self._transcript_markdown(messages, pending, tool_events or []))
        elif hasattr(self.transcript, "set_markdown"):
            self.transcript.set_markdown(
                self._transcript_markdown(messages, pending, tool_events or []))
        elif hasattr(self.transcript, "setHtml"):
            self.transcript.setHtml(full_html)
        else:
            self.transcript.setHtml(full_html)
        
        # Only auto-scroll if user was near bottom or it's a new message
        if was_at_bottom or pending:
            bar.setValue(bar.maximum())
        else:
            # Restore previous position if user was reading earlier content
            bar.setValue(current_value)

    def _composer_submit(self, text: str) -> None:
        if not self._busy:
            self._start_prompt(text.strip(), append_user=True)

    def send(self) -> None:
        prompt = self.composer.toPlainText().strip()
        if not prompt:
            return
        self._start_prompt(prompt, append_user=True)

    def regenerate(self) -> None:
        if self._busy or not self._conversation_id:
            return
        conv = self.kit.conversations.load(self._conversation_id) or {"messages": []}
        messages = conv.get("messages", [])
        if messages and messages[-1].get("role") == "assistant":
            self.kit.conversations.pop_last(self._conversation_id, "assistant")
            conv = self.kit.conversations.load(self._conversation_id) or {"messages": []}
            messages = conv.get("messages", [])
        if not messages or messages[-1].get("role") != "user":
            self._show_status("There is no previous user message to regenerate.")
            return
        self._start_prompt(str(messages[-1].get("text", "")), append_user=False)

    def edit_last_message(self) -> None:
        """Edit the last user message and regenerate the response."""
        self._edit_message()

    def _edit_message(self, message_id: str | None = None) -> None:
        if self._busy or not self._conversation_id:
            return
        conv = self.kit.conversations.load(self._conversation_id) or {"messages": []}
        messages = conv.get("messages", [])
        user_index = next(
            (i for i in range(len(messages) - 1, -1, -1)
             if messages[i].get("role") == "user"
             and (message_id is None
                  or str(messages[i].get("id", "")) == message_id)), -1)
        if user_index < 0:
            self._show_status("There is no user message to edit.")
            return
        self._edit_conversation_id = self._conversation_id
        self._edit_message_id = str(messages[user_index].get("id", ""))
        self._inline_editor.setPlainText(str(messages[user_index].get("text", "")))
        self._hide_status()
        self._edit_panel.show()
        self._inline_editor.setFocus()

    def _cancel_inline_edit(self) -> None:
        self._edit_conversation_id = ""
        self._edit_message_id = ""
        self._edit_panel.hide()

    def _save_inline_edit(self) -> None:
        new_text = self._inline_editor.toPlainText().strip()
        if self._conversation_id != self._edit_conversation_id:
            self._show_status("Switch back to the conversation being edited.", error=True)
            self._cancel_inline_edit()
            return
        conv = self.kit.conversations.load(self._conversation_id) or {"messages": []}
        messages = conv.get("messages", [])
        index = next(
            (i for i, message in enumerate(messages)
             if str(message.get("id", "")) == self._edit_message_id), -1)
        if not new_text:
            self._show_status("Enter a message before saving.", error=True)
            return
        if index < 0:
            self._show_status("This message can no longer be edited.", error=True)
            self._cancel_inline_edit()
            return
        if messages[index].get("role") != "user":
            self._show_status("This message can no longer be edited.", error=True)
            self._cancel_inline_edit()
            return
        original_text = str(messages[index].get("text", ""))
        self._cancel_inline_edit()
        if new_text == original_text:
            return
        while len(messages) > index + 1:
            self.kit.conversations.pop_last(self._conversation_id)
            messages.pop()
        self.kit.conversations.pop_last(self._conversation_id, "user")
        self._start_prompt(new_text, append_user=True)

    def export_conversation(self, format: str = "md") -> None:
        """Export the current conversation to a file."""
        if not self._conversation_id:
            self._show_status("No conversation selected.")
            return
        
        conv = self.kit.conversations.load(self._conversation_id)
        if not conv:
            return
        
        title = conv.get("title", "conversation")
        messages = conv.get("messages", [])
        
        if format == "md":
            content = self._export_markdown(conv)
            default_name = f"{title}.md"
            filter_str = "Markdown files (*.md)"
        elif format == "json":
            content = self._export_json(conv)
            default_name = f"{title}.json"
            filter_str = "JSON files (*.json)"
        else:
            return
        
        path, _ = QFileDialog.getSaveFileName(
            self, f"Export as {format.upper()}", default_name, filter_str
        )
        
        if path:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)
                self._show_status(f"Conversation exported to {path}.")
            except Exception as exc:
                self._show_status(f"Export failed: {exc}", error=True, timeout_ms=0)

    def _export_markdown(self, conv: dict) -> str:
        """Export conversation as Markdown with metadata."""
        lines = []
        lines.append(f"# {conv.get('title', 'Conversation')}")
        lines.append("")
        
        # Metadata
        lines.append("## Metadata")
        lines.append(f"- Created: {conv.get('created', 0)}")
        lines.append(f"- Updated: {conv.get('updated', 0)}")
        lines.append(f"- Messages: {len(conv.get('messages', []))}")
        lines.append("")
        
        # Messages
        for msg in conv.get("messages", []):
            role = msg.get("role", "unknown").capitalize()
            lines.append(f"### {role}")
            
            # Add metadata if available
            if msg.get("provider"):
                lines.append(f"*Provider: {msg.get('provider')}*")
            if msg.get("model"):
                lines.append(f"*Model: {msg.get('model')}*")
            if msg.get("total_tokens"):
                lines.append(f"*Tokens: {msg.get('total_tokens')} ({msg.get('prompt_tokens', 0)} + {msg.get('completion_tokens', 0)})*")
            
            lines.append("")
            lines.append(msg.get("text", ""))
            lines.append("")
            lines.append("---")
            lines.append("")
        
        return "\n".join(lines)

    def _export_json(self, conv: dict) -> str:
        """Export conversation as JSON."""
        import json
        return json.dumps(conv, indent=2, ensure_ascii=False)

    def _start_prompt(self, prompt: str, *, append_user: bool) -> None:
        if self._busy:
            return
        pid, model = self._selected_engine()
        if not pid:
            self._show_status("Add a provider in Settings before sending a message.")
            return
        if not model:
            self._show_status("Choose a model for the active provider.")
            return
        history = self.kit.conversations.history_for_model(self._conversation_id, limit=40)
        
        # Process attachments for multimodal support
        images = []
        if self.editor_adapter is None:
            # Check composer attachments only when not editing a document
            shell = getattr(self, "_composer_shell", None)
            if shell:
                for att in shell.attachments():
                    if att.kind == "image":
                        encoded = self._encode_image(att.path)
                        if encoded:
                            images.append(encoded)
        
        if append_user:
            self.kit.conversations.append(self._conversation_id, "user", prompt, images=images if images else None)
        elif history and history[-1].get("role") == "user":
            history = history[:-1]
        self._active_provider_id, self._active_model = pid, model
        self._active_conversation_id = self._conversation_id
        self._current_prompt = prompt
        self._stream_text = ""
        self.composer.clear()
        conv = self.kit.conversations.load(self._conversation_id) or {"messages": []}
        self._render(conv["messages"])

        tools = None
        system = build_style(self.kit.config.get("style", ""), self.kit.app_name) + CHAT_SUFFIX
        if self.editor_adapter is not None:
            editor_cfg = self.kit.config.get("editor", {})
            doc_tools = DocumentTools(
                self.editor_adapter,
                confirm=self._confirm_edit,
                policy=editor_cfg.get("confirm", "destructive"),
            )
            tools = CompositeToolSet(doc_tools, self.kit.tools)
            note_text = self.editor_adapter.text()
            selection = self.editor_adapter.selection()
            selected = note_text[selection[0]:selection[1]] if selection else ""
            system = build_note_system(
                self.kit.config.get("style", ""), self.kit.config.get("edit_scope", "light"),
                self.kit.app_name, self.editor_adapter.title(), note_text, selected,
                int(editor_cfg.get("context_chars", 120000)),
            )
        else:
            tools = self.kit.tools if self.kit.tools.specs() else None
        self._toolset = tools
        self.controller.start(pid, model, system, history, prompt, tools, images=images if images else None)

    def _confirm_edit(self, title: str, removed: str, added: str) -> bool:
        details = ""
        if removed:
            details += "\n\nRemoving:\n" + removed[:800]
        if added:
            details += "\n\nAdding:\n" + added[:800]
        answer = QMessageBox.question(
            self, title, "The AI wants to modify the attached note." + details,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _encode_image(self, path: str) -> str:
        """Encode image to base64 with size optimization for multimodal models.
        
        Resizes images larger than 2048x2048 and optimizes PNG compression.
        Returns base64-encoded string.
        """
        import base64
        import io
        
        try:
            from PIL import Image
            img = Image.open(path)
            
            # Convert to RGB if necessary (removes alpha channel for compatibility)
            if img.mode in ("RGBA", "LA", "P"):
                # Create white background
                background = Image.new("RGB", img.size, (255, 255, 255))
                if img.mode == "P":
                    img = img.convert("RGBA")
                if img.mode in ("RGBA", "LA"):
                    background.paste(img, mask=img.split()[-1])  # Use alpha channel as mask
                    img = background
                else:
                    img = img.convert("RGB")
            elif img.mode != "RGB":
                img = img.convert("RGB")
            
            # Resize if too large (most providers limit to ~20MB total)
            max_size = (2048, 2048)
            if img.size[0] > max_size[0] or img.size[1] > max_size[1]:
                img.thumbnail(max_size, Image.Resampling.LANCZOS)
            
            # Save with optimization
            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=True, quality=85)
            return base64.b64encode(buf.getvalue()).decode()
        except ImportError:
            # Fallback: simple base64 encoding without PIL
            with open(path, "rb") as f:
                return base64.b64encode(f.read()).decode()
        except Exception as exc:
            # Log error but don't crash
            print(f"Warning: Failed to encode image {path}: {exc}")
            return ""

    def _on_delta(self, delta: str) -> None:
        self._stream_text += delta
        self._pending_delta = delta
        self.stream_status.setText("Streaming response…")
        self._hide_status()
        if not self._debounce_timer.isActive():
            self._debounce_timer.start(self._debounce_ms)

    def _on_tool_event(self, phase: str, name: str, args_json: str, result: str) -> None:
        """Handle tool events for visualization."""
        import json
        args = json.loads(args_json) if args_json else {}
        self._tool_events.append({"phase": phase, "name": name, "args": args, "result": result})
        self._render_with_tools()

    def _render_with_tools(self) -> None:
        """Render current state including tool events."""
        target = self._active_conversation_id or self._conversation_id
        conv = self.kit.conversations.load(target) or {"messages": []}
        self._render(conv.get("messages", []), self._stream_text, self._tool_events)

    def _flush_stream(self) -> None:
        self._render_with_tools()

    def _on_busy(self, busy: bool) -> None:
        self._busy = busy
        for (_message_id, action), button in self._message_action_buttons.items():
            if action in ("regenerate-message", "edit-prompt"):
                button.setEnabled(not busy)
        shell = getattr(self, "_composer_shell", None)
        if shell is not None:
            shell.set_busy(busy)
        else:
            button = getattr(self, "_fallback_send_button", None)
            if button is not None:
                button.setText("Stop" if busy else "Send")
        self.new_button.setEnabled(not busy)
        self.conversation_list.setEnabled(not busy)
        self.provider_combo.setEnabled(not busy)
        self.model_combo.setEnabled(not busy)
        self.stream_status.setText(
            "Streaming response…" if busy and self._stream_text
            else "Thinking…" if busy else "")
        self._loader_row.setVisible(busy)
        if busy:
            self.loader.start()
        else:
            self.loader.stop()

    def _conversation_menu(self, pos) -> None:
        """Right-click menu on the conversations list."""
        item = self.conversation_list.itemAt(pos)
        if item is None:
            return
        conv_id = item.data(Qt.ItemDataRole.UserRole)
        enabled = not self._busy
        try:
            from rama_shell_v5.context_panel import Action, ContextPanel
        except Exception:  # noqa: BLE001 — aikit usable without the shell
            ContextPanel = None
        if ContextPanel is not None:
            def _for(fn):
                def _go():
                    if conv_id != self._conversation_id:
                        self._load_conversation(conv_id)
                    fn()
                return _go
            ContextPanel.show_at([
                Action.header(item.text() or "Conversation"),
                Action("New conversation", self.new_conversation, enabled=enabled),
                Action.sep(),
                Action("Rename…", _for(self.rename_conversation), enabled=enabled),
                Action("Delete…", _for(self.delete_conversation),
                       enabled=enabled, danger=True),
                Action.sep(),
                Action("Regenerate last response", _for(self.regenerate),
                       enabled=enabled),
                Action("Edit last message…", _for(self.edit_last_message),
                       enabled=enabled),
                Action.sep(),
                Action("Export as Markdown…", _for(lambda: self.export_conversation("md")),
                       enabled=True),
                Action("Export as JSON…", _for(lambda: self.export_conversation("json")),
                       enabled=True),
            ], self.conversation_list.viewport().mapToGlobal(pos), self.font())
            return
        menu = QMenu(self)
        act_new = menu.addAction("New conversation")
        menu.addSeparator()
        act_rename = menu.addAction("Rename…")
        act_delete = menu.addAction("Delete…")
        menu.addSeparator()
        act_regen = menu.addAction("Regenerate last response")
        act_edit = menu.addAction("Edit last message…")
        menu.addSeparator()
        act_export_md = menu.addAction("Export as Markdown…")
        act_export_json = menu.addAction("Export as JSON…")
        if self._busy:
            for a in (act_new, act_rename, act_delete, act_regen, act_edit):
                a.setEnabled(False)
        act = menu.exec(self.conversation_list.viewport().mapToGlobal(pos))
        if act is None:
            return
        if act is act_new:
            self.new_conversation()
            return
        # Conversation-scoped actions run against the clicked row.
        if conv_id != self._conversation_id:
            self._load_conversation(conv_id)
        if act is act_rename:
            self.rename_conversation()
        elif act is act_delete:
            self.delete_conversation()
        elif act is act_regen:
            self.regenerate()
        elif act is act_edit:
            self.edit_last_message()
        elif act is act_export_md:
            self.export_conversation("md")
        elif act is act_export_json:
            self.export_conversation("json")

    def _on_finished(self, result) -> None:
        target = self._active_conversation_id or self._conversation_id
        if result.text:
            self.kit.conversations.append(
                target, "assistant", result.text,
                provider=self._active_provider_id,
                model=self._active_model,
                prompt_tokens=result.usage.get("prompt_tokens", 0),
                completion_tokens=result.usage.get("completion_tokens", 0)
            )
        self._tool_events = []  # Clear tool events
        conv = self.kit.conversations.load(target) or {"messages": []}
        self._render(conv.get("messages", []))
        self._stream_text = ""
        self._active_conversation_id = ""
        self.stream_status.clear()
        self._current_prompt = ""
        self._failed_request = None
        self._hide_status()

    def _on_failed(self, message: str) -> None:
        target = self._active_conversation_id or self._conversation_id
        self._failed_request = (target, self._current_prompt)
        self._active_conversation_id = ""
        self._stream_text = ""
        self.stream_status.clear()
        conv = self.kit.conversations.load(target) or {"messages": []}
        if target == self._conversation_id:
            self._render(conv.get("messages", []))
        self._show_status(
            message or "The AI request failed.",
            error=True,
            actions=(("Try again", self._try_again_after_failure),),
            timeout_ms=0,
        )

    def _try_again_after_failure(self) -> None:
        if self._busy or not self._failed_request:
            return
        conversation_id, prompt = self._failed_request
        if not prompt:
            return
        if conversation_id != self._conversation_id:
            self._load_conversation(conversation_id)
        self._failed_request = None
        self._start_prompt(prompt, append_user=False)

    def _fallback_send_or_stop(self) -> None:
        if self._busy:
            self.controller.cancel()
        else:
            self.send()

    def eventFilter(self, obj, event) -> bool:
        if obj is self.composer and isinstance(obj, QPlainTextEdit):
            if (event.type() == QEvent.Type.KeyPress
                    and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                    and not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                    and self._enter_sends):
                self.send()
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            if self.composer.hasFocus():
                self.send()
                event.accept()
                return
        super().keyPressEvent(event)
