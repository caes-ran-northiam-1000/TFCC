"""Studio workspace page implementations."""
from ..common import *  # noqa: F403
from ..workers import *  # noqa: F403
from ..widgets import *  # noqa: F403
from PySide6.QtWidgets import QFrame

class _EditorPage(QWidget):
    """The home page: fetch or paste, then clean, cite, save or file away."""

    fetch_requested = Signal(str, str, str)  # source, preset, citation_style
    stop_fetch_requested = Signal()
    open_file_requested = Signal()
    clean_requested = Signal()
    copy_requested = Signal()
    save_requested = Signal()
    add_to_library_requested = Signal()
    diff_requested = Signal()
    quality_requested = Signal()

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        self.setAcceptDrops(True)
        self._doc_language = ""

        # Create scroll area for the entire page
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        # Content widget inside scroll area
        content = QWidget()
        layout = QVBoxLayout(content)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(10))

        # -- Toolbar Container ----------------------------------------------------
        toolbar = QWidget()
        toolbar_layout = QVBoxLayout(toolbar)
        toolbar_layout.setSpacing(shell.ui.s(8))
        toolbar_layout.setContentsMargins(0, 0, 0, 0)

        # -- Input Section (Address bar) -----------------------------------------
        input_frame = QFrame()
        input_frame.setFrameShape(QFrame.Shape.StyledPanel)
        input_frame.setStyleSheet("QFrame { background: rgba(255,255,255,0.3); border-radius: 8px; }")
        input_layout = QHBoxLayout(input_frame)
        input_layout.setContentsMargins(shell.ui.s(10), shell.ui.s(8), shell.ui.s(10), shell.ui.s(8))
        input_layout.setSpacing(shell.ui.s(8))

        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText(
            "YouTube or video URL, web page, file, feed — or paste text below")
        self.source_edit.setStyleSheet(
            "QLineEdit { padding: 6px 10px; border: 1px solid #ccc; border-radius: 6px; }")
        self.source_edit.returnPressed.connect(self._emit_fetch)
        input_layout.addWidget(self.source_edit, 1)

        self.open_btn = QPushButton("📁 Open")
        self.open_btn.setToolTip("Open a local file")
        self.open_btn.setStyleSheet(
            "QPushButton { padding: 6px 12px; background: #f0f0f0; border: 1px solid #ccc; border-radius: 6px; }")
        self.open_btn.clicked.connect(self.open_file_requested)
        input_layout.addWidget(self.open_btn)

        toolbar_layout.addWidget(input_frame)

        # -- Settings Section (Engine + Citation) --------------------------------
        settings_frame = QFrame()
        settings_frame.setFrameShape(QFrame.Shape.StyledPanel)
        settings_frame.setStyleSheet("QFrame { background: rgba(255,255,255,0.3); border-radius: 8px; }")
        settings_layout = QHBoxLayout(settings_frame)
        settings_layout.setContentsMargins(shell.ui.s(10), shell.ui.s(8), shell.ui.s(10), shell.ui.s(8))
        settings_layout.setSpacing(shell.ui.s(12))

        # Engine (Preset)
        settings_layout.addWidget(QLabel("Engine:"))
        self.preset_combo = _SquircleCombo(shell.ui)
        self.preset_combo.addItem("auto", "auto")
        for name in session.preset_names():
            self.preset_combo.addItem(name, name)
        self.preset_combo.setToolTip("Cleaning preset")
        try:
            saved_preset = str(shell.prefs.get("tfcc.home_preset", "youtube-auto") or "youtube-auto")
            idx = self.preset_combo.findData(saved_preset)
            if idx >= 0:
                self.preset_combo.setCurrentIndex(idx)
            else:
                self.preset_combo.setCurrentText("youtube-auto")
        except Exception:
            self.preset_combo.setCurrentText("youtube-auto")
        settings_layout.addWidget(self.preset_combo)
        self.preset_combo.currentIndexChanged.connect(self._apply_preset)

        # Citation Style
        settings_layout.addWidget(QLabel("Citation:"))
        self.style_combo = _SquircleCombo(shell.ui)
        for style in citations.STYLES:
            self.style_combo.addItem(style.upper(), style)
        self.style_combo.setToolTip("Citation style")
        try:
            saved_citation = str(shell.prefs.get("tfcc.home_citation", "apa") or "apa")
            idx = self.style_combo.findData(saved_citation)
            if idx >= 0:
                self.style_combo.setCurrentIndex(idx)
            else:
                self.style_combo.setCurrentText("APA")
        except Exception:
            self.style_combo.setCurrentText("APA")
        settings_layout.addWidget(self.style_combo)
        self.style_combo.currentIndexChanged.connect(self._apply_citation)

        settings_layout.addStretch(1)

        # Fetch button (primary action)
        self.fetch_btn = QPushButton("🌐 Fetch")
        self.fetch_btn.setStyleSheet(
            "QPushButton { padding: 6px 16px; background: #4CAF50; color: white; border: none; border-radius: 6px; font-weight: bold; }")
        self.fetch_btn.clicked.connect(self._emit_fetch)
        settings_layout.addWidget(self.fetch_btn)

        self.fetch_loader = _SvgLoader(
            PROJECT_ROOT / "assets" / "loading.svg",
            size=shell.ui.s(24))
        settings_layout.addWidget(self.fetch_loader)

        self.stop_btn = QPushButton("✕")
        self.stop_btn.setFixedSize(shell.ui.s(24), shell.ui.s(24))
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.setToolTip("Stop the running fetch")
        self.stop_btn.setVisible(False)
        self.stop_btn.clicked.connect(self.stop_fetch_requested.emit)
        settings_layout.addWidget(self.stop_btn)

        toolbar_layout.addWidget(settings_frame)

        # -- Action Buttons Section -----------------------------------------------
        actions_frame = QFrame()
        actions_frame.setFrameShape(QFrame.Shape.StyledPanel)
        actions_frame.setStyleSheet("QFrame { background: rgba(255,255,255,0.3); border-radius: 8px; }")
        actions_layout = QHBoxLayout(actions_frame)
        actions_layout.setContentsMargins(shell.ui.s(10), shell.ui.s(8), shell.ui.s(10), shell.ui.s(8))
        actions_layout.setSpacing(shell.ui.s(8))

        # View mode toggle
        self.markdown_cb = QPushButton("📝 Markdown")
        self.markdown_cb.setObjectName("mdToggle")
        self.markdown_cb.setCheckable(True)
        self.markdown_cb.setChecked(True)
        self.markdown_cb.setToolTip("Show cleaned text as rich markdown")
        self.markdown_cb.setStyleSheet(
            "QPushButton { padding: 6px 12px; background: #e3f2fd; border: 1px solid #2196F3; border-radius: 6px; } "
            "QPushButton:checked { background: #2196F3; color: white; }")
        actions_layout.addWidget(self.markdown_cb)

        # Processing actions
        for text, signal, icon in (
            ("Clean", self.clean_requested, "🧹"),
            ("Copy", self.copy_requested, "📋"),
            ("Add to library", self.add_to_library_requested, "📚"),
            ("Diff", self.diff_requested, "🔍"),
            ("Quality", self.quality_requested, "✨"),
        ):
            btn = QPushButton(f"{icon} {text}")
            btn.setStyleSheet(
                "QPushButton { padding: 6px 12px; background: #f5f5f5; border: 1px solid #ddd; border-radius: 6px; }")
            btn.clicked.connect(lambda _=False, s=signal: s.emit())
            actions_layout.addWidget(btn)

        actions_layout.addStretch(1)

        # Save controls
        self.save_folder_edit = QLineEdit()
        self.save_folder_edit.setPlaceholderText("Save folder…")
        self.save_folder_edit.setClearButtonEnabled(True)
        self.save_folder_edit.setMaximumWidth(shell.ui.s(160))
        self.save_folder_edit.setStyleSheet(
            "QLineEdit { padding: 6px 10px; border: 1px solid #ccc; border-radius: 6px; }")
        self.save_folder_edit.setToolTip(
            "Folder that Save writes to — becomes the default once chosen")
        try:
            self.save_folder_edit.setText(
                str(shell.prefs.get("tfcc.save_folder", "") or ""))
        except Exception:  # noqa: BLE001
            pass
        actions_layout.addWidget(self.save_folder_edit)

        folder_btn = QPushButton("…")
        folder_btn.setFixedWidth(shell.ui.s(32))
        folder_btn.setStyleSheet(
            "QPushButton { padding: 6px; background: #f0f0f0; border: 1px solid #ccc; border-radius: 6px; }")
        folder_btn.setToolTip("Choose save folder")
        folder_btn.clicked.connect(self._choose_save_folder)
        actions_layout.addWidget(folder_btn)

        self.save_btn = QPushButton("💾 Save")
        self.save_btn.setStyleSheet(
            "QPushButton { padding: 6px 12px; background: #2196F3; color: white; border: none; border-radius: 6px; }")
        self.save_btn.clicked.connect(self.save_requested.emit)
        actions_layout.addWidget(self.save_btn)

        self.save_loader = _SvgLoader(
            PROJECT_ROOT / "assets" / "loading.svg",
            size=shell.ui.s(22))
        actions_layout.addWidget(self.save_loader)

        toolbar_layout.addWidget(actions_frame)
        layout.addWidget(toolbar)

        # Move output controls to toolbar
        output_controls = QHBoxLayout()
        output_controls.setSpacing(shell.ui.s(8))
        output_controls.addWidget(QLabel("Output:"))
        self.output_view_btn = _FrameIconButton(
            "eye", self.shell.ui, "Open cleaned output in the Viewer workspace")
        self.output_view_btn.scale = 0.65
        self.output_view_btn.rescale()
        self.output_view_btn.clicked.connect(self._open_output_window)
        output_controls.addWidget(self.output_view_btn)
        self.output_update_btn = QPushButton("🔄 Update")
        self.output_update_btn.setFixedHeight(shell.ui.s(28))
        self.output_update_btn.setStyleSheet(
            "QPushButton { padding: 4px 12px; background: #FF9800; color: white; border: none; border-radius: 6px; }")
        self.output_update_btn.setToolTip(
            "Push edited cleaned text everywhere: library, Viewer, Document")
        self.output_update_btn.clicked.connect(self._request_update)
        output_controls.addWidget(self.output_update_btn)
        output_controls.addStretch(1)
        toolbar_layout.addLayout(output_controls)

        # -- fetch queue: sources waiting for the current fetch to finish --------
        self.out_raw = ""
        self.queue_list = _RoundedList()
        self.queue_list.setMaximumHeight(shell.ui.s(96))
        self.queue_list.setVisible(False)
        self.queue_list.setToolTip("Fetch queue — items run one at a time")
        layout.addWidget(self.queue_list)


        # -- split raw and cleaned transcript panes -------------------------------
        mid = QHBoxLayout()
        mid.setSpacing(shell.ui.s(8))
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(shell.ui.s(8))
        splitter.setStyleSheet("QSplitter::handle { background: #ddd; }")

        # Left pane - Raw text
        left = QFrame()
        left.setFrameShape(QFrame.Shape.StyledPanel)
        left.setStyleSheet("QFrame { background: #fafafa; border-radius: 8px; }")
        left.setMinimumHeight(shell.ui.s(500))
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(shell.ui.s(8), shell.ui.s(8), shell.ui.s(8), shell.ui.s(8))
        left_layout.setSpacing(shell.ui.s(6))

        self.raw_label = QLabel("📄 Raw text")
        self.raw_label.setStyleSheet("QLabel { font-weight: bold; color: #666; }")
        self.raw_label.setAlignment(Qt.AlignmentFlag.AlignLeft)
        left_layout.addWidget(self.raw_label)

        self.raw_edit = QPlainTextEdit()
        self.raw_edit.setStyleSheet(
            "QPlainTextEdit { background: white; border: 1px solid #ddd; border-radius: 6px; padding: 8px; }")
        self.raw_edit.setPlaceholderText(
            "Paste a transcript here, or fetch one above…")
        self.raw_edit.textChanged.connect(self._update_counts)
        _auto_scrollbars(self.raw_edit)
        _install_edge_jump(self.raw_edit)
        left_layout.addWidget(self.raw_edit, 1)
        splitter.addWidget(left)

        # Right pane - Cleaned text
        right = QFrame()
        right.setFrameShape(QFrame.Shape.StyledPanel)
        right.setStyleSheet("QFrame { background: #fafafa; border-radius: 8px; }")
        right.setMinimumHeight(shell.ui.s(500))
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(shell.ui.s(8), shell.ui.s(8), shell.ui.s(8), shell.ui.s(8))
        right_layout.setSpacing(shell.ui.s(6))

        # Stats row at the top
        stats_row = QWidget()
        stats_row.setFixedHeight(shell.ui.s(32))
        srl = QHBoxLayout(stats_row)
        srl.setContentsMargins(0, 0, 0, 0)
        srl.setSpacing(self.shell.ui.s(8))
        self.out_label = QLabel("✨ Cleaned text")
        self.out_label.setStyleSheet("QLabel { font-weight: bold; color: #666; }")
        self.out_label.setAlignment(Qt.AlignmentFlag.AlignLeft)
        srl.addWidget(self.out_label, 1)
        self.output_view_btn = _FrameIconButton(
            "eye", self.shell.ui, "Open cleaned output in the Viewer workspace")
        self.output_view_btn.scale = 0.65
        self.output_view_btn.rescale()
        self.output_view_btn.clicked.connect(self._open_output_window)
        srl.addWidget(self.output_view_btn)
        self.output_update_btn = QPushButton("🔄 Update")
        self.output_update_btn.setFixedHeight(self.shell.ui.s(28))
        self.output_update_btn.setStyleSheet(
            "QPushButton { padding: 4px 12px; background: #FF9800; color: white; border: none; border-radius: 6px; }")
        self.output_update_btn.setToolTip(
            "Push edited cleaned text everywhere: library, Viewer, Document")
        self.output_update_btn.clicked.connect(self._request_update)
        srl.addWidget(self.output_update_btn)
        right_layout.addWidget(stats_row)

        self.output = QPlainTextEdit()
        self.output.setStyleSheet(
            "QPlainTextEdit { background: white; border: 1px solid #ddd; border-radius: 6px; padding: 8px; }")
        _auto_scrollbars(self.output)
        _install_edge_jump(self.output)
        self.output.setPlaceholderText("Cleaned text appears here — editable")
        self.output.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.output_rich = QTextBrowser()
        self.output_rich.setStyleSheet(
            "QTextBrowser { background: white; border: 1px solid #ddd; border-radius: 6px; padding: 8px; }")
        _auto_scrollbars(self.output_rich)
        _install_edge_jump(self.output_rich)
        self.output_rich.setOpenExternalLinks(True)
        self.output_stack = QStackedWidget()
        self.output_stack.addWidget(self.output)
        self.output_stack.addWidget(self.output_rich)
        right_layout.addWidget(self.output_stack, 1)

        self.markdown_cb.toggled.connect(self._sync_output_view)
        self._out_block = False
        self.output.textChanged.connect(self._on_output_edited)
        self.out_raw = ""
        splitter.addWidget(right)
        splitter.setSizes([480, 480])
        mid.addWidget(splitter, 1)
        layout.addLayout(mid, 1)

        # -- status line ----------------------------------------------------------
        status_frame = QFrame()
        status_frame.setFrameShape(QFrame.Shape.StyledPanel)
        status_frame.setStyleSheet("QFrame { background: rgba(33, 150, 243, 0.1); border-radius: 6px; }")
        status_layout = QHBoxLayout(status_frame)
        status_layout.setContentsMargins(shell.ui.s(10), shell.ui.s(6), shell.ui.s(10), shell.ui.s(6))
        self.status_label = QLabel("")
        self.status_label.setObjectName("fieldHint")
        self.status_label.setStyleSheet("QLabel { color: #1976D2; }")
        status_layout.addWidget(self.status_label)
        status_layout.addStretch(1)
        layout.addWidget(status_frame)
        self._update_counts()

        # Set up scroll area
        scroll.setWidget(content)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(scroll)

    def _open_output_window(self, rich: bool = True) -> None:
        """Switch to the Viewer workspace tab — rich artifacts by default."""
        viewer = getattr(self.shell, "output_viewer", None)
        if viewer is None:
            self.shell._v4_page("viewer")
            viewer = getattr(self.shell, "output_viewer", None)
        if viewer is None:
            return
        viewer.set_markdown(self.out_raw)
        self.shell.show_page("viewer")

    def _apply_preset(self) -> None:
        preset = self.preset_combo.currentData()
        # Save as preference
        self.shell.prefs.set("tfcc.home_preset", preset)
        self.shell.set_status(f"Preset saved: {preset}", 2000)

    def _apply_citation(self) -> None:
        style = self.style_combo.currentData()
        # Save as preference
        self.shell.prefs.set("tfcc.home_citation", style)
        self.shell.set_status(f"Citation style saved: {style}", 2000)

    def _emit_fetch(self) -> None:
        src = self.source_edit.text().strip()
        if src:
            # Use saved preferences (set by Apply buttons) or current dropdown values
            preset = str(self.shell.prefs.get("tfcc.home_preset", self.preset_combo.currentData()) or self.preset_combo.currentData() or "youtube-auto")
            citation_style = str(self.shell.prefs.get("tfcc.home_citation", self.style_combo.currentData()) or self.style_combo.currentData() or "apa")
            self.fetch_requested.emit(src, preset, citation_style)
        else:
            self.clean_requested.emit()

    def _update_counts(self) -> None:
        raw_words = len(self.raw_edit.toPlainText().split())
        out_words = len(self.out_raw.split())
        minutes = max(1, -(-out_words // 230))
        lang = f" · {self._doc_language}" if self._doc_language else ""
        self.raw_label.setText(f"Raw text — {raw_words:,} words")
        self.out_label.setText(f"Cleaned text — {out_words:,} words · ~{minutes} min{lang}")

    def set_language(self, language: str) -> None:
        self._doc_language = language or ""
        self._update_counts()

    def set_fetching(self, on: bool) -> None:
        if on:
            self.fetch_loader.start()
        else:
            self.fetch_loader.stop()
        self.fetch_btn.setText("Fetching…" if on else "Fetch")
        self.stop_btn.setVisible(on)

    def set_saving(self, on: bool) -> None:
        if on:
            self.save_loader.start()
        else:
            self.save_loader.stop()
        self.save_btn.setEnabled(not on)

    def save_folder(self) -> str:
        return self.save_folder_edit.text().strip()

    def _choose_save_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Save documents to folder",
            self.save_folder_edit.text() or str(Path.home()))
        if path:
            self.save_folder_edit.setText(path)
            try:
                self.shell.prefs.set("tfcc.save_folder", path)
            except Exception:  # noqa: BLE001
                pass

    def set_queue(self, sources: list[str]) -> None:
        """Show the pending fetch queue (empty hides the list)."""
        self.queue_list.clear()
        for src in sources:
            self.queue_list.addItem(f"Queued: {src}")
        self.queue_list.setVisible(bool(sources))

    # -- drag and drop ------------------------------------------------------------
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        for url in event.mimeData().urls():
            local = url.toLocalFile()
            src = local or url.toString()
            if src:
                self.fetch_requested.emit(src)

    # -- used by the window ----------------------------------------------------
    def preset(self) -> str:
        return str(self.preset_combo.currentData() or "auto")

    def style(self) -> str:
        return str(self.style_combo.currentData() or "apa")

    def markdown(self) -> bool:
        return self.markdown_cb.isChecked()

    def _render_rich(self) -> None:
        """Render the current markdown source to HTML for the preview pane."""
        doc = QTextDocument()
        doc.setMarkdown(self.out_raw)
        self.output_rich.setHtml(doc.toHtml())

    def _sync_output_view(self, on: bool | None = None) -> None:
        show_rich = self.markdown_cb.isChecked() if on is None else on
        self.output_stack.setCurrentWidget(
            self.output_rich if show_rich else self.output)
        if show_rich:
            self._render_rich()

    def _on_output_edited(self) -> None:
        """Keep out_raw in sync with manual edits so markdown preview,
        Viewer and Save all see the updated text."""
        if self._out_block:
            return
        self.out_raw = self.output.toPlainText()
        if self.markdown_cb.isChecked():
            self._render_rich()

    def _request_update(self) -> None:
        self.shell._propagate_cleaned_edits(self)

    def output_text(self) -> str:
        return self.output.toPlainText()

    def _sync_output_window(self) -> None:
        win = getattr(self.shell, "output_viewer", None)
        if win is not None:
            win.set_markdown(self.out_raw)

    def set_output(self, text: str, markdown: bool | None = None) -> None:
        # Markdown checked → rich preview; unchecked → editable markdown source.
        self.out_raw = text
        self._out_block = True
        try:
            self.output.setPlainText(text)
        finally:
            self._out_block = False
        if self.markdown_cb.isChecked():
            self._render_rich()
        self._update_counts()
        self._sync_output_window()

class _AssistantPage(QWidget):
    """Research assistant: RichWorkspace chat over the TFCC library.

    The responder searches the SQLite library and streams matching document
    excerpts back as markdown. /commands and code blocks come free from
    RichWorkspace.
    """

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        try:
            from RamaVRIECanvas import RichWorkspace
            self.ws = RichWorkspace(self, responder=self._respond)
        except Exception as exc:  # noqa: BLE001
            lay.addWidget(QLabel(
                f"RichWorkspace unavailable: {exc}\n"
                "Install PySide6-WebEngine to enable the assistant."))
            lay.addStretch(1)
            self.ws = None
            return
        self._wire_commands()
        lay.addWidget(self.ws, 1)

    # -- responder: keyword-search the library, stream excerpts ------------
    def _respond(self, page, text: str, atts):
        lib = self.shell.library()
        query = (text or "").strip()
        if not query:
            yield "Ask about your library — e.g. a topic, title, or author."
            return
        try:
            hits = lib.search(query, limit=5)
        except Exception:  # noqa: BLE001
            hits = []
        if not hits:
            yield (f"No library documents matched **{query}**.\n\n"
                   "Try the Library tab to add documents first.")
            return
        yield f"Found {len(hits)} document(s) for **{query}**:\n"
        for h in hits:
            title = getattr(h, "title", None) or str(h)
            snippet = ""
            try:
                doc = lib.get(h.id) if hasattr(lib, "get") else None
                if doc is not None:
                    snippet = (doc.text or "")[:400].replace("\n", " ")
            except Exception:  # noqa: BLE001
                pass
            yield (f"\n### {title}\n\n{snippet}…\n\n"
                   f"*Open it from the Library or Document tab.*\n")

    def _wire_commands(self):
        ws = self.ws

        @ws.command("library", "list library documents")
        def _lib(ws_, page, args):
            lib = self.shell.library()
            try:
                docs = lib.list_documents(limit=20)
            except Exception:  # noqa: BLE001
                docs = []
            page.add_message("\n".join(
                f"- **{getattr(d, 'title', d)}**" for d in docs) or "Library is empty.")

        @ws.command("current", "show the document open in the editor")
        def _cur(ws_, page, args):
            doc = getattr(self.shell, "_current_doc", None)
            if doc is None:
                page.add_message("No document is open.")
            else:
                page.add_message(
                    f"**{doc.title}** — {doc.word_count:,} words, "
                    f"{len(doc.blocks)} blocks.\n\n"
                    f"Source: {doc.source_url or doc.source_name or 'pasted'}")

__all__ = ['_EditorPage', '_AssistantPage']
