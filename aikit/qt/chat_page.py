"""Independent conversational workspace for AIKit."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QMenu, QPlainTextEdit, QPushButton, QSplitter, QTextBrowser,
    QVBoxLayout, QWidget,
)

from ..core.doc_tools import DocumentTools
from ..core.markdown_renderer import MarkdownRenderer
from ..core.prompts import CHAT_SUFFIX, build_note_system, build_style
from ..core.tools import CompositeToolSet
from .loader import SvgLoader
from .runtime import AgentController


class _SquircleCombo(QWidget):
    """QComboBox-compatible API over squircle_select.SquircleSelect — the
    same squircle dropdowns used across Studio, with a painted popup."""

    currentIndexChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        import squircle_select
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
        self._current_prompt = ""
        self._active_conversation_id = ""
        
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
            QTextBrowser { border: 0; background: palette(base); padding: 12px; }
            QPlainTextEdit { border: 1px solid palette(mid); border-radius: 8px; padding: 8px; }
            QPushButton { padding: 6px 12px; }
            QSplitter#aiSplit::handle { background: transparent; }
            QSplitter#aiSplit::handle:hover { background: transparent; }
        """)
        root = QHBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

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
        self.conversation_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.conversation_list.customContextMenuRequested.connect(self._conversation_menu)
        side.addWidget(self.conversation_list, 1)
        self._side_extras = [self.side_title, self.new_button,
                             self.conversation_list]
        self._sidebar = sidebar

        main = QWidget()
        main_layout = QVBoxLayout(main)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(8)
        controls = QHBoxLayout()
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
            from squircle_options import SquircleOptionsButton, SquircleOptionsMenu
            self._opt_values: dict = {}
            def _build_opts():
                m = SquircleOptionsMenu(self._opt_values, self)
                m.add_segmented("theme", ["Dark", "Light"],
                                label="Appearance")
                m.add_separator()
                m.add_header("Composer")
                m.add_toggle("enter_sends", "Enter sends",
                             "Enter submits · Shift+Enter newline",
                             default=True)
                m.add_toggle("wrap", "Transcript wrap",
                             "Soft-wrap long lines in the viewer",
                             default=True)
                m.add_slider("text_size", "Text size", 10, 22, default=13,
                             suffix=" pt")
                m.add_separator()
                m.add_header("Session")
                m.add_button("AI provider settings…",
                             self.kit.settings_dialog and
                             (lambda: self.kit.settings_dialog(self).exec()))
                m.changed.connect(self._on_option_changed)
                return m
            self.options_button = SquircleOptionsButton(_build_opts)
            controls.addWidget(self.options_button)
        except Exception:  # noqa: BLE001
            self.options_button = None
        main_layout.addLayout(controls)

        try:
            from rama_shell_v5.vrie import VRIEViewer
            self.transcript = VRIEViewer()
        except Exception:
            self.transcript = QTextBrowser()
            self.transcript.setOpenExternalLinks(True)
        if isinstance(self.transcript, QTextBrowser):
            self.transcript.setPlaceholderText("Start a conversation with your AI assistant.")
        main_layout.addWidget(self.transcript, 1)
        loader_row = QWidget()
        loader_row.setFixedHeight(26)
        lr = QHBoxLayout(loader_row)
        lr.setContentsMargins(4, 0, 4, 0)
        lr.setSpacing(0)
        self.loader = SvgLoader(size=22)
        lr.addWidget(self.loader)
        lr.addStretch(1)
        main_layout.addWidget(loader_row)
        try:
            from rama_shell_v5._composer import Composer
            self._composer_shell = Composer(
                placeholder="Message AI…  (Enter to send)",
                tips=["Type / for commands", "Enter sends · Shift+Enter newline"])
            self._composer_shell.submitted.connect(lambda text, _att: self._composer_submit(text))
            self._composer_shell.stopRequested.connect(self.controller.cancel)
            self.composer = self._composer_shell.prompt
            self.chat_title = QLabel("")
            self.chat_title.setStyleSheet(
                "font-weight: 600; padding: 10px 6px 10px 11px; font-size: 11px;")
            self.chat_title.setMinimumHeight(34)
            self._composer_shell.add_header_widget(self.chat_title)
            main_layout.addWidget(self._composer_shell)
        except Exception:
            self.composer = QPlainTextEdit()
            self.composer.setPlaceholderText("Message AI…  (Enter to send, Shift+Enter for a new line)")
            self.composer.setFixedHeight(92)
            main_layout.addWidget(self.composer)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("aiSplit")
        self.splitter.setHandleWidth(10)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.addWidget(sidebar)
        self.splitter.addWidget(main)
        self.splitter.setSizes([self._sidebar_width, 900])
        root.addWidget(self.splitter, 1)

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

    def bind_editor(self, adapter) -> None:
        """Attach the currently open document so the chat can operate on it via tools."""
        self.editor_adapter = adapter

    def unbind_editor(self) -> None:
        self.editor_adapter = None

    _SIDEBAR_COLLAPSED_W = 44

    def _toggle_sidebar(self) -> None:
        collapsed = self._side_toggle.text() == "❮"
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
            self._sidebar_width = self._sidebar.width()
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

    def _on_engine_changed(self, provider_id: str, model: str) -> None:
        index = self.provider_combo.findData(provider_id)
        if index >= 0:
            self.provider_combo.setCurrentIndex(index)
            self._populate_models(model)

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
        title_lbl = getattr(self, "chat_title", None)
        if title_lbl is not None:
            title_lbl.setText("New chat")
        self._load_conversation(conv["id"])
        self.refresh_conversations()

    def _load_conversation(self, conv_id: str) -> None:
        conv = self.kit.conversations.load(conv_id)
        if not conv:
            return
        self._conversation_id = conv_id
        self._stream_text = ""
        title_lbl = getattr(self, "chat_title", None)
        if title_lbl is not None:
            title_lbl.setText(conv.get("title") or "New chat")
        self._render(conv.get("messages", []))
        for row in range(self.conversation_list.count()):
            item = self.conversation_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == conv_id:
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

    def _markdown(self, messages, pending: str = "", tool_events: list = None) -> str:
        """Render messages to HTML with enhanced markdown support."""
        parts = []
        total_tokens = 0
        context_limit = int(self.kit.config.get("generation.context_limit", 128000))
        warning_threshold = int(context_limit * 0.8)
        
        for message in messages:
            role = "You" if message.get("role") == "user" else "AI"
            content = message.get("text", "")
            
            # Render images if present
            images = message.get("images", [])
            if images:
                img_html = "\n\n".join(
                    f'<img src="data:image/png;base64,{img}" '
                    f'style="max-width:100%;max-height:600px;border-radius:8px;margin:8px 0;display:block;">'
                    for img in images
                )
                content = img_html + "\n\n" + content
            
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
            
            # Add token usage if available
            metadata = ""
            if message.get("total_tokens"):
                total_tokens += message["total_tokens"]
                pt = message.get("prompt_tokens", 0)
                ct = message.get("completion_tokens", 0)
                tt = message["total_tokens"]
                metadata = f'<div class="message-metadata">{tt} tokens ({pt} + {ct})</div>'
            
            parts.append(f'<div class="message-block"><h3 class="message-role">{role}</h3>{reasoning_html}{rendered_content}{metadata}</div>')
        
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
            parts.append(f'<div class="message-block"><h3 class="message-role">AI</h3>{rendered_pending}</div>')
        
        separator = '<hr class="message-separator">'
        html = separator.join(parts)
        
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
        html = self._markdown(messages, pending, tool_events or [])
        
        # Add CSS for enhanced rendering
        css = self._markdown_renderer.get_css()
        full_html = f"""
        <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; line-height: 1.6; }}
        {css}
        .message-block {{ margin: 16px 0; padding: 16px; border-radius: 8px; background: rgba(127, 127, 127, 0.05); }}
        .message-role {{ font-size: 14px; font-weight: 600; margin: 0 0 12px 0; color: #888; text-transform: uppercase; letter-spacing: 0.5px; }}
        .message-separator {{ border: none; height: 1px; background: rgba(127, 127, 127, 0.2); margin: 24px 0; }}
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
        
        if hasattr(self.transcript, "setHtml"):
            self.transcript.setHtml(full_html)
        elif hasattr(self.transcript, "set_markdown"):
            # Fallback for VRIEViewer
            self.transcript.set_markdown(html)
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
            self.send()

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
        if self._busy or not self._conversation_id:
            return
        conv = self.kit.conversations.load(self._conversation_id) or {"messages": []}
        messages = conv.get("messages", [])
        
        # Find the last user message
        last_user_idx = -1
        for i in range(len(messages) - 1, -1, -1):
            if messages[i].get("role") == "user":
                last_user_idx = i
                break
        
        if last_user_idx < 0:
            QMessageBox.information(self, "Edit message",
                                    "There is no user message to edit.")
            return
        
        original_text = messages[last_user_idx].get("text", "")
        new_text, ok = QInputDialog.getMultiLineText(
            self, "Edit message", "Edit your message:", original_text
        )
        
        if ok and new_text.strip() and new_text != original_text:
            # Remove all messages after the edited one
            self.kit.conversations.pop_last(self._conversation_id, "assistant")
            # Pop assistant messages until we reach the user message
            while True:
                conv = self.kit.conversations.load(self._conversation_id) or {"messages": []}
                current_messages = conv.get("messages", [])
                if not current_messages or current_messages[-1].get("role") == "user":
                    break
                self.kit.conversations.pop_last(self._conversation_id, "assistant")
            
            # Remove the original user message
            self.kit.conversations.pop_last(self._conversation_id, "user")
            
            # Start with the edited message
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
        self.new_button.setEnabled(not busy)
        self.conversation_list.setEnabled(not busy)
        self.provider_combo.setEnabled(not busy)
        self.model_combo.setEnabled(not busy)
        if busy:
            self.loader.start()
        else:
            self.loader.stop()

    def _on_option_changed(self, key: str, val) -> None:
        if key == "enter_sends":
            shell = getattr(self, "_composer_shell", None)
            if shell is not None:
                shell.set_enter_sends(bool(val))
        elif key == "wrap":
            tb = getattr(self.transcript, "browser", self.transcript)
            try:
                tb.setLineWrapMode(
                    QTextBrowser.LineWrapMode.WidgetWidth if val
                    else QTextBrowser.LineWrapMode.NoWrap)
            except Exception:  # noqa: BLE001
                pass
        elif key == "text_size":
            f = self.font()
            f.setPointSizeF(float(val))
            self.setFont(f)
        elif key == "theme":
            try:
                from squircle_ui import theme as _sq_theme
                _sq_theme.set_theme("light" if val == 1 else "dark")
            except Exception:  # noqa: BLE001
                pass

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

    def _on_failed(self, message: str) -> None:
        self._active_conversation_id = ""
        self._stream_text = ""
        QMessageBox.warning(self, "AI request failed", message)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            if self.composer.hasFocus():
                self.send()
                event.accept()
                return
        super().keyPressEvent(event)
