"""TFCC Studio window, navigation, and cross-workspace orchestration."""
from . import common as _common
from .common import *  # noqa: F403
from .workers import *  # noqa: F403
from .widgets import *  # noqa: F403
from .pages import *  # noqa: F403

class StudioWindow(_Shell):
    """TFCC Studio on the rama_shell_v5 original frame: top railing tabs,
    retractable left drawer (folders/recents), centre page stack, right panel."""

    TABS = ["Home", "Library", "Viewer", "AI", "AI Settings", "All Channels",
            "Transcript Studio", "Citation Manager", "Corpus Lab",
            "Automation", "Fonts", "Settings"]
    _TAB_KEYS = {
        "Home": "editor", "Library": "library",
        "Viewer": "viewer", "AI": "ai", "AI Settings": "ai_settings",
        "All Channels": "channel",
        "Transcript Studio": "transcript", "Citation Manager": "citations",
        "Corpus Lab": "corpus", "Automation": "automation", "Fonts": "fonts",
        "Assistant": "assistant",
        "Settings": "settings",
    }
    _KEY_TABS = {v: k for k, v in _TAB_KEYS.items()}

    def __init__(self, memory: bool = False):
        self._memory = memory
        self._page_widgets: dict[str, QWidget] = {}
        self._pages: dict[str, tuple[QWidget, str]] = {}
        self.current_page = "main"
        super().__init__()
        # The frame Shell has no on_ready hook (that was AppShell); run ours now.
        self.on_ready()

    # -- frame hooks ---------------------------------------------------------
    def _setup_v4(self) -> None:
        """Frame hook: prefs/UI, TFCC services, drawer nav, page stack, settings."""
        try:
            self.v4_prefs = _FramePrefs("TFCC", "TFCC Studio", memory=self._memory)
        except TypeError:
            self.v4_prefs = _FramePrefs("TFCC", "TFCC Studio")
        self.v4_ui = _FrameUIStyle(self.v4_prefs)
        _frame_runtime.set_current(prefs=self.v4_prefs, ui=self.v4_ui)
        self.v4_ui.set_scope(None)
        self.v4_ui.apply()
        try:
            _frame_runtime.bind_window(self, prefs=self.v4_prefs, ui=self.v4_ui, primary=True)
        except Exception:  # noqa: BLE001
            pass
        self.prefs, self.ui = self.v4_prefs, self.v4_ui
        self.setup()

        # Settings page registers every tfcc.* pref (with bounds) up front,
        # so library_path() etc. resolve correctly during drawer build.
        try:
            self.settings_page = _FrameSettingsPage(self.v4_prefs, self.v4_ui)
            self.build_settings_sections(self.settings_page)
        except Exception:  # noqa: BLE001
            self.settings_page = None
        self._settings_win = None

        # left drawer: single tree monolist + status line
        body = self.build_drawer_body()
        self._status_label = QLabel("")
        self._status_label.setObjectName("fieldHint")
        self._status_label.setWordWrap(True)
        lay = QVBoxLayout(self.drawer.pane)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)
        lay.addWidget(body, 1)
        lay.addWidget(self._status_label)

        # centre stack: one TFCC page per railing tab
        self.v4_stack = QStackedWidget()
        self.v4_stack.setStyleSheet("background: transparent;")
        for tab in self.TABS:
            page = self._v4_page(tab)
            page.setStyleSheet("background: transparent;")
            self.v4_stack.addWidget(page)
        lay = QVBoxLayout(self.main)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.addWidget(self.v4_stack)
        self.main.setLayout(lay)

        # -- macOS-style shortcuts: StandardKey maps to Cmd on macOS,
        #    Ctrl elsewhere; text-edit keys (undo/cut/paste/select-all)
        #    are already native to QPlainTextEdit -------------------------
        std_shortcuts = (
            (QKeySequence.StandardKey.New, self._new_document),
            (QKeySequence.StandardKey.Open, self._on_open_file),
            (QKeySequence.StandardKey.Save, self._on_save),
            (QKeySequence.StandardKey.SaveAs, self._on_save),
            (QKeySequence.StandardKey.Print, self._on_print),
            (QKeySequence.StandardKey.Close, self.close),
            (QKeySequence.StandardKey.Quit, QApplication.instance().quit),
            (QKeySequence.StandardKey.Preferences, self._open_settings),
            (QKeySequence.StandardKey.FullScreen, self._toggle_fullscreen),
            (QKeySequence.StandardKey.FindNext, lambda: self._find_step(1)),
            (QKeySequence.StandardKey.FindPrevious, lambda: self._find_step(-1)),
        )
        for sk, fn in std_shortcuts:
            try:
                sc = QShortcut(QKeySequence(sk), self)
                sc.setContext(Qt.ShortcutContext.WindowShortcut)
                sc.activated.connect(fn)
            except Exception:  # noqa: BLE001
                pass
        # non-standard keys need explicit sequences (Ctrl + Meta=Cmd on mac)
        for key, fn in (
            ("Ctrl+F", self._find_prompt), ("Meta+F", self._find_prompt),
            ("Ctrl+G", lambda: self._find_step(1)),
            ("Meta+G", lambda: self._find_step(1)),
            ("Ctrl+Shift+G", lambda: self._find_step(-1)),
            ("Meta+Shift+G", lambda: self._find_step(-1)),
            ("Ctrl+M", self.showMinimized), ("Meta+M", self.showMinimized),
            ("Ctrl+H", self.hide), ("Meta+H", self.hide),
            ("Ctrl+W", self.close), ("Meta+W", self.close),
            ("Ctrl+Q", QApplication.instance().quit),
            ("Meta+Q", QApplication.instance().quit),
            ("Ctrl+,", self._open_settings), ("Meta+,", self._open_settings),
            ("Alt+Shift+Meta+V", self._paste_match_style),
        ):
            try:
                sc = QShortcut(QKeySequence(key), self)
                sc.setContext(Qt.ShortcutContext.WindowShortcut)
                sc.activated.connect(fn)
            except Exception:  # noqa: BLE001
                pass

    _TIP_DESC = {
        QPushButton: "Click to run this action.",
        QToolButton: "Click to run this action.",
        QCheckBox: "Toggle this option.",
        QComboBox: "Choose an option from the list.",
        QLineEdit: "Type or paste text here.",
        QPlainTextEdit: "Edit the text here.",
        QTextEdit: "Edit the text here.",
    }

    def _install_text_menus(self, root: QWidget) -> None:
        """Universal widget pass: context_panel menus on text edits and a
        structured hover tip (title + description + shortcut) on every
        interactive component that lacks one."""
        try:
            from components.shared.context_panel import install_text_context
        except Exception:  # noqa: BLE001
            install_text_context = None
        try:
            from components.shared.hover_tips import tip as _tip
        except Exception:  # noqa: BLE001
            _tip = None
        for cls in (QPlainTextEdit, QLineEdit, QTextEdit):
            for w in root.findChildren(cls):
                # Viewers (QTextBrowser is a QTextEdit subclass) keep the
                # native OS context menu — Copy/Select All/etc.
                if isinstance(w, QTextBrowser):
                    continue
                if install_text_context is not None:
                    try:
                        install_text_context(w)
                    except Exception:  # noqa: BLE001
                        pass
                if _tip is not None and not w.toolTip():
                    ph = w.placeholderText() if hasattr(w, "placeholderText") else ""
                    label = ph or w.objectName() or cls.__name__
                    try:
                        _tip(w, label, "Edit text here.")
                    except Exception:  # noqa: BLE001
                        pass
        if _tip is not None:
            for w in root.findChildren(QWidget):
                if w.toolTip():
                    continue
                for cls, desc in self._TIP_DESC.items():
                    if isinstance(w, cls):
                        label = (w.text() if hasattr(w, "text") else "")                             or w.objectName() or cls.__name__
                        try:
                            _tip(w, label.strip() or cls.__name__, desc)
                        except Exception:  # noqa: BLE001
                            pass
                        break

    def _v4_page(self, tab: str) -> QWidget:
        key = self._TAB_KEYS.get(tab, tab.lower())
        if key in self._page_widgets:
            return self._page_widgets[key]
        widget = self._make_page(key)
        self._install_text_menus(widget)
        self._page_widgets[key] = widget
        self._pages[key] = (widget, tab)
        if key == "editor":
            self._pages["main"] = (widget, "Home")
        return widget

    def _make_page(self, key: str) -> QWidget:
        if key == "editor":
            return self.build_main_page()
        if key == "library":
            return _LibraryPage(self)
        if key == "ai":
            wrap = QWidget()
            lay = QVBoxLayout(wrap)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(0)
            try:
                chat = self._aikit().chat_page(wrap)
                self._ai_chat_page = chat
                lay.addWidget(chat, 1)
                if not getattr(chat.transcript, "_native_action_footers", False):
                    # Preserve the rich canvas for older transcript implementations.
                    canvas = RamaVRIECanvas(wrap)
                    old = getattr(chat, "transcript", None)
                    if old is not None:
                        host = old.parentWidget()
                        host_lay = host.layout() if host is not None else None
                        idx = host_lay.indexOf(old) if host_lay is not None else -1
                        if idx >= 0:
                            host_lay.takeAt(idx)
                            old.setParent(None)
                            old.deleteLater()
                            host_lay.insertWidget(idx, canvas)
                        else:
                            chat.layout().addWidget(canvas, 1)
                        chat.transcript = canvas
                        chat._load_conversation(chat._conversation_id)
            except Exception as exc:  # noqa: BLE001
                lay.addWidget(QLabel(f"Assistant unavailable: {exc}"))
            return wrap
        if key == "ai_settings":
            from PySide6.QtWidgets import QScrollArea
            wrap = QWidget()
            lay = QVBoxLayout(wrap)
            lay.setContentsMargins(0, 0, 0, 0)
            try:
                inner = self._aikit().settings_widget(wrap)
                scroll = QScrollArea()
                scroll.setWidgetResizable(True)
                scroll.setWidget(inner)
                scroll.setFrameShape(QFrame.Shape.NoFrame)
                lay.addWidget(scroll, 1)
            except Exception as exc:  # noqa: BLE001
                lay.addWidget(QLabel(f"Assistant settings unavailable: {exc}"))
            return wrap
        if key == "viewer":
            wrap = QWidget()
            vlay = QVBoxLayout(wrap)
            vlay.setContentsMargins(0, 0, 0, 0)
            vlay.setSpacing(0)
            # recents bar: jump between recently opened documents/transcripts
            bar = QWidget()
            bl = QHBoxLayout(bar)
            bl.setContentsMargins(10, 6, 10, 6)
            bl.setSpacing(8)
            bl.addWidget(QLabel("Recent:"))
            self.viewer_doc_combo = QComboBox()
            self.viewer_doc_combo.setMinimumWidth(self.ui.s(280))
            self.viewer_doc_combo.activated.connect(self._viewer_pick_doc)
            bl.addWidget(self.viewer_doc_combo, 1)
            vlay.addWidget(bar)
            editor_page = self._page_widgets.get("editor")
            self.output_viewer = _OutputViewer(editor_page, windowed=False)
            vlay.addWidget(self.output_viewer, 1)
            self._build_vrie_recents_panel()
            self._refresh_viewer_recents()
            return wrap
        if key == "channel":
            return _ChannelPage(self)
        if key == "transcript":
            return _TranscriptPage(self)
        if key == "citations":
            return _CitationPage(self)
        if key == "corpus":
            return _CorpusPage(self)
        if key == "fonts":
            return _FontsPage(self)
        if key == "assistant":
            return _AssistantPage(self)
        if key == "automation":
            return _AutomationPage(self)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel(f"{key} — settings open in their own window (Settings tab)."))
        lay.addStretch(1)
        return w

    def _aikit(self):
        """Lazy AIKit instance — shared engine for chat and settings."""
        kit = getattr(self, "_ai_kit", None)
        if kit is None:
            from aikit import AIKit
            kit = AIKit(app_name="TFCC", portable=True)
            self._ai_kit = kit
        return kit

    def _build_vrie_recents_panel(self) -> None:
        """Right side-panel body for VRIE: 'Recents' label + note cards."""
        panel = QWidget()
        panel.setStyleSheet("background: transparent;")
        panel.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)
        title = QLabel("Recents")
        title.setObjectName("fieldHint")
        lay.addWidget(title)
        self.vrie_search = QLineEdit()
        self.vrie_search.setPlaceholderText("Search recents…")
        self.vrie_search.textChanged.connect(self._populate_vrie_cards)
        lay.addWidget(self.vrie_search)
        # same rounded select/hover rows as the left drawer
        self.vrie_recents_list = _RoundedList()
        self.vrie_recents_list.setStyleSheet(
            "QListWidget { background: transparent; outline: 0; }")
        self.vrie_recents_list.setSpacing(self.ui.s(6))
        if RoundedItemDelegate is not None:
            self.vrie_recents_list.setItemDelegate(
                _VrieCardDelegate(self.vrie_recents_list))
        self._bind_list_font(self.vrie_recents_list)
        self.vrie_recents_list.itemClicked.connect(self._on_vrie_recent)
        self.vrie_recents_list.itemActivated.connect(self._on_vrie_recent)
        lay.addWidget(self.vrie_recents_list, 1)
        self.vrie_recents_panel = panel

    def _on_vrie_recent(self, item: QListWidgetItem) -> None:
        doc_id = item.data(Qt.ItemDataRole.UserRole)
        if doc_id:
            self._open_doc_in_viewer(str(doc_id))

    def _refresh_viewer_recents(self) -> None:
        """Populate the VRIE 'Recent' picker and side-panel cards (14 days)."""
        combo = getattr(self, "viewer_doc_combo", None)
        viewer = getattr(self, "output_viewer", None)
        if combo is None or viewer is None:
            return
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("Current cleaned output", None)
        try:
            docs = self.library().recently_read(200)
        except Exception:  # noqa: BLE001
            docs = []
        for d in docs:
            combo.addItem(
                f"{d.get('title') or '(untitled)'}  ·  {(d.get('last_read') or '')[:10]}",
                d["id"])
        self._vrie_docs = docs
        self._populate_vrie_cards(self.vrie_search.text())
        combo.blockSignals(False)

    def _populate_vrie_cards(self, query: str = "") -> None:
        """Rebuild the Recents side-panel rows (14-day window, searchable)."""
        lst = getattr(self, "vrie_recents_list", None)
        if lst is None:
            return
        lst.clear()
        q = (query or "").strip().lower()
        cutoff = datetime.now().astimezone() - timedelta(days=14)
        shown = 0
        for d in getattr(self, "_vrie_docs", []):
            when = (d.get("last_read") or "")[:10]
            title = d.get("title") or "(untitled)"
            if q and q not in title.lower():
                continue
            try:
                ts = datetime.fromisoformat(d.get("last_read") or "")
                if ts < cutoff:
                    continue
            except Exception:  # noqa: BLE001
                pass
            if shown >= 30:
                break
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, str(d["id"]))
            if SUBTITLE_ROLE is not None:
                item.setData(SUBTITLE_ROLE, f"Opened {when}")
            else:
                item.setToolTip(f"Opened {when}")
            lst.addItem(item)
            shown += 1
        if shown == 0:
            empty = QListWidgetItem(
                "No matches" if q else "Nothing opened in the last 14 days")
            empty.setFlags(empty.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            lst.addItem(empty)

    def _swap_vrie_panel(self, show: bool) -> None:
        """Put the Recents panel into the shell's right pane (or restore it)."""
        self._swap_side_panel(
            getattr(self, "vrie_recents_panel", None) if show else None)

    def _swap_side_panel(self, want) -> None:
        """Swap the right pane content: VRIE Recents or restore."""
        pane = getattr(self, "panel", None)
        pane = getattr(pane, "pane", pane)
        if pane is None:
            return
        lay = pane.layout()
        if lay is None:
            lay = QVBoxLayout(pane)
            lay.setContentsMargins(8, 8, 8, 8)
            lay.setSpacing(0)
        current = lay.itemAt(0).widget() if lay.count() else None
        if want is None and getattr(self, "_vrie_side_active", False):
            want = getattr(self, "_panel_stash", None)
        if getattr(self, "_vrie_side_active", False) and current is want:
            return
        if want is not None and current is not None and current is not want:
            self._panel_stash = current
        while lay.count():
            it = lay.takeAt(0)
            if it.widget() is not None:
                it.widget().setParent(None)
        if want is not None:
            lay.addWidget(want)
        self._vrie_side_active = want is not None
        try:
            if want is not None and hasattr(self, "_toggle_panel"):
                self._toggle_panel(True)
        except Exception:  # noqa: BLE001
            pass

    def _open_doc_in_viewer(self, doc_id: str) -> None:
        """Render a library document into the VRIE Viewer workspace."""
        try:
            doc = self.library().get(str(doc_id))
            self.library().record_read(str(doc_id))
        except Exception:  # noqa: BLE001
            return
        editor = self._page_widgets.get("editor")
        style = editor.style() if editor is not None and hasattr(editor, "style") else "default"
        markdown = bool(getattr(editor, "markdown", lambda: True)())
        try:
            md = session.render(doc, style=style, markdown=markdown)
        except Exception:  # noqa: BLE001
            md = getattr(doc, "text", "") or ""
        viewer = getattr(self, "output_viewer", None)
        if viewer is None:
            self._v4_page("viewer")
            viewer = getattr(self, "output_viewer", None)
        if viewer is not None:
            viewer.set_markdown(md)
        self._refresh_viewer_recents()
        self.show_page("viewer")

    def _viewer_pick_doc(self, index: int) -> None:
        """Load a recently viewed document's cleaned text into VRIE."""
        combo = self.viewer_doc_combo
        doc_id = combo.itemData(index)
        if not doc_id:
            viewer = getattr(self, "output_viewer", None)
            editor = self._page_widgets.get("editor")
            if viewer is not None:
                viewer.set_markdown(getattr(editor, "out_raw", "") or "")
            return
        self._open_doc_in_viewer(str(doc_id))

    def _doc_eye_widget(self, doc_id: str, row_text: str = "") -> QWidget:
        """Row overlay: title label (click-through) + trailing eye button."""
        box = QWidget()
        box.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        box.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(box)
        lay.setContentsMargins(10, 0, 4, 0)
        lay.setSpacing(6)
        if row_text:
            lbl = QLabel(row_text)
            lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            lbl.setStyleSheet("background: transparent;")
            lay.addWidget(lbl, 1)
        else:
            lay.addStretch(1)
        eye = _FrameIconButton("eye", self.ui, "Open in Viewer")
        eye.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        eye.scale = 0.55
        eye.rescale()
        eye.clicked.connect(lambda *_: self._open_doc_in_viewer(str(doc_id)))
        lay.addWidget(eye)
        return box

    def _v4_nav(self, key: str) -> None:
        if key == "settings":
            self._open_settings()
            return
        label = key if key in self.TABS else self._KEY_TABS.get(key, key)
        try:
            self.top.rail.setCurrent(self.TABS.index(label))
        except ValueError:
            pass

    def _open_settings(self) -> None:
        if getattr(self, "settings_page", None) is None:
            return
        if self._settings_win is None:
            self._settings_win = _FrameSettingsWin(self, self.settings_page)
            try:
                _frame_runtime.bind_window(
                    self._settings_win, prefs=self.v4_prefs, ui=self.v4_ui)
            except Exception:  # noqa: BLE001
                pass
        self._settings_win.show()
        self._settings_win.raise_()
        self._settings_win.activateWindow()

    def _tab_changed(self, i: int) -> None:
        super()._tab_changed(i)
        if 0 <= i < len(self.TABS):
            key = self._TAB_KEYS[self.TABS[i]]
            self._current_tab_key = key
            self.current_page = "main" if key == "editor" else key
            self._refresh_drawer()
            # VRIE owns the right side panel while it's the active workspace
            if key == "viewer":
                self._swap_vrie_panel(True)
            else:
                self._swap_vrie_panel(False)

    def show_page(self, key: str, *, _record: bool = True) -> None:
        label = self._KEY_TABS.get(key, key)
        try:
            self.top.rail.setCurrent(self.TABS.index(label))
        except ValueError:
            pass
        key = self._TAB_KEYS.get(label, label)
        self.current_page = "main" if key == "editor" else key

    app_name = "TFCC Studio"
    org = "TFCC"

    def setup(self) -> None:
        self._cfg = session.settings()
        self.prefs.register("tfcc.onboarded", False)
        for _k, _d in (
            ("tfcc.save_folder", ""), ("tfcc.library_path", self._cfg["library_path"]),
            ("tfcc.default_preset", self._cfg["default_preset"]),
            ("tfcc.citation_style", self._cfg["citation_style"]),
            ("tfcc.output_format", "md"), ("tfcc.workers", 4),
            ("tfcc.interval", 1.0), ("tfcc.retries", 3),
            ("tfcc.ollama_url", ""), ("tfcc.ollama_model", ""),
            ("tfcc.allow_remote_models", False), ("tfcc.polish_threshold", 0.0),
            ("tfcc.channel_out", ""), ("tfcc.channel_preset", ""),
            ("tfcc.channel_style", ""), ("tfcc.channel_collection", ""),
            ("tfcc.channel_fmt", "md"), ("tfcc.channel_schedule_enabled", False),
            ("tfcc.channel_schedule_hours", 24), ("tfcc.font_family", ""),
            ("tfcc.home_preset", "youtube-auto"), ("tfcc.home_citation", "apa"),
            ("tfcc.transcript_preset", "youtube-auto"), ("tfcc.transcript_citation", "apa"),
        ):
            try:
                self.prefs.register(_k, _d)
            except Exception:  # noqa: BLE001
                pass
        # Services the v4 shell created for us; v5 leaves wiring to the app.
        self.actions = ActionRegistry(self)
        self.notifications = NotificationCenter(self)
        try:
            self.notifications.enabled = bool(self.prefs["toasts_enabled"])
        except Exception:  # noqa: BLE001
            pass
        self._library: object | None = None
        self._current_doc: Document | None = None
        self._workers: list[QThread] = []
        self._fetch_orphans: list[QThread] = []
        self._channel_workers: list[_ChannelWorker] = []
        self._fetch_pending: list[str] = []
        # Squircle dropdowns use squircle_select's Theme — bridge it to UIStyle
        def _sq_theme():
            c = self.ui.colors
            def col(key, fallback):
                v = c.get(key, fallback) if hasattr(c, "get") else c[key]
                return QColor(v) if isinstance(v, str) else v
            return squircle_select.Theme(
                "app",
                window=col("window", "#1e1e22"),
                surface=col("card", "#26262c"),
                field=col("input", col("card", "#26262c")),
                border=col("border", "#3a3a44"),
                text=col("text", "#ececf2"),
                muted=col("muted", "#9a9aa7"),
                accent=col("accent", "#8097ff"),
                hover=col("hover", "#33333d"),
                shadow=30,
            )
        squircle_select.theme = _sq_theme
        try:
            self.ui.changed.connect(
                lambda *_a: squircle_select.ThemeManager.instance().changed.emit())
        except Exception:  # noqa: BLE001
            pass

        # Squircle dropdowns + menus (shared by every _SquircleCombo/_SquircleMenu)
        self.ui.add_qss("""
            QComboBox#squircleCombo QAbstractItemView {
                background: $card; color: $text;
                border: 2px solid $input; border-radius: 18px;
                padding: 8px; outline: none;
                selection-background-color: $accent; selection-color: $accent_text;
            }
            QComboBox#squircleCombo QAbstractItemView::item {
                padding: 7px 14px; border-radius: $radius;
            }
            QMenu#squircleMenu {
                background: $card; color: $text;
                border: 2px solid $border; border-radius: $radius_l;
                padding: 6px;
            }
            QMenu#squircleMenu::item {
                padding: 7px 24px 7px 14px; border-radius: $radius;
            }
            QMenu#squircleMenu::item:selected {
                background: $accent; color: $accent_text;
            }
            QMenu#squircleMenu::separator {
                height: 1px; background: $border; margin: 4px 10px;
            }
            QPushButton#mdToggle:checked {
                background: $accent; color: $accent_text;
                border-color: $accent;
            }
            QToolButton#edgeJumpFab {
                border-radius: 13px; background: $card; color: $muted;
                border: 1px solid $border; font-size: 13px;
            }
            QToolButton#edgeJumpFab:hover {
                background: $hover; color: $text;
            }
            QPushButton#mdToggle:checked:hover {
                background: $accent; color: $accent_text;
            }
        """)

        # Always-visible pill scrollbars, themed to the active palette
        _c = self.ui.colors
        def _hex(key, fallback):
            v = _c.get(key, fallback) if hasattr(_c, "get") else _c[key]
            return v.name() if hasattr(v, "name") else str(v)
        self.ui.add_qss(pill_scrollbar_qss(
            handle=_hex("muted", "#8a8a96"),
            hover=_hex("text", "#a9a9b6"),
            pressed=_hex("accent", "#c4c4d0"),
        ))

    # -- library ---------------------------------------------------------------
    def library_path(self) -> str:
        return str(self.prefs.get("tfcc.library_path", self._cfg["library_path"]))

    def library(self):
        path = self.library_path()
        if self._library is None or getattr(self._library, "path", None) != Path(path):
            if self._library is not None:
                try:
                    self._library.close()
                except Exception:  # noqa: BLE001
                    pass
            self._library = session.open_library(path)
        return self._library

    def _preset(self, doc: Document | None = None) -> str:
        choice = self.editor.preset() if hasattr(self, "editor") else "auto"
        if choice != "auto":
            return choice
        default = str(self.prefs.get("tfcc.default_preset", self._cfg["default_preset"]))
        if doc is not None and doc.source_type == "youtube":
            return "youtube-auto"
        return default

    def _style(self) -> str:
        if hasattr(self, "editor"):
            return self.editor.style()
        return str(self.prefs.get("tfcc.citation_style", self._cfg["citation_style"]))

    # -- shell pages -------------------------------------------------------------
    def build_main_page(self) -> QWidget:
        self.editor = _EditorPage(self)
        self.editor.fetch_requested.connect(self._on_fetch)
        self.editor.stop_fetch_requested.connect(self._on_stop_fetch)
        self.editor.open_file_requested.connect(self._on_open_file)
        self.editor.clean_requested.connect(self._on_clean_editor)
        self.editor.copy_requested.connect(self._on_copy)
        self.editor.save_requested.connect(self._on_save)
        self.editor.add_to_library_requested.connect(self._on_add_to_library)
        self.editor.diff_requested.connect(self._on_diff)
        self.editor.quality_requested.connect(self._on_quality)
        return self.editor

    def build_drawer_body(self) -> QWidget:
        body = QWidget()
        layout = QVBoxLayout(body)
        m = self.ui.s(10)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(self.ui.s(4))

        self.ui.add_qss("""
            QListWidget#drawerList { background: transparent; border: none;
                outline: none; }
            QListWidget#drawerList::item { padding: 5px 10px; }
            QListWidget#drawerList::item:selected {
                background: $hover; color: $text;
            }
            QListWidget#drawerList::item:disabled {
                color: $muted; font-weight: 600;
                background: transparent;
            }
        """)

        self.drawer_list = _RoundedList()
        self.drawer_list.setObjectName("drawerList")
        self.drawer_list.setSpacing(self.ui.s(4))
        if RoundedItemDelegate is not None:
            self.drawer_list.setItemDelegate(
                _VrieCardDelegate(self.drawer_list))
        self._bind_list_font(self.drawer_list)
        self.drawer_list.currentItemChanged.connect(self._on_drawer_row)
        layout.addWidget(self.drawer_list, 1)

        self._active_collection = ""
        self._refresh_drawer()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        scroll.setWidget(body)
        return scroll

    def _bind_list_font(self, lst: QWidget) -> None:
        """Make a list follow the shell UI font (Settings → interface font)."""
        try:
            from rama_shell_v5.core.fonts import make_font
            from rama_shell_v5.core.constants import BASE_POINT_SIZE
            def _apply(*_a):
                lst.setFont(make_font(self.ui.font_choice,
                                      BASE_POINT_SIZE * self.ui.zoom))
            _apply()
            self.ui.changed.connect(_apply)
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _drawer_row(text: str, role, tip: str = "",
                   subtitle: str = "") -> QListWidgetItem:
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, role)
        if subtitle:
            item.setData(SUBTITLE_ROLE, subtitle)
        if tip:
            item.setToolTip(tip)
        return item

    @staticmethod
    def _drawer_header(text: str) -> QListWidgetItem:
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, ("h",))
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled
                      & ~Qt.ItemFlag.ItemIsSelectable)
        return item

    _WORKSPACE_SUBTITLES = {
        "editor": "Fetch, clean & cite",
        "library": "Search & browse",
        "viewer": "Rich reading & editing",
        "ai": "AI conversations",
        "ai_settings": "AI providers & models",
        "channel": "Channel transcripts",
        "transcript": "Speakers & chapters",
        "citations": "Bibliography & styles",
        "corpus": "Themes & gaps",
        "automation": "Watchers & hooks",
        "settings": "Preferences",
    }

    def _refresh_drawer(self) -> None:
        if not hasattr(self, "drawer_list"):
            return
        lib = self.library()
        self.drawer_list.blockSignals(True)
        self.drawer_list.clear()

        self.drawer_list.addItem(self._drawer_header("Workspaces"))
        for tab in self.TABS:
            key = self._TAB_KEYS[tab]
            self.drawer_list.addItem(self._drawer_row(
                tab, ("ws", key),
                subtitle=self._WORKSPACE_SUBTITLES.get(key, "")))

        self.drawer_list.addItem(self._drawer_header("Folders"))
        docs = lib.list()
        self.drawer_list.addItem(self._drawer_row(
            "All documents", ("c", ""),
            subtitle=f"{len(docs)} document{'s' if len(docs) != 1 else ''}"))
        for name in lib.collections():
            self.drawer_list.addItem(
                self._drawer_row(f"\u25c8 {name}", ("c", name),
                                 subtitle="collection"))
        self.drawer_list.addItem(
            self._drawer_row("+ New folder", ("new",),
                             subtitle="create a folder"))

        self.drawer_list.addItem(self._drawer_header("Recent"))
        for row in docs[:12]:
            meta = " \u00b7 ".join(x for x in (
                row.get("source_type", ""),
                (row.get("published") or row.get("retrieved") or "")[:10]) if x)
            it = self._drawer_row(
                row.get("title") or "(untitled)", ("doc", row["id"]),
                subtitle=meta)
            self.drawer_list.addItem(self._drawer_row(
                row.get("title") or "(untitled)", ("doc", row["id"]),
                subtitle=meta))

        self.drawer_list.addItem(self._drawer_header("Actions"))
        self.drawer_list.addItem(self._drawer_row(
            "Import legacy history.json\u2026", ("imp",),
            subtitle="one-time migration"))

        current = self._active_collection
        for i in range(self.drawer_list.count()):
            it = self.drawer_list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == ("c", current):
                self.drawer_list.setCurrentItem(it)
                break
        self.drawer_list.blockSignals(False)

    def _on_drawer_row(self, current: QListWidgetItem | None, _previous=None) -> None:
        if current is None:
            return
        role = current.data(Qt.ItemDataRole.UserRole)
        if not isinstance(role, tuple):
            return
        kind = role[0]
        if kind == "ws":
            self.show_page(str(role[1]))

        elif kind == "new":
            self._new_folder()
        elif kind == "imp":
            self._import_legacy()
        elif kind == "doc":
            self._load_note(str(role[1]))
        elif kind == "c":
            self._active_collection = str(role[1] or "")
            lib_page = self.findChild(_LibraryPage)
            if lib_page is not None:
                idx = lib_page.collection_combo.findData(self._active_collection)
                if idx >= 0:
                    lib_page.collection_combo.blockSignals(True)
                    lib_page.collection_combo.setCurrentIndex(idx)
                    lib_page.collection_combo.blockSignals(False)
                    lib_page.refresh()

    def _new_folder(self) -> None:
        name, ok = QInputDialog.getText(self, "New folder", "Folder name:", text="")
        name = (name or "").strip()
        if not ok or not name:
            return
        self.library().create_collection(name)
        self._active_collection = name
        self._refresh_drawer()
        for i in range(self.drawer_list.count()):
            it = self.drawer_list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == ("c", name):
                self.drawer_list.setCurrentItem(it)
                break

    def _open_recent(self, item: QListWidgetItem) -> None:
        doc_id = item.data(Qt.ItemDataRole.UserRole)
        if doc_id:
            self._load_note(str(doc_id))

    def _load_note(self, doc_id: str) -> None:
        """Load a library document into the editor panes — stays on the home page."""
        try:
            doc = self.library().get(doc_id)
            self.library().record_read(doc_id)
        except KeyError:
            self.set_status(f"No document with id {doc_id}", 5000)
            return
        self._current_doc = doc
        editor = getattr(self, "editor", None)
        if editor is not None:
            editor.set_language(getattr(doc, "language", ""))
            editor.raw_edit.setPlainText(doc.extra.get("raw_text") or doc.text)
            editor.set_output(session.render(doc, style=editor.style(),
                                             markdown=editor.markdown()))
            editor.source_edit.clear()
        self.set_status(f"Loaded {doc.title or doc_id} — edit and re-clean", 5000)

    def _propagate_cleaned_edits(self, editor) -> None:
        """Push hand-edited cleaned text everywhere: library doc, Viewer,
        Document page. Button shows a loading animation."""
        btn = getattr(editor, "output_update_btn", None)
        text = editor.output_text()
        if btn is not None:
            btn.setEnabled(False)
            btn.setText("Updating…")
        # brief loading beat so the animation is perceptible
        QTimer.singleShot(400, lambda: self._apply_cleaned_edits(editor, text, btn))

    def _apply_cleaned_edits(self, editor, text: str, btn) -> None:
        try:
            doc = getattr(self, "_current_doc", None)
            if doc is not None and text.strip():
                from tfcc.model import Block as _B
                doc.blocks = [_B(kind="paragraph", text=text)]
                doc.history.append({"stage": "manual_edit"})
                try:
                    self.library().update(doc)
                except Exception:  # noqa: BLE001
                    pass
            # Viewer workspace shows the same text
            viewer = getattr(self, "output_viewer", None)
            if viewer is not None:
                viewer.set_markdown(text)
            # Refresh any document pages that show the edited text.
            for page in self._page_widgets.values():
                refresh = getattr(page, "refresh", None)
                if callable(refresh):
                    try:
                        refresh()
                    except Exception:  # noqa: BLE001
                        pass
            self.set_status("Cleaned text updated everywhere", 3000)
        finally:
            if btn is not None:
                btn.setEnabled(True)
                btn.setText("Update")

    # -- on_ready: rail pages + actions ------------------------------------------
    def on_ready(self) -> None:
        # Frame builds pages via TABS/_v4_page during _setup_v4; here we only
        # attach services that need a visible window and register actions.
        try:
            self.notifications.attach(self)
        except Exception:  # noqa: BLE001
            pass
        self._install_document_palette()
        self._register_actions()
        self._maybe_onboard()
        self._refresh_all_pages()

    def _register_actions(self) -> None:
        reg = self.actions.register
        reg("studio.library", "Open Library", lambda: self.show_page(PAGE_LIBRARY),
            category="Studio", description="Search and browse documents", shortcut="Ctrl+L")
        reg("studio.fetch", "Fetch Source", self._on_fetch_from_field,
            category="Studio", description="Fetch the URL or file in the source field", shortcut="Ctrl+Enter")
        reg("studio.clean", "Clean Text", self._on_clean_editor,
            category="Studio", description="Clean the pasted text", shortcut="Ctrl+Shift+Return")
        reg("studio.copy", "Copy Output", self._on_copy,
            category="Studio", description="Copy the cleaned text")
        reg("studio.save", "Save Output", self._on_save,
            category="Studio", description="Save the cleaned text to a file")
        reg("studio.add_to_library", "Add to Library", self._on_add_to_library,
            category="Studio", description="Store the current document")
        reg("studio.diff", "Show Diff", self._on_diff,
            category="Studio", description="What cleaning removed")
        reg("studio.quality", "Show Quality", self._on_quality,
            category="Studio", description="Quality report for the current document")
        reg("studio.import_legacy", "Import Legacy History", self._import_legacy,
            category="Studio", description="Import notes from the 1.x history.json")
        reg("studio.refresh_library", "Refresh Library", self._refresh_all_pages,
            category="Studio", description="Reload library lists")
        reg("studio.next_doc", "Next Document", self._step_library_selection,
            category="Studio", description="Move to the next library result", shortcut="Ctrl+]")
        reg("studio.prev_doc", "Previous Document", lambda: self._step_library_selection(-1),
            category="Studio", description="Move to the previous library result", shortcut="Ctrl+[")
        reg("studio.watch_folder", "Watch Folder…", self._watch_folder,
            category="Studio", description="Clean and file new files from a folder")
        reg("studio.sync_export", "Export Library Bundle…", self._sync_export,
            category="Studio", description="Backup the library to a folder")
        reg("studio.sync_import", "Import Library Bundle…", self._sync_import,
            category="Studio", description="Merge a library bundle into this one")
        reg("studio.review", "Review Queue", self._open_review_queue,
            category="Studio", description="Documents not opened recently")

    # -- settings ------------------------------------------------------------------
    def build_settings_sections(self, settings) -> None:
        cfg = self._cfg
        # AI controls live in Settings — provider keys, models, engine
        try:
            settings.add_section(
                "Assistant",
                "Provider credentials, models and engine used by the assistant workspace.",
                lambda lay: lay.addWidget(self._aikit().settings_widget(lay.parentWidget()), 1))
        except Exception:  # noqa: BLE001
            pass
        settings.add_section(
            "TFCC Studio",
            "Engine settings used by this app. The CLI reads ~/.tfcc/config.toml instead.",
            None,
            fields=[
                Choice("tfcc.default_preset", "Cleaning preset",
                       options=[(n, n) for n in session.preset_names()],
                       default=cfg["default_preset"],
                       hint="Preset used when the source preset is set to auto."),
                Choice("tfcc.citation_style", "Citation style",
                       options=[(s.upper(), s) for s in citations.STYLES],
                       default=cfg["citation_style"]),
                Choice("tfcc.output_format", "Default export format",
                       options=[("Markdown", "md"), ("Text", "txt")],
                       default=cfg["output_format"]),
                Number("tfcc.workers", "Batch workers",
                       default=cfg["workers"], lo=1, hi=16, step=1),
                Number("tfcc.interval", "Seconds between requests to one site",
                       default=cfg["interval"], lo=0, hi=60, step=0.5),
                Number("tfcc.retries", "Batch retries",
                       default=cfg["retries"], lo=0, hi=10, step=1),
                Number("tfcc.polish_threshold", "Polish word-drift limit",
                       default=cfg["polish_threshold"], lo=0, hi=0.5, step=0.01),
                Text("tfcc.ollama_url", "Ollama URL", default=cfg["ollama_url"]),
                Text("tfcc.ollama_model", "Ollama model", default=cfg["ollama_model"]),
                Toggle("tfcc.allow_remote_models", "Allow remote model hosts",
                       default=cfg["allow_remote_models"]),
                Text("tfcc.whisper_model", "Whisper model size",
                       default=cfg["whisper_model"],
                       hint="Used by the audio command in the CLI."),
                PathField("tfcc.library_path", "Library database",
                          default=str(cfg["library_path"]), directory=False,
                          filters="SQLite database (*.db);;All files (*)",
                          hint="The app reopens the library when this changes.",
                          on_change=lambda *_a: self._reload_library()),
                Button("open_library_folder", "Open library folder",
                       on_change=self._open_library_folder,
                       hint="Reveal the folder containing library.db."),
                Button("import_legacy_history", "Import legacy history.json…",
                       on_change=self._import_legacy,
                       hint="Import notes from the 1.x app (idempotent)."),
                Info("tfcc_about", "About",
                     hint=f"Config file: {session.config.CONFIG_PATH} — edit it for CLI settings."),
            ])

    def _reload_library(self) -> None:
        old = self._library
        self._library = None
        if old is not None:
            try:
                old.close()
            except Exception:  # noqa: BLE001
                pass
        self.library()
        self._refresh_drawer()
        self._refresh_all_pages()
        self.set_status(f"Library: {self.library_path()}", 4000)

    def _open_library_folder(self) -> None:
        folder = Path(self.library_path()).parent
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _import_legacy(self) -> None:
        # The 1.x app stored notes under QStandardPaths AppConfigLocation with
        # org "Rama" / app "Transcript Cleaner"; also check a few common spots.
        home = Path.home()
        candidates = [p for p in (
            home / "Library/Application Support/Rama/Transcript Cleaner/history.json",
            home / "Library/Application Support/TFCC/Transcript Cleaner/history.json",
            home / ".config/Rama/Transcript Cleaner/history.json",
            home / ".config/TFCC/transcript-cleaner/history.json",
            home / ".tfcc/history.json",
        ) if p.exists()]
        if candidates:
            path, _ = QFileDialog.getOpenFileName(
                self, "Import legacy history", str(candidates[0]), "JSON files (*.json)")
        else:
            path, _ = QFileDialog.getOpenFileName(
                self, "Import legacy history", str(Path.home()), "JSON files (*.json)")
        if not path:
            return
        try:
            result = self.library().import_legacy(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Import failed", str(exc))
            return
        self.notifications.send(
            "Legacy import",
            f"Added {result['added']} note(s), skipped {result['skipped']}.", "success")
        self.set_status(f"Imported {result['added']} note(s)", 5000)
        self._refresh_all_pages()

    # -- page navigation -----------------------------------------------------------
    def set_status(self, message: str, timeout_ms: int = 0) -> None:
        """Status bar is hidden; mirror messages into the editor's status line."""
        super().set_status(message, timeout_ms)
        editor = getattr(self, "editor", None)
        if editor is not None:
            editor.status_label.setText(message)

    def _open_document(self, doc_id: str) -> None:
        """Open a library document in the existing rich Viewer workspace."""
        self._open_doc_in_viewer(doc_id)

    def _refresh_all_pages(self) -> None:
        self._refresh_drawer()
        lib_page = self.findChild(_LibraryPage)
        if lib_page is not None:
            lib_page.refresh()

    # -- command palette with document search ------------------------------------
    def _install_document_palette(self) -> None:
        """Replace the shell palette with one that also searches documents."""
        palette = _StudioPalette(
            self.actions, self, prefs=self.prefs,
            doc_searcher=self._palette_doc_search,
            on_open_doc=self._open_document)
        self.command_palette = palette
        self.actions.register(
            "app.command_palette", "Open Command Palette", palette.open,
            category="Application",
            description="Search commands and library documents", shortcut="Ctrl+K")

    def _palette_doc_search(self, query: str) -> list[tuple[str, str, str]]:
        try:
            hits = self.library().search(query, limit=8)
        except Exception:  # noqa: BLE001
            return []
        return [(h["id"], h.get("title") or h["id"], h.get("snippet") or "")
                for h in hits]

    # -- library power features ---------------------------------------------------
    def _step_library_selection(self, delta: int = 1) -> None:
        page = self.findChild(_LibraryPage)
        if page is None or not page.isVisible():
            self.show_page(PAGE_LIBRARY)
            page = self.findChild(_LibraryPage)
        if page is None:
            return
        row = page.list.currentRow()
        count = page.list.count()
        if count == 0:
            return
        page.list.setCurrentRow((row + delta) % count)
        item = page.list.currentItem()
        if item is not None:
            page._open_item(item)

    def _open_review_queue(self) -> None:
        rows = session.review_queue(self.library(), days=30, limit=30)
        if not rows:
            self.set_status("Nothing due for review", 3000)
            return
        menu = _SquircleMenu(self)
        for r in rows:
            label = f"{r['title'] or r['id']}  ({(r['last_read'] or 'never')[:10]})"
            menu.addAction(label[:90],
                           lambda i=str(r["id"]): self._open_document(i))
        menu.exec(self.mapToGlobal(self.rect().center()))

    def _watch_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Folder to watch")
        if not folder:
            return
        from tfcc import watch as _watch
        lib = self.library()
        report = _watch.scan_once(
            folder, lib, preset=str(self.prefs.get("tfcc.default_preset", "default")))
        self.notifications.send(
            "Watch folder",
            f"+{report['added']} new, {report['failed']} failed, {report['skipped']} seen.",
            "error" if report["failed"] else "success")
        self.set_status(f"Watch scan: +{report['added']} documents", 5000)
        self._refresh_all_pages()

    def _sync_export(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Export library bundle to")
        if not folder:
            return
        from tfcc import sync as _sync
        try:
            _sync.export_bundle(self.library(), folder)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        self.notifications.send("Library exported", f"Bundle written to {folder}", "success")
        self.set_status(f"Exported library bundle to {folder}", 5000)

    def _sync_import(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Import library bundle from")
        if not folder:
            return
        from tfcc import sync as _sync
        try:
            result = _sync.import_bundle(folder, self.library())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Import failed", str(exc))
            return
        self.notifications.send(
            "Library imported",
            f"Added {result['added']} document(s), skipped {result['skipped']}.", "success")
        self._refresh_all_pages()

    # -- first-run onboarding ------------------------------------------------------
    def _maybe_onboard(self) -> None:
        if self.prefs.get("tfcc.onboarded"):
            return
        from PySide6.QtGui import QGuiApplication
        if QGuiApplication.platformName() == "offscreen":
            self.prefs.set("tfcc.onboarded", True)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Welcome to TFCC Studio")
        dialog.resize(480, 380)
        lay = QVBoxLayout(dialog)
        lay.addWidget(QLabel(
            "<b>Welcome.</b><br><br>"
            "TFCC Studio fetches text from YouTube, web pages and files, cleans it, "
            "and keeps everything in a searchable library.<br><br>"
            "A few quick choices:"))
        lay.addWidget(QLabel("Cleaning preset:"))
        preset_combo = _SquircleCombo(self.ui, dialog)
        for name in session.preset_names():
            preset_combo.addItem(name, name)
        preset_combo.setCurrentText(
            str(self.prefs.get("tfcc.default_preset", self._cfg["default_preset"])))
        lay.addWidget(preset_combo)
        lay.addWidget(QLabel("Citation style:"))
        style_combo = _SquircleCombo(self.ui, dialog)
        for style in citations.STYLES:
            style_combo.addItem(style.upper(), style)
        style_combo.setCurrentText(
            str(self.prefs.get("tfcc.citation_style", self._cfg["citation_style"])).upper())
        lay.addWidget(style_combo)
        lay.addWidget(QLabel(f"Library: {self.library_path()}"))
        buttons = QHBoxLayout()
        skip = QPushButton("Skip", dialog)
        skip.clicked.connect(dialog.reject)
        go = QPushButton("Get started", dialog)
        go.setDefault(True)
        go.clicked.connect(dialog.accept)
        buttons.addStretch(1)
        buttons.addWidget(skip)
        buttons.addWidget(go)
        lay.addLayout(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.prefs.set("tfcc.default_preset", preset_combo.currentData())
            self.prefs.set("tfcc.citation_style", style_combo.currentData())
        self.prefs.set("tfcc.onboarded", True)

    # -- editor actions --------------------------------------------------------------
    def _on_fetch_from_field(self) -> None:
        src = self.editor.source_edit.text().strip()
        if src:
            self._on_fetch(src)

    def _on_stop_fetch(self) -> None:
        """Stop fetching: drop the queue and orphan the in-flight worker.
        We never terminate() a Python QThread (it segfaults mid-request);
        the orphan finishes silently in the background."""
        self._fetch_pending.clear()
        self.editor.set_queue([])
        for worker in list(self._workers):
            for sig in (getattr(worker, "done", None),
                        getattr(worker, "failed", None)):
                if sig is not None:
                    try:
                        sig.disconnect()
                    except (TypeError, RuntimeError):
                        pass
            self._workers.remove(worker)
            self._fetch_orphans.append(worker)
            worker.finished.connect(
                lambda w=worker: self._fetch_orphans.remove(w)
                if w in self._fetch_orphans else None)
        self.editor.set_fetching(False)
        self.editor.fetch_btn.setEnabled(True)
        self.set_status("Fetch stopped", 3000)

    def _on_fetch(self, source: str, preset: str = "youtube-auto", citation_style: str = "apa") -> None:
        source = (source or "").strip()
        if not source:
            return
        busy = self._workers and any(w.isRunning() for w in self._workers)
        if busy:
            # Queue it: fetches run one at a time, results land in order.
            self._fetch_pending.append((source, preset, citation_style))
            self.editor.set_queue([item[0] for item in self._fetch_pending])
            self.set_status(f"Queued ({len(self._fetch_pending)}): {source}", 4000)
            return
        self.editor.fetch_btn.setEnabled(False)
        worker = _FetchWorker(source, preset=preset, citation_style=citation_style)
        worker.done.connect(self._on_fetch_done)
        worker.failed.connect(self._on_fetch_failed)
        worker.finished.connect(lambda w=worker: self._forget_worker(w))
        self._workers.append(worker)
        worker.start()
        self.editor.set_fetching(True)
        self.set_status(f"Fetching {source} with engine '{preset}'…")

    def _pump_fetch_queue(self) -> None:
        """Start the next queued fetch, if any. Called when a fetch finishes."""
        if self._fetch_pending:
            nxt = self._fetch_pending.pop(0)
            self.editor.set_queue([item[0] for item in self._fetch_pending])
            self._on_fetch(nxt[0], nxt[1], nxt[2])  # source, preset, citation_style

    def _forget_worker(self, worker: QThread) -> None:
        if worker in self._workers:
            self._workers.remove(worker)
        self.editor.fetch_btn.setEnabled(True)
        if not any(w.isRunning() for w in self._workers):
            self.editor.set_fetching(False)
        QTimer.singleShot(0, self._pump_fetch_queue)

    def _on_fetch_done(self, doc: Document) -> None:
        # Get preset and citation_style from the worker that emitted this signal
        worker = self.sender()
        preset = getattr(worker, "preset", self._preset(doc)) if worker else self._preset(doc)
        citation_style = getattr(worker, "citation_style", "apa") if worker else "apa"

        try:
            doc.extra["raw_envelope"] = session.raw_envelope(doc)
        except Exception:  # noqa: BLE001
            pass

        # Store preset and citation_style in doc.extra for frontmatter
        doc.extra["preset"] = preset
        doc.extra["citation_style"] = citation_style

        # Step 1: Run the engine (preset) to clean the document
        session.clean_in_place(doc, preset=preset)
        self.set_status(f"Engine '{preset}' applied — adding citations…", 2000)

        # Step 2: Add citations to the document at the end
        try:
            from tfcc import citations
            citations.add_citations(doc, style=citation_style)
        except Exception:
            pass  # Citations may fail for some sources

        doc_id, is_new, flags = session.store_document(doc, self.library())
        self._show_cleaned(doc)
        title = doc.title or doc.source_name or doc_id
        self.set_status(f"Complete: Engine '{preset}' ran, citations '{citation_style}' added — {'Saved' if is_new else 'Already in library'}: {title}", 6000)
        if flags:
            self.set_status(f"{title} — quality flags: {'; '.join(flags[:2])}", 8000)
        self._refresh_all_pages()

    def _on_fetch_failed(self, message: str) -> None:
        # A bare pasted transcript is not a fetchable source: treat it as text.
        src = self.editor.source_edit.text().strip()
        if src and not Path(src).exists() and not src.startswith(("http://", "https://")):
            try:
                doc = session.paste_document(src)
            except ValueError:
                self.set_status(f"Fetch failed: {message}", 8000)
                return
            cleaned, _ = session.clean_copy(doc, preset=self._preset(doc))
            self._show_cleaned(cleaned)
            self.set_status("Treated input as pasted text", 4000)
            return
        self.set_status(f"Fetch failed: {message}", 8000)

    def _new_document(self) -> None:
        """Cmd/Ctrl+N — start a fresh editor document."""
        ed = getattr(self, "editor", None)
        if ed is None:
            return
        try:
            self._show_tab("Home")
        except Exception:  # noqa: BLE001
            pass
        for attr in ("raw_edit", "output"):
            w = getattr(ed, attr, None)
            if w is not None:
                w.clear()
        if hasattr(ed, "set_queue"):
            ed.set_queue([])
        if hasattr(ed, "set_fetching"):
            ed.set_fetching(False)

    def _on_print(self) -> None:
        """Cmd/Ctrl+P — print the editor's cleaned output (falls back to raw)."""
        from PySide6.QtGui import QTextDocument
        from PySide6.QtPrintSupport import QPrinter
        ed = getattr(self, "editor", None)
        text = ""
        if ed is not None:
            out = getattr(ed, "output", None)
            text = out.toPlainText() if out is not None else ""
            if not text.strip():
                raw = getattr(ed, "raw_edit", None)
                text = raw.toPlainText() if raw is not None else ""
        if not text.strip():
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        doc = QTextDocument()
        doc.setPlainText(text)
        dlg = QMessageBox(self)
        doc.print_(printer)

    def _toggle_fullscreen(self) -> None:
        self.setWindowState(
            Qt.WindowState.WindowFullScreen
            if not self.isFullScreen() else Qt.WindowState.WindowNoState)

    def _paste_match_style(self) -> None:
        """Paste-and-match-style — plain-text editors paste identically;
        forward to the focused editor widget."""
        w = QApplication.focusWidget()
        paste = getattr(w, "paste", None)
        if callable(paste):
            paste()

    def _find_edit(self):
        """The text edit find should target (editor raw or output)."""
        ed = getattr(self, "editor", None)
        if ed is None:
            return None
        for attr in ("output", "raw_edit"):
            w = getattr(ed, attr, None)
            if w is not None and w.hasFocus():
                return w
        for attr in ("output", "raw_edit"):
            w = getattr(ed, attr, None)
            if w is not None:
                return w
        return None

    def _find_prompt(self) -> None:
        from PySide6.QtWidgets import QInputDialog
        edit = self._find_edit()
        if edit is None:
            return
        cur = edit.textCursor()
        sel = cur.selectedText()
        text, ok = QInputDialog.getText(
            self, "Find", "Find:",
            text=sel or getattr(self, "_find_text", ""))
        if not ok:
            return
        self._find_text = text
        self._find_edit_widget = edit
        if text:
            self._find_in(edit, text, backwards=False)

    def _find_in(self, edit, text: str, backwards: bool) -> bool:
        doc = edit.document()
        cursor = edit.textCursor()
        flags = QTextDocument.FindFlag.FindCaseSensitively
        if backwards:
            flags |= QTextDocument.FindFlag.FindBackward
        found = doc.find(text, cursor, flags)
        if found.isNull():
            # wrap around
            cursor.movePosition(
                QTextCursor.MoveOperation.Start
                if not backwards else QTextCursor.MoveOperation.End)
            found = doc.find(text, cursor, flags)
        if not found.isNull():
            edit.setTextCursor(found)
            edit.ensureCursorVisible()
            return True
        return False

    def _find_step(self, direction: int) -> None:
        text = getattr(self, "_find_text", "")
        edit = getattr(self, "_find_edit_widget", None) or self._find_edit()
        if not text or edit is None:
            self._find_prompt()
            return
        self._find_edit_widget = edit
        self._find_in(edit, text, backwards=direction < 0)

    def _on_open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open document",
            "", "Documents (*.txt *.md *.srt *.vtt *.html *.htm *.docx *.pdf);;All files (*)")
        if not path:
            return
        self.editor.source_edit.setText(path)
        self._on_fetch(path)

    def _on_clean_editor(self) -> None:
        raw = self.editor.raw_edit.toPlainText()
        try:
            doc = session.paste_document(raw)
        except ValueError:
            self.set_status("Paste or fetch some text first", 4000)
            return
        cleaned, _ = session.clean_copy(doc, preset=self._preset(doc))
        self._show_cleaned(cleaned)
        self.set_status("Cleaned — nothing saved yet; use Add to library", 4000)

    def _show_cleaned(self, doc: Document) -> None:
        self._current_doc = doc
        self.editor.set_language(getattr(doc, "language", ""))
        self.editor.set_output(session.render(doc, style=self._style(),
                                              markdown=self.editor.markdown()))
        self.editor.raw_edit.setPlainText(
            doc.extra.get("raw_envelope") or doc.extra.get("raw_text", ""))

    def _on_copy(self) -> None:
        text = self.editor.output_text()
        if text.strip():
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.clipboard().setText(text)
            self.set_status("Copied to clipboard", 3000)
        else:
            self.set_status("Nothing to copy — run Clean or Fetch first", 4000)

    def _on_save(self) -> None:
        text = self.editor.output_text()
        if not text.strip():
            self.set_status("Nothing to save — run Clean or Fetch first", 4000)
            return
        fmt = "md" if self.editor.markdown() else "txt"
        title = (self._current_doc.title if self._current_doc else None) or "document"
        folder = self.editor.save_folder()

        if folder:
            # default folder set: auto-save straight into it, no dialog
            safe = "".join(c if c.isalnum() or c in "-_ " else "-"
                           for c in title).strip()[:80] or "document"
            path = Path(folder) / f"{safe}.{fmt}"
            self.editor.set_saving(True)
            QTimer.singleShot(350, lambda: self._write_save(path, text))
            return

        default = f"{title}.{fmt}"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save document", default,
            "Markdown (*.md);;Text files (*.txt)")
        if not path:
            return
        self.editor.set_saving(True)
        QTimer.singleShot(350, lambda: self._write_save(Path(path), text))

    def _write_save(self, path: Path, text: str) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        except OSError as exc:
            self.set_status(f"Could not save: {exc}", 8000)
        else:
            self.set_status(f"Saved {path.name} → {path.parent}", 4000)
        self.editor.set_saving(False)

    def _on_add_to_library(self) -> None:
        doc = self._current_doc
        if doc is None:
            self.set_status("Nothing to add — run Clean or Fetch first", 4000)
            return
        doc_id, is_new, _flags = session.store_document(doc, self.library())
        self._refresh_all_pages()
        self.set_status(
            f"{'Added' if is_new else 'Already in library'}: {doc.title or doc_id}", 5000)

    def _on_diff(self) -> None:
        doc = self._current_doc
        if doc is None:
            self.set_status("Nothing to diff — run Clean or Fetch first", 4000)
            return
        html = session.diff_html(doc)
        if html is None:
            self.set_status("No raw text kept for this document", 4000)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Diff — what cleaning removed")
        dialog.resize(760, 560)
        lay = QVBoxLayout(dialog)
        view = QTextBrowser(dialog)
        view.setHtml(html)
        lay.addWidget(view)
        dialog.exec()

    def _on_quality(self) -> None:
        doc = self._current_doc
        if doc is None:
            self.set_status("Nothing to check — run Clean or Fetch first", 4000)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Quality report")
        dialog.resize(560, 420)
        lay = QVBoxLayout(dialog)
        view = QPlainTextEdit(dialog)
        view.setReadOnly(True)
        view.setPlainText(session.quality_text(doc))
        lay.addWidget(view)
        dialog.exec()

    def _icon_button(self, kind: str, tooltip: str = ""):
        """AppShell-compatible helper: themed icon button for page chrome."""
        try:
            return _FrameIconButton(kind, self.ui, tooltip)
        except Exception:  # noqa: BLE001
            from PySide6.QtWidgets import QPushButton
            b = QPushButton(tooltip or kind)
            b.setToolTip(tooltip)
            return b

    def set_page_title(self, key: str = "", title: str = "") -> None:
        label = title or key or ""
        self.setWindowTitle(f"TFCC Studio — {label}" if label else "TFCC Studio")

    def set_status(self, message: str, timeout_ms: int = 0) -> None:
        label = getattr(self, "_status_label", None)
        if label is not None:
            label.setText(message)
            label.setToolTip(message)
            if timeout_ms:
                QTimer.singleShot(timeout_ms, lambda: label.setText(""))

    # -- lifecycle ------------------------------------------------------------------
    def closeEvent(self, event) -> None:
        for worker in list(getattr(self, "_workers", [])):
            worker.wait(15000)
        for worker in list(getattr(self, "_channel_workers", [])):
            worker.wait(15000)
        if self._library is not None:
            try:
                self._library.close()
            except Exception:  # noqa: BLE001
                pass
        super().closeEvent(event)



__all__ = ["StudioWindow"]
