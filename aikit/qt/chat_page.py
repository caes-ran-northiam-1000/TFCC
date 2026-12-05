"""Independent conversational workspace for AIKit."""
from __future__ import annotations

from datetime import datetime
from html import escape
import time
from urllib.parse import quote

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTimer, Signal, QUrl
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QFontMetrics, QPainter, QPainterPath,
    QPalette,
)
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QGridLayout, QMessageBox, QMenu, QPlainTextEdit, QPushButton, QSplitter, QStyledItemDelegate,
    QSizePolicy, QStyle, QStyleOptionViewItem, QTextBrowser, QVBoxLayout, QWidget,
    QStackedWidget,
)

from ..core.doc_tools import DocumentTools
from ..core.markdown_renderer import MarkdownRenderer
from ..core.prompts import CHAT_SUFFIX, build_note_system, build_style
from ..core.tools import CompositeToolSet
from components.rama_ta_translucent_sbar import (
    install_translucent_scrollbars_in_tree,
)
from .loader import SvgLoader
from .runtime import AgentController


_PREVIEW_ROLE = Qt.ItemDataRole.UserRole + 1
_UPDATED_ROLE = Qt.ItemDataRole.UserRole + 2
_UNREAD_ROLE = Qt.ItemDataRole.UserRole + 3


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
            painter.setBrush(QColor("#4f8cff"))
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
        self._active_conversation_id = ""
        self._unread_conversations: set[str] = set()
        self._known_assistant_ids: dict[str, str] = {}
        self._sidebar_collapsed = False
        
        # Enhanced markdown renderer
        self._markdown_renderer = MarkdownRenderer(theme="dark")
        
        # Debounced streaming
        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.timeout.connect(self._flush_stream)
        self._pending_delta = ""
        self._debounce_ms = int(self.kit.config.get("generation.stream_debounce_ms", 50))

        self.setObjectName("AIKitChatPage")
        self.setStyleSheet("""
            QWidget#AIKitChatPage { background: palette(window); }
            QListWidget { border: 0; background: palette(base); padding: 4px; }
            QTextBrowser { border: 0; background: transparent; padding: 0; }
            QPlainTextEdit { border: 1px solid palette(mid); border-radius: 8px; padding: 8px; }
            QPushButton { padding: 6px 12px; }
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
        self._side_toggle = QPushButton("❮")
        self._side_toggle.setToolTip("Collapse conversations")
        self._side_toggle.setFixedWidth(32)
        self._side_toggle.clicked.connect(self._toggle_sidebar)
        side_head.addWidget(self._side_toggle)
        self.side_title = QLabel("Conversations")
        side_head.addWidget(self.side_title, 1)
        self.new_button = QPushButton("+")
        self.new_button.setToolTip("New conversation")
        self.new_button.setFixedWidth(32)
        side_head.addWidget(self.new_button)
        side.addLayout(side_head)
        
        # Search box
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search conversations…")
        self.search_box.textChanged.connect(self._on_search_changed)
        side.addWidget(self.search_box)
        
        # Filter dropdown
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
                             self.conversation_list]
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
            "QFrame#AIChatTopOverlay { background: rgba(110,110,110,0.24); "
            "border: 1px solid rgba(150,150,150,0.35); border-radius: 14px; }")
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

        try:
            from rama_shell_v5.vrie import VRIEViewer
            self.transcript = VRIEViewer()
        except Exception:
            self.transcript = QTextBrowser()
            self.transcript.setOpenExternalLinks(True)
        if isinstance(self.transcript, QTextBrowser):
            self.transcript.setPlaceholderText("Start a conversation with your AI assistant.")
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
            "QFrame#AIChatCanvasFrame { background: transparent; border: 0; border-radius: 0; }")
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
            self._fallback_send_button = QPushButton("Send")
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
        self.conversation_list.currentItemChanged.connect(self._on_conversation_selected)
        self.provider_combo.currentIndexChanged.connect(self._provider_changed)
        self.model_combo.currentIndexChanged.connect(self._model_changed)
        self.controller.text_delta.connect(self._on_delta)
        self.controller.tool_event.connect(self._on_tool_event)
        self.controller.run_finished.connect(self._on_finished)
        self.controller.run_failed.connect(self._on_failed)
        self.controller.busy_changed.connect(self._on_busy)
        self._tool_events = []  # Store tool events for display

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
        install_translucent_scrollbars_in_tree(self)

    def bind_editor(self, adapter) -> None:
        """Attach the currently open document so the chat can operate on it via tools."""
        self.editor_adapter = adapter

    def unbind_editor(self) -> None:
        self.editor_adapter = None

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
            button = QPushButton(prompt)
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

    def _message_actions_markdown(self, message: dict) -> str:
        message_id = str(message.get("id", ""))
        if not message_id:
            return ""
        if message.get("role") == "user":
            actions = (("Copy prompt", "copy-prompt"), ("Edit prompt", "edit-prompt"))
        elif message.get("role") == "assistant":
            actions = (("Copy response", "copy-response"), ("Retry", "retry"))
        else:
            return ""
        links = " · ".join(
            f"[{label}]({self._message_action_uri(action, message_id)})"
            for label, action in actions)
        return f"\n\n*{links}*"

    def _message_actions_html(self, message: dict) -> str:
        message_id = str(message.get("id", ""))
        if not message_id:
            return ""
        if message.get("role") == "user":
            actions = (("Copy prompt", "copy-prompt"), ("Edit prompt", "edit-prompt"))
        elif message.get("role") == "assistant":
            actions = (("Copy response", "copy-response"), ("Retry", "retry"))
        else:
            return ""
        links = " <span>·</span> ".join(
            f'<a href="{escape(self._message_action_uri(action, message_id), quote=True)}">'
            f'{escape(label)}</a>'
            for label, action in actions)
        return f'<div class="message-actions">{links}</div>'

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
            "copy-response": ("assistant", self._copy_message),
        }
        if action in actions:
            expected_role, callback = actions[action]
            callback(message_id, expected_role)
        elif action == "edit-prompt" and not self._busy:
            self._edit_message(message_id)
        elif action == "retry" and not self._busy:
            self._retry_message(message_id)

    def _copy_message(self, message_id: str, role: str) -> None:
        conv = self.kit.conversations.load(self._conversation_id) or {"messages": []}
        message = next((item for item in conv["messages"]
                        if str(item.get("id", "")) == message_id
                        and item.get("role") == role), None)
        if message:
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(str(message.get("text", "")))

    def _retry_message(self, assistant_id: str) -> None:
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

    def _on_splitter_moved(self, position: int, _index: int) -> None:
        if not self._sidebar_collapsed and position >= 180:
            self._sidebar_width = min(position, 420)

    def _toggle_sidebar(self) -> None:
        collapsed = not self._sidebar_collapsed
        self._sidebar_collapsed = collapsed
        self._side_toggle.setText("❯" if collapsed else "❮")
        self._side_toggle.setToolTip(
            "Expand conversations" if collapsed else "Collapse conversations")
        for w in self._side_extras:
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
            w = self._SIDEBAR_COLLAPSED_W
            self._sidebar.setMinimumWidth(w)
            self._sidebar.setMaximumWidth(w)
        else:
            self._sidebar.setMinimumWidth(180)
            self._sidebar.setMaximumWidth(420)
            w = min(max(self._sidebar_width, 180), 420)
            total = self.splitter.width() - self.splitter.handleWidth()
            if total > w:
                self.splitter.setSizes([w, total - w])
            else:
                self._sidebar.resize(w, self._sidebar.height())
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
        title, ok = QInputDialog.getText(self, "Rename conversation", "Title:", text=conv.get("title", ""))
        if ok and title.strip():
            self.kit.conversations.rename(self._conversation_id, title)

    def delete_conversation(self) -> None:
        if not self._conversation_id:
            return
        answer = QMessageBox.question(self, "Delete conversation?", "This conversation will be deleted.",
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        if answer == QMessageBox.StandardButton.Yes:
            self.kit.conversations.delete(self._conversation_id)
            self._conversation_id = ""
            remaining = self.kit.conversations.list()
            if remaining:
                self._load_conversation(remaining[0]["id"])
            else:
                self.new_conversation()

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
            role = "You" if message.get("role") == "user" else "AI"
            timestamp = self._message_time(message)
            suffix = f" · {timestamp}" if timestamp else ""
            content = str(message.get("text", "")).strip()
            if message.get("images"):
                content = f"*{len(message['images'])} image attachment(s)*\n\n{content}".strip()
            if not content:
                content = "*(empty message)*"
            if message.get("role") == "user":
                content = "\n".join(f"> {line}" if line else ">" for line in content.splitlines())
            entry = f"#### {role}{suffix}\n\n{content}"
            if message.get("reasoning"):
                entry += f"\n\n**Reasoning**\n\n{message['reasoning']}"
            if message.get("total_tokens"):
                entry += f"\n\n*{message['total_tokens']} tokens*"
            entry += self._message_actions_markdown(message)
            parts.append(entry)
        if tool_events:
            parts.extend(
                f"> Tool **{event.get('name', 'unknown')}** · "
                f"{'running' if event.get('phase') == 'start' else 'complete'}"
                for event in tool_events)
        if pending or self._busy:
            status = "Streaming" if pending else "Thinking"
            content = pending.strip() or "Waiting for the first response token…"
            parts.append(f"#### AI · {status}\n\n{content}")
        return "\n\n".join(parts)

    def _markdown(self, messages, pending: str = "", tool_events: list = None) -> str:
        """Render messages to HTML with enhanced markdown support."""
        parts = []
        total_tokens = 0
        context_limit = int(self.kit.config.get("generation.context_limit", 128000))
        warning_threshold = int(context_limit * 0.8)
        
        for message in messages:
            user_message = message.get("role") == "user"
            role = "You" if user_message else "AI"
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
                reasoning = message["reasoning"]
                rendered_reasoning = self._markdown_renderer.render(reasoning, include_images=False)
                reasoning_html = f'''
                <details class="reasoning-details">
                    <summary class="reasoning-summary">🧠 Reasoning Chain</summary>
                    <div class="reasoning-content">{rendered_reasoning}</div>
                </details>
                '''
            
            # Render markdown to HTML
            rendered_content = self._markdown_renderer.render(content, include_images=False)
            message_actions = self._message_actions_html(message)
            
            # Add token usage if available
            metadata = ""
            if message.get("total_tokens"):
                total_tokens += message["total_tokens"]
                pt = message.get("prompt_tokens", 0)
                ct = message.get("completion_tokens", 0)
                tt = message["total_tokens"]
                metadata = f'<div class="message-metadata">{tt} tokens ({pt} + {ct})</div>'
            
            role_class = "user-message" if user_message else "assistant-message"
            parts.append(
                f'<div class="message-block {role_class}">'
                f'<h3 class="message-role">{role}{timestamp_html}</h3>'
                f'{reasoning_html}{rendered_content}{metadata}{message_actions}</div>')
        
        # Render active tool events
        if tool_events:
            for event in tool_events:
                name = event.get("name", "unknown")
                args = event.get("args", {})
                phase = event.get("phase", "start")
                status = "🔄" if phase == "start" else "✅"
                args_str = str(args)[:100] if args else ""
                parts.append(f'<div class="tool-event"><span class="tool-name">{status} {name}</span><div class="tool-args">{args_str}</div></div>')
        
        if pending:
            rendered_pending = self._markdown_renderer.render(pending, include_images=False)
            parts.append(
                '<div class="message-block assistant-message streaming-message">'
                '<h3 class="message-role">AI <span class="streaming-label">Streaming</span></h3>'
                f'{rendered_pending}</div>')
        elif self._busy:
            parts.append(
                '<div class="message-block assistant-message streaming-message">'
                '<h3 class="message-role">AI <span class="streaming-label">Thinking</span></h3>'
                '<p>Waiting for the first response token…</p></div>')
        
        html = "\n".join(parts)
        
        # Add conversation total at the top with warning if near limit
        if total_tokens > 0:
            warning = ""
            if total_tokens >= warning_threshold:
                percentage = int((total_tokens / context_limit) * 100)
                warning = f' <span class="warning">⚠️ {percentage}% of context limit</span>'
            total_html = f'<div class="conversation-tokens">Total: {total_tokens} tokens{warning}</div>'
            html = total_html + html
        
        return html

    def _render(self, messages, pending: str = "", tool_events: list = None) -> None:
        self._connect_transcript_actions()
        self._update_empty_state(messages)
        html = self._markdown(messages, pending, tool_events or [])
        
        # Add CSS for enhanced rendering
        css = self._markdown_renderer.get_css()
        full_html = f"""
        <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; line-height: 1.6; }}
        {css}
        .message-block {{ margin: 16px 0; padding: 16px; border-radius: 8px; background: rgba(127, 127, 127, 0.05); }}
        .user-message {{ background: rgba(92, 130, 230, 0.10); border-left: 3px solid #5c82e6; }}
        .assistant-message {{ background: rgba(127, 127, 127, 0.05); border-left: 3px solid rgba(127, 127, 127, 0.3); }}
        .message-role {{ font-size: 14px; font-weight: 600; margin: 0 0 12px 0; color: #888; text-transform: uppercase; letter-spacing: 0.5px; }}
        .message-time {{ float: right; font-size: 11px; font-weight: 400; color: #777; letter-spacing: 0; }}
        .message-actions {{ margin-top: 12px; font-size: 11px; color: #888; }}
        .message-actions a {{ color: #888; text-decoration: none; padding: 3px 6px; }}
        .message-actions a:hover {{ color: #5c82e6; text-decoration: underline; }}
        .streaming-label {{ color: #5c82e6; font-size: 11px; font-weight: 500; }}
        .message-metadata {{ font-size: 11px; color: #666; margin-top: 8px; }}
        .conversation-tokens {{ font-size: 12px; color: #888; padding: 8px 12px; background: rgba(127, 127, 127, 0.1); border-radius: 4px; margin-bottom: 16px; }}
        .warning {{ color: #ff6b6b; font-weight: 600; }}
        .reasoning-details {{ margin: 12px 0; }}
        .reasoning-summary {{ cursor: pointer; color: #888; font-size: 12px; font-weight: 600; user-select: none; }}
        .reasoning-summary:hover {{ color: #aaa; }}
        .reasoning-content {{ margin-top: 8px; padding: 12px; background: rgba(127, 127, 127, 0.1); border-radius: 6px; font-size: 13px; }}
        .tool-event {{ margin: 8px 0; padding: 8px 12px; background: rgba(100, 200, 100, 0.1); border-left: 3px solid #5cb85c; border-radius: 4px; }}
        .tool-name {{ font-weight: 600; color: #5cb85c; font-size: 12px; }}
        .tool-args {{ font-size: 11px; color: #666; margin-top: 4px; }}
        </style>
        {html}
        """
        
        # Smart auto-scroll: detect if user was near bottom before render
        if hasattr(self.transcript, "browser"):
            bar = self.transcript.browser.verticalScrollBar()
        else:
            bar = self.transcript.verticalScrollBar()
        
        was_at_bottom = bar.value() >= bar.maximum() - 100
        current_value = bar.value()
        
        if hasattr(self.transcript, "set_markdown"):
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
            QMessageBox.information(self, "Regenerate",
                                    "There is no previous user message to regenerate.")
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
            QMessageBox.information(self, "Edit message",
                                    "There is no user message to edit.")
            return
        original_text = str(messages[user_index].get("text", ""))
        new_text, ok = QInputDialog.getMultiLineText(
            self, "Edit message", "Edit your message:", original_text
        )
        if ok and new_text.strip() and new_text != original_text:
            while len(messages) > user_index + 1:
                self.kit.conversations.pop_last(self._conversation_id)
                messages.pop()
            self.kit.conversations.pop_last(self._conversation_id, "user")
            self._start_prompt(new_text, append_user=True)

    def export_conversation(self, format: str = "md") -> None:
        """Export the current conversation to a file."""
        if not self._conversation_id:
            QMessageBox.information(self, "Export", "No conversation selected.")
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
                QMessageBox.information(self, "Export", f"Conversation exported to {path}")
            except Exception as exc:
                QMessageBox.warning(self, "Export failed", str(exc))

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
            QMessageBox.information(self, "AI assistant",
                                    "Add a provider in Settings before sending a message.")
            return
        if not model:
            QMessageBox.information(self, "AI assistant",
                                    "Choose a model for the active provider.")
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

    def _on_failed(self, message: str) -> None:
        self._active_conversation_id = ""
        self._stream_text = ""
        self.stream_status.clear()
        conv = self.kit.conversations.load(self._conversation_id) or {"messages": []}
        self._render(conv.get("messages", []))
        QMessageBox.warning(self, "AI request failed", message)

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
