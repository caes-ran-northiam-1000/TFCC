"""Studio workspace page implementations."""
from ..common import *  # noqa: F403
from ..workers import *  # noqa: F403
from ..widgets import *  # noqa: F403

from .library import _LibraryPage

class _ChannelPage(QWidget):
    """Channel workspace: resolve a YouTube channel/playlist (or a pasted
    list of videos), fetch each transcript one by one, clean + cite in
    batch, render files, then save everything to the library at the end."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        self._worker: _ChannelWorker | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }")
        scroll.viewport().setStyleSheet("background: transparent")

        content = QWidget()
        content.setSizePolicy(
            content.sizePolicy().horizontalPolicy(),
            content.sizePolicy().verticalPolicy())
        layout = QVBoxLayout(content)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        row = QHBoxLayout()
        row.setSpacing(shell.ui.s(8))
        self.source_edit = QPlainTextEdit()
        self.source_edit.setPlaceholderText(
            "Channel/playlist URL, video URLs/IDs, URL list, feed, "
            "sitemap or folder…")
        self.source_edit.setMaximumHeight(shell.ui.s(90))
        row.addWidget(self.source_edit, 1)
        layout.addLayout(row)

        overview_label = QLabel("Channel and playlist overview")
        overview_label.setStyleSheet("font-weight: 600")
        layout.addWidget(overview_label)
        self.overview = QTableWidget(0, 5)
        self.overview.setHorizontalHeaderLabels(
            ["Source", "Videos", "Done", "Failed", "Last run"])
        self.overview.setMaximumHeight(shell.ui.s(112))
        self.overview.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.overview.cellDoubleClicked.connect(self._select_subscription)
        layout.addWidget(self.overview)

        source_actions = QHBoxLayout()
        source_actions.addWidget(QLabel("Refresh subscriptions every"))
        self.schedule_hours = QSpinBox()
        self.schedule_hours.setRange(1, 24 * 30)
        self.schedule_hours.setValue(int(shell.prefs.get(
            "tfcc.channel_schedule_hours", 24)))
        self.schedule_hours.valueChanged.connect(self._schedule_hours_changed)
        source_actions.addWidget(self.schedule_hours)
        source_actions.addWidget(QLabel("hours"))
        self.schedule_cb = QCheckBox("Schedule new-video checks")
        self.schedule_cb.setChecked(bool(shell.prefs.get(
            "tfcc.channel_schedule_enabled", False)))
        self.schedule_cb.toggled.connect(self._schedule_toggled)
        self.schedule_cb.setToolTip(
            "Resolve saved subscriptions periodically; the run manifest skips old videos.")
        source_actions.addWidget(self.schedule_cb)
        self.subscribe_btn = QPushButton("Save subscription")
        self.subscribe_btn.clicked.connect(self._save_subscription)
        source_actions.addWidget(self.subscribe_btn)
        self.remove_subscription_btn = QPushButton("Remove selected")
        self.remove_subscription_btn.clicked.connect(self._remove_subscription)
        source_actions.addWidget(self.remove_subscription_btn)
        source_actions.addStretch(1)
        layout.addLayout(source_actions)

        row2 = QHBoxLayout()
        row2.setSpacing(shell.ui.s(8))
        row2.addWidget(QLabel("Output folder:"))
        self.out_edit = QLineEdit()
        try:
            default_out = (str(shell.prefs.get("tfcc.channel_out", "") or "")
                           or str(shell.prefs.get("tfcc.save_folder", "") or ""))
        except Exception:  # noqa: BLE001
            default_out = ""
        self.out_edit.setText(default_out or str(Path.home() / "tfcc-channel"))
        row2.addWidget(self.out_edit, 1)
        out_browse = QPushButton("Browse…")
        out_browse.clicked.connect(self._browse_out)
        row2.addWidget(out_browse)
        layout.addLayout(row2)

        # row 1: cleaning + citation options
        opts = QHBoxLayout()
        opts.setSpacing(shell.ui.s(8))
        opts.addWidget(QLabel("Preset:"))
        self.preset_combo = _SquircleCombo(shell.ui)
        for name in session.preset_names():
            self.preset_combo.addItem(name, name)
        opts.addWidget(self.preset_combo)
        opts.addWidget(QLabel("Style:"))
        self.style_combo = _SquircleCombo(shell.ui)
        for style in citations.STYLES:
            self.style_combo.addItem(style.upper(), style)
        opts.addWidget(self.style_combo)
        opts.addWidget(QLabel("Format:"))
        self.fmt_combo = _SquircleCombo(shell.ui)
        for fmt in ("md", "txt", "wiki"):
            self.fmt_combo.addItem(fmt.upper(), fmt)
        try:
            _saved_f = str(shell.prefs.get("tfcc.channel_fmt", "") or "")
            if _saved_f:
                _idx = self.fmt_combo.findData(_saved_f)
                if _idx >= 0:
                    self.fmt_combo.setCurrentIndex(_idx)
        except Exception:  # noqa: BLE001
            pass
        opts.addWidget(self.fmt_combo)
        opts.addWidget(QLabel("Collection:"))
        self.collection_edit = QLineEdit()
        self.collection_edit.setPlaceholderText("optional")
        self.collection_edit.setMaximumWidth(shell.ui.s(160))
        try:
            self.collection_edit.setText(
                str(shell.prefs.get("tfcc.channel_collection", "") or ""))
        except Exception:  # noqa: BLE001
            pass
        opts.addWidget(self.collection_edit)
        opts.addStretch(1)
        layout.addLayout(opts)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Saved preset:"))
        self.saved_preset_combo = _SquircleCombo(shell.ui)
        self.saved_preset_combo.currentIndexChanged.connect(self._apply_preset)
        preset_row.addWidget(self.saved_preset_combo)
        self.preset_name_edit = QLineEdit()
        self.preset_name_edit.setPlaceholderText("Name this preset")
        self.preset_name_edit.setMaximumWidth(shell.ui.s(190))
        preset_row.addWidget(self.preset_name_edit)
        self.save_preset_btn = QPushButton("Save preset")
        self.save_preset_btn.clicked.connect(self._save_preset)
        preset_row.addWidget(self.save_preset_btn)
        preset_row.addStretch(1)
        layout.addLayout(preset_row)

        # row 2: pacing + actions
        pace = QHBoxLayout()
        pace.setSpacing(shell.ui.s(8))
        pace.addWidget(QLabel("Interval (s):"))
        self.interval_spin = QDoubleSpinBox()
        self.interval_spin.setRange(0, 60)
        self.interval_spin.setSingleStep(0.5)
        self.interval_spin.setValue(float(shell.prefs.get("tfcc.interval", 1.0)))
        pace.addWidget(self.interval_spin)
        pace.addWidget(QLabel("Retries:"))
        self.retries_spin = QSpinBox()
        self.retries_spin.setRange(0, 10)
        self.retries_spin.setValue(int(shell.prefs.get("tfcc.retries", 3)))
        pace.addWidget(self.retries_spin)
        pace.addWidget(QLabel("Workers:"))
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(1, 8)
        self.workers_spin.setValue(int(shell.prefs.get("tfcc.workers", 1)))
        pace.addWidget(self.workers_spin)
        self.force_cb = QCheckBox("Re-run done")
        self.force_cb.setToolTip("Ignore manifest 'done' entries and redo them")
        pace.addWidget(self.force_cb)
        pace.addStretch(1)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setToolTip("Resolve the channel and count videos")
        self.refresh_btn.clicked.connect(self._refresh_count)
        pace.addWidget(self.refresh_btn)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setToolTip("Stop the running channel fetch")
        self.cancel_btn.clicked.connect(self._cancel_run)
        pace.addWidget(self.cancel_btn)
        self.run_btn = QPushButton("Fetch channel")
        self.run_btn.clicked.connect(self._run)
        pace.addWidget(self.run_btn)
        self.run_loader = _SvgLoader(
            PROJECT_ROOT / "assets" / "loading.svg",
            size=shell.ui.s(24))
        pace.addWidget(self.run_loader)
        layout.addLayout(pace)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setMaximumHeight(shell.ui.s(8))
        layout.addWidget(self.progress)
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setMaximumHeight(shell.ui.s(20))
        layout.addWidget(self.status_label)

        self.run_tabs = QTabWidget()
        dashboard_page = QWidget()
        dashboard_layout = QVBoxLayout(dashboard_page)
        dashboard_layout.setContentsMargins(0, 0, 0, 0)
        recover = QHBoxLayout()
        self.retry_selected_btn = QPushButton("Retry selected")
        self.retry_selected_btn.clicked.connect(self._retry_selected)
        recover.addWidget(self.retry_selected_btn)
        self.retry_failed_btn = QPushButton("Retry failed")
        self.retry_failed_btn.clicked.connect(self._retry_failed)
        recover.addWidget(self.retry_failed_btn)
        self.resume_btn = QPushButton("Resume run")
        self.resume_btn.clicked.connect(self._resume_run)
        recover.addWidget(self.resume_btn)
        self.view_error_btn = QPushButton("View error")
        self.view_error_btn.clicked.connect(self._view_error)
        recover.addWidget(self.view_error_btn)
        recover.addStretch(1)
        dashboard_layout.addLayout(recover)
        self.dashboard = QTableWidget(0, 7)
        self.dashboard.setHorizontalHeaderLabels(
            ["Use", "Thumbnail", "Title", "Duration", "Status", "Error", "URL"])
        self.dashboard.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.dashboard.itemChanged.connect(self._queue_item_changed)
        dashboard_layout.addWidget(self.dashboard, 1)
        self.results = QPlainTextEdit()
        self.results.setReadOnly(True)
        self.results.setMinimumHeight(shell.ui.s(120))
        self.results.setPlaceholderText("Run details and export messages…")
        dashboard_layout.addWidget(self.results)
        self.run_tabs.addTab(dashboard_page, "Video queue and run dashboard")

        saved_page = QWidget()
        saved_layout = QVBoxLayout(saved_page)
        saved_layout.setContentsMargins(0, 0, 0, 0)
        filter_row = QHBoxLayout()
        self.filter_source = QLineEdit()
        self.filter_source.setPlaceholderText("Source")
        filter_row.addWidget(self.filter_source)
        self.filter_after = QLineEdit()
        self.filter_after.setPlaceholderText("From date (YYYY-MM-DD)")
        filter_row.addWidget(self.filter_after)
        self.filter_before = QLineEdit()
        self.filter_before.setPlaceholderText("To date (YYYY-MM-DD)")
        filter_row.addWidget(self.filter_before)
        self.filter_status = _SquircleCombo(shell.ui)
        for value in ("", "saved", "failed", "skipped", "fetching", "cleaning"):
            self.filter_status.addItem(value.title() or "Any status", value)
        filter_row.addWidget(self.filter_status)
        self.filter_playlist = QLineEdit()
        self.filter_playlist.setPlaceholderText("Playlist")
        filter_row.addWidget(self.filter_playlist)
        self.filter_collection = QLineEdit()
        self.filter_collection.setPlaceholderText("Collection")
        filter_row.addWidget(self.filter_collection)
        self.filter_keywords = QLineEdit()
        self.filter_keywords.setPlaceholderText("Keywords")
        filter_row.addWidget(self.filter_keywords)
        filter_btn = QPushButton("Filter")
        filter_btn.clicked.connect(self._apply_filters)
        filter_row.addWidget(filter_btn)
        saved_layout.addLayout(filter_row)
        self.saved_documents = QTableWidget(0, 4)
        self.saved_documents.setHorizontalHeaderLabels(
            ["Title", "Source", "Date", "Status"])
        self.saved_documents.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.saved_documents.cellDoubleClicked.connect(self._open_saved_document)
        saved_layout.addWidget(self.saved_documents, 1)
        output_tools = QHBoxLayout()
        self.markdown_preview_btn = QPushButton("Markdown preview")
        self.markdown_preview_btn.clicked.connect(self._preview_saved_markdown)
        output_tools.addWidget(self.markdown_preview_btn)
        self.open_output_btn = QPushButton("Open output folder")
        self.open_output_btn.clicked.connect(self._open_output_folder)
        output_tools.addWidget(self.open_output_btn)
        self.stats_btn = QPushButton("Corpus stats")
        self.stats_btn.clicked.connect(self._show_corpus_stats)
        output_tools.addWidget(self.stats_btn)
        self.manifest_btn = QPushButton("Export manifest…")
        self.manifest_btn.clicked.connect(self._export_manifest)
        output_tools.addWidget(self.manifest_btn)
        self.citations_btn = QPushButton("Export citations…")
        self.citations_btn.clicked.connect(self._export_citations)
        output_tools.addWidget(self.citations_btn)
        output_tools.addStretch(1)
        saved_layout.addLayout(output_tools)
        self.run_tabs.addTab(saved_page, "Filters and output")
        layout.addWidget(self.run_tabs, 1)

        self._item_attempts: dict[str, int] = {}
        self._current_item = ""
        self._queue: list[dict] = []
        self._thumbnail_manager = QNetworkAccessManager(self)
        self.clear_btn = QToolButton(self.results)
        self.clear_btn.setObjectName("edgeJumpFab")
        self.clear_btn.setText("Clear")
        self.clear_btn.setFixedSize(52, 24)
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self.results.clear)

        def _place_clear() -> None:
            self.clear_btn.move(
                self.results.width() - self.clear_btn.width() - 8,
                self.results.height() - self.clear_btn.height() - 8)
            self.clear_btn.raise_()
        self.results.installEventFilter(
            _EdgeJumpFilter(self.results, self.clear_btn, _place_clear))
        _place_clear()
        self._schedule_timer = QTimer(self)
        self._schedule_timer.setInterval(60_000)
        self._schedule_timer.timeout.connect(self._schedule_tick)
        self._schedule_timer.start()
        self._load_presets()
        self._refresh_overview()

    def _queue_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != 0:
            return
        url = str(item.data(Qt.ItemDataRole.UserRole) or "")
        for entry in self._queue:
            if entry["url"] == url:
                entry["selected"] = item.checkState() == Qt.CheckState.Checked
                break

    def _populate_queue(self, entries: list[dict], source: str | None = None) -> None:
        if source is not None:
            self._queue_source = source
        self._queue = [dict(entry, selected=True, status="queued", error="")
                       for entry in entries]
        self.dashboard.blockSignals(True)
        self.dashboard.setRowCount(len(self._queue))
        for row, entry in enumerate(self._queue):
            use = QTableWidgetItem()
            use.setFlags(use.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            use.setCheckState(Qt.CheckState.Checked)
            use.setData(Qt.ItemDataRole.UserRole, entry["url"])
            title = QTableWidgetItem(str(entry.get("title") or entry["url"]))
            duration = entry.get("duration")
            duration_text = (f"{int(duration) // 60}:{int(duration) % 60:02d}"
                             if isinstance(duration, (int, float)) else "")
            duration_item = QTableWidgetItem(duration_text)
            thumbnail_url = str(entry.get("thumbnail") or "")
            thumbnail = QTableWidgetItem("Loading…" if thumbnail_url else "—")
            thumbnail.setToolTip(thumbnail_url)
            status = QTableWidgetItem("queued")
            error = QTableWidgetItem("")
            url = QTableWidgetItem(entry["url"])
            for cell in (title, duration_item, status, error, url):
                if thumbnail_url:
                    cell.setToolTip(f"Thumbnail: {thumbnail_url}")
            self.dashboard.setItem(row, 0, use)
            self.dashboard.setItem(row, 1, thumbnail)
            self.dashboard.setItem(row, 2, title)
            self.dashboard.setItem(row, 3, duration_item)
            self.dashboard.setItem(row, 4, status)
            self.dashboard.setItem(row, 5, error)
            self.dashboard.setItem(row, 6, url)
            self.dashboard.setRowHeight(row, 58)
            if thumbnail_url:
                reply = self._thumbnail_manager.get(
                    QNetworkRequest(QUrl(thumbnail_url)))
                reply.finished.connect(
                    lambda r=reply, row_index=row, url=thumbnail_url:
                    self._set_thumbnail(r, row_index, url))
        self.dashboard.resizeColumnsToContents()
        self.dashboard.blockSignals(False)

    def _set_thumbnail(self, reply, row: int, thumbnail_url: str) -> None:
        try:
            item = (self.dashboard.item(row, 1)
                    if row < self.dashboard.rowCount() else None)
            if item is None or item.toolTip() != thumbnail_url:
                return
            if reply.error() != QNetworkReply.NetworkError.NoError:
                item.setText("Unavailable")
                return
            data = bytes(reply.readAll())
            pixmap = QPixmap()
            if pixmap.loadFromData(data):
                item.setText("")
                item.setIcon(QIcon(pixmap.scaled(
                    96, 54, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation)))
            else:
                item.setText("Unavailable")
        finally:
            reply.deleteLater()

    def _queue_row(self, url: str) -> int:
        for row in range(self.dashboard.rowCount()):
            item = self.dashboard.item(row, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) == url:
                return row
        return -1

    def _set_queue_status(self, url: str, status: str, error: str = "") -> None:
        row = self._queue_row(url)
        if row < 0:
            return
        self.dashboard.item(row, 4).setText(status)
        self.dashboard.item(row, 5).setText(error)
        for entry in self._queue:
            if entry["url"] == url:
                entry["status"] = status
                entry["error"] = error
                break

    def _refresh_overview(self) -> None:
        subscriptions = channels.list_subscriptions(self.shell.library())
        self.overview.setRowCount(len(subscriptions))
        for row, subscription in enumerate(subscriptions):
            stats = channels.manifest_overview(
                subscription.get("manifest") or
                (Path(subscription.get("out_dir") or self.out_edit.text())
                 / "channel-manifest.json"))
            values = (
                subscription.get("name") or subscription["source"],
                str(stats["videos"]), str(stats["done"]), str(stats["failed"]),
                stats["last_run"] or "—",
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setToolTip(subscription["source"])
                self.overview.setItem(row, column, cell)
            self.overview.item(row, 0).setData(
                Qt.ItemDataRole.UserRole, subscription["source"])
        self.overview.resizeColumnsToContents()

    def _select_subscription(self, row: int, _column: int) -> None:
        item = self.overview.item(row, 0)
        if item:
            self.source_edit.setPlainText(
                str(item.data(Qt.ItemDataRole.UserRole) or item.text()))

    def _save_subscription(self) -> None:
        source = self.source_edit.toPlainText().strip()
        out_dir = self.out_edit.text().strip()
        if not source or not out_dir:
            self.shell.set_status("Enter a source and output folder first", 4000)
            return
        manifest_path = str(Path(out_dir) / "channel-manifest.json")
        metadata = self._queue[0] if self._queue and \
            getattr(self, "_queue_source", "") == source else {}
        channels.save_subscription(
            self.shell.library(), source,
            name=(metadata.get("playlist") or metadata.get("channel") or source),
            interval_hours=self.schedule_hours.value(),
            manifest=manifest_path, out_dir=out_dir)
        self.schedule_cb.setChecked(True)
        self._refresh_overview()
        self.shell.set_status("Channel subscription saved", 3000)

    def _remove_subscription(self) -> None:
        row = self.overview.currentRow()
        item = self.overview.item(row, 0) if row >= 0 else None
        source = str(item.data(Qt.ItemDataRole.UserRole) or "") if item else ""
        if not source:
            self.shell.set_status("Select a subscription first", 3000)
            return
        channels.delete_subscription(self.shell.library(), source)
        self._refresh_overview()
        self.shell.set_status("Channel subscription removed", 3000)

    def _schedule_toggled(self, enabled: bool) -> None:
        self.shell.prefs.set("tfcc.channel_schedule_enabled", enabled)
        self.shell.prefs.set(
            "tfcc.channel_schedule_hours", self.schedule_hours.value())

    def _schedule_hours_changed(self, hours: int) -> None:
        self.shell.prefs.set("tfcc.channel_schedule_hours", hours)

    def _load_presets(self) -> None:
        presets = channels.list_presets(self.shell.library())
        self.saved_preset_combo.blockSignals(True)
        self.saved_preset_combo.clear()
        self.saved_preset_combo.addItem("Select saved preset", "")
        for preset in presets:
            self.saved_preset_combo.addItem(preset["name"], preset["name"])
        self.saved_preset_combo.blockSignals(False)

    def _save_preset(self) -> None:
        name = self.preset_name_edit.text().strip()
        params = {
            "preset": str(self.preset_combo.currentData() or "default"),
            "style": str(self.style_combo.currentData() or "apa"),
            "fmt": str(self.fmt_combo.currentData() or "md"),
            "interval": self.interval_spin.value(),
            "retries": self.retries_spin.value(),
            "workers": self.workers_spin.value(),
            "collection": self.collection_edit.text().strip(),
            "out_dir": self.out_edit.text().strip(),
        }
        try:
            channels.save_preset(self.shell.library(), name, params)
        except ValueError as exc:
            self.shell.set_status(str(exc), 4000)
            return
        self._load_presets()
        index = self.saved_preset_combo.findData(name)
        self.saved_preset_combo.setCurrentIndex(index)
        self.shell.set_status(f"Saved preset '{name}'", 3000)

    def _apply_preset(self, _index: int) -> None:
        name = self.saved_preset_combo.currentData()
        if not name:
            return
        params = self.shell.library().kv_get(channels.PRESET_PREFIX + str(name))
        if not params:
            return
        import json
        settings = json.loads(params)
        for combo, key in ((self.preset_combo, "preset"),
                           (self.style_combo, "style"), (self.fmt_combo, "fmt")):
            index = combo.findData(settings[key])
            if index >= 0:
                combo.setCurrentIndex(index)
        self.interval_spin.setValue(float(settings["interval"]))
        self.retries_spin.setValue(int(settings["retries"]))
        self.workers_spin.setValue(int(settings["workers"]))
        self.collection_edit.setText(settings["collection"])
        self.out_edit.setText(settings["out_dir"])

    def _apply_filters(self) -> None:
        manifest_path = Path(self.out_edit.text().strip()) / "channel-manifest.json"
        statuses: dict[str, str] = {}
        manifest = corpus.Manifest(manifest_path)
        for url, entry in manifest.entries.items():
            statuses[url] = {"done": "saved", "failed": "failed"}.get(
                entry.status, entry.status)
        try:
            rows = channels.filter_documents(
                self.shell.library(), source=self.filter_source.text().strip(),
                after=self.filter_after.text().strip(),
                before=self.filter_before.text().strip(),
                status=str(self.filter_status.currentData() or ""),
                playlist=self.filter_playlist.text().strip(),
                collection=self.filter_collection.text().strip(),
                keywords=self.filter_keywords.text().strip(), statuses=statuses)
        except ValueError as exc:
            self.shell.set_status(f"Could not filter documents: {exc}", 5000)
            return
        self.saved_documents.setRowCount(len(rows))
        for row, doc in enumerate(rows):
            values = (doc.get("title") or "(untitled)",
                      doc.get("source_name") or doc.get("source_type") or "",
                      doc.get("published") or doc.get("retrieved") or "",
                      doc.get("status") or "saved")
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if column == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, doc["id"])
                self.saved_documents.setItem(row, column, cell)
        self.saved_documents.resizeColumnsToContents()

    def _selected_saved_id(self) -> str | None:
        row = self.saved_documents.currentRow()
        if row < 0 or self.saved_documents.item(row, 0) is None:
            return None
        doc_id = self.saved_documents.item(row, 0).data(Qt.ItemDataRole.UserRole)
        return str(doc_id) if doc_id else None

    def _open_saved_document(self, row: int, _column: int) -> None:
        doc_id = self.saved_documents.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if doc_id:
            self.shell._load_note(str(doc_id))

    def _preview_saved_markdown(self) -> None:
        doc_id = self._selected_saved_id()
        if not doc_id:
            self.shell.set_status("Select a saved document first", 3000)
            return
        doc = self.shell.library().get(doc_id)
        preview = QTextBrowser()
        preview.setMarkdown(session.render(doc, style=self.style_combo.currentData()))
        dialog = QDialog(self)
        dialog.setWindowTitle("Generated Markdown preview")
        dialog.resize(self.shell.ui.s(820), self.shell.ui.s(620))
        dialog_layout = QVBoxLayout(dialog)
        dialog_layout.addWidget(preview)
        dialog.exec()

    def _open_output_folder(self) -> None:
        path = Path(self.out_edit.text().strip()).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _show_corpus_stats(self) -> None:
        stats = channels.manifest_overview(
            Path(self.out_edit.text().strip()) / "channel-manifest.json")
        count = len(self.shell.library().list())
        QMessageBox.information(
            self, "Corpus statistics",
            f"Library documents: {count}\nVideos in manifest: {stats['videos']}\n"
            f"Completed: {stats['done']}\nFailed: {stats['failed']}\n"
            f"Completion: {stats['completion']:.0%}\n"
            f"Last run: {stats['last_run'] or '—'}")

    def _open_manifest(self) -> None:
        path = Path(self.out_edit.text().strip()) / "channel-manifest.json"
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            self.shell.set_status("No manifest exists for this output folder", 3000)

    def _open_citations(self) -> None:
        path = Path(self.out_edit.text().strip()) / (
            f"citations-{self.style_combo.currentData() or 'apa'}.txt")
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            self.shell.set_status("No citations export exists for this output folder", 3000)

    def _export_file(self, source: Path, title: str) -> None:
        if not source.exists():
            self.shell.set_status(f"No {title.lower()} exists for this output folder", 3000)
            return
        destination, _ = QFileDialog.getSaveFileName(
            self, f"Export {title}", str(source), "All files (*)")
        if destination:
            Path(destination).write_bytes(source.read_bytes())

    def _export_manifest(self) -> None:
        self._export_file(Path(self.out_edit.text().strip()) /
                          "channel-manifest.json", "Manifest")

    def _export_citations(self) -> None:
        self._export_file(
            Path(self.out_edit.text().strip()) /
            f"citations-{self.style_combo.currentData() or 'apa'}.txt",
            "Citations")

    def _selected_queue_urls(self, status: str | None = None) -> list[str]:
        return [entry["url"] for entry in self._queue
                if entry.get("selected") and
                (status is None or entry.get("status") == status)]

    def _retry_selected(self) -> None:
        urls = self._selected_queue_urls()
        if urls:
            self._run(source_override=urls)
        else:
            self.shell.set_status("Select one or more videos first", 3000)

    def _retry_failed(self) -> None:
        failed = [entry["url"] for entry in self._queue
                  if entry.get("status") == "failed"]
        if failed:
            self._run(source_override=failed)
        else:
            self.shell.set_status("There are no failed videos to retry", 3000)

    def _resume_run(self) -> None:
        self._run(selected_only=False)

    def _view_error(self) -> None:
        row = self.dashboard.currentRow()
        error = self.dashboard.item(row, 5).text() if row >= 0 and self.dashboard.item(row, 5) else ""
        if error:
            QMessageBox.information(self, "Video error", error)
        else:
            self.shell.set_status("Select a failed video to view its error", 3000)

    def _schedule_tick(self) -> None:
        if not self.schedule_cb.isChecked() or (self._worker and self._worker.isRunning()):
            return
        now = datetime.now()
        for subscription in channels.list_subscriptions(self.shell.library()):
            source = subscription["source"]
            last = self.shell.library().kv_get("channel-last-run:" + source, "")
            try:
                last_time = datetime.fromisoformat(last) if last else None
            except ValueError:
                last_time = None
            due = (last_time is None or
                   now - last_time >= timedelta(hours=int(subscription["interval_hours"])))
            if not due:
                continue
            self._scheduled_source = source
            self._run(source_text=source,
                      out_dir=subscription.get("out_dir") or self.out_edit.text().strip(),
                      selected_only=False)
            break

    def _browse_out(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Output folder")
        if path:
            self.out_edit.setText(path)

    def _refresh_count(self) -> None:
        source = self.source_edit.toPlainText().strip()
        if not source:
            self.shell.set_status("Paste a channel or video list first", 4000)
            return
        self.status_label.setText("Resolving…")
        QApplication.processEvents()
        try:
            items, method = channels.resolve_source_details(source)
        except Exception as exc:  # noqa: BLE001
            self.status_label.setText(f"Resolve failed: {exc}")
            return
        self._populate_queue(items, source)
        self.status_label.setText(
            f"{len(items)} video(s) found via {method}" if items else "No videos found")
        self.progress.setRange(0, max(len(items), 1))
        self.progress.setValue(0)

    def _on_resolved(self, entries: list[dict]) -> None:
        urls = [entry["url"] for entry in entries]
        current = [entry["url"] for entry in self._queue]
        if not urls or all(url in current for url in urls):
            return
        self._populate_queue(entries, getattr(self, "_active_source", ""))

    def _run(self, source_override: list[str] | None = None, *,
             source_text: str | None = None, out_dir: str | None = None,
             selected_only: bool = True) -> None:
        source = (source_text if source_text is not None
                  else self.source_edit.toPlainText().strip())
        out_dir = out_dir if out_dir is not None else self.out_edit.text().strip()
        if not source or not out_dir:
            self.shell.set_status("Channel needs a source and an output folder", 4000)
            return
        if self._worker is not None and self._worker.isRunning():
            return
        if (source_override is None and selected_only and self._queue and
                source == getattr(self, "_queue_source", "")):
            source_override = self._selected_queue_urls()
            if not source_override:
                self.shell.set_status("Select one or more videos first", 3000)
                return
        if source_override is not None:
            for url in source_override:
                self._set_queue_status(url, "queued")
        self._active_manifest_path = Path(out_dir) / "channel-manifest.json"
        self._active_source = source
        self._active_out_dir = out_dir
        self._active_collection = self.collection_edit.text().strip()
        self._active_style = str(self.style_combo.currentData() or "apa")
        self._active_format = str(self.fmt_combo.currentData() or "md")
        # persist every setting so the next run/instance restores them
        for _k, _v in (
            ("tfcc.channel_out", self.out_edit.text().strip()),
            ("tfcc.channel_preset", str(self.preset_combo.currentData() or "")),
            ("tfcc.channel_style", str(self.style_combo.currentData() or "")),
            ("tfcc.channel_collection", self.collection_edit.text().strip()),
            ("tfcc.channel_fmt", str(self.fmt_combo.currentData() or "md")),
            ("tfcc.interval", self.interval_spin.value()),
            ("tfcc.retries", self.retries_spin.value()),
            ("tfcc.channel_schedule_enabled", self.schedule_cb.isChecked()),
            ("tfcc.channel_schedule_hours", self.schedule_hours.value()),
        ):
            try:
                self.shell.prefs.set(_k, _v)
            except Exception:  # noqa: BLE001
                pass
        self.results.clear()
        self._item_attempts.clear()
        self._current_item = ""
        self._run_t0 = time.monotonic()
        self.progress.setRange(0, 0)
        self.run_btn.setEnabled(False)
        self.cancel_btn.setVisible(True)
        self.status_label.setText("Resolving channel…")
        self._worker = _ChannelWorker(
            self.shell, source, out_dir,
            preset=str(self.preset_combo.currentData() or "default"),
            style=str(self.style_combo.currentData() or "apa"),
            fmt=str(self.fmt_combo.currentData() or "md"),
            interval=self.interval_spin.value(),
            retries=self.retries_spin.value(),
            collection=self.collection_edit.text().strip(),
            library_path=self.shell.library_path(),
            workers=self.workers_spin.value(),
            force=self.force_cb.isChecked(),
            source_override=source_override,
        )
        self._worker.started.connect(self._on_started)
        self._worker.resolved.connect(self._on_resolved)
        self._worker.progressed.connect(self._on_progress)
        self._worker.item_stage.connect(self._on_item_stage)
        self._worker.item_saved.connect(self._on_item_saved)
        self._worker.item_failed.connect(self._on_item_failed)
        self._worker.logline.connect(self._on_logline)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self.shell._channel_workers.append(self._worker)
        self._worker.start()

    def _on_started(self, total: int) -> None:
        self.progress.setRange(0, total)
        self.status_label.setText(f"{total} video(s)")
        self.run_loader.start()
        self.results.appendPlainText(
            f"── channel run ──\n"
            f"source: {getattr(self, '_active_source', self.source_edit.toPlainText().strip())}\n"
            f"preset: {self.preset_combo.currentData()}   "
            f"style: {getattr(self, '_active_style', self.style_combo.currentData())}   "
            f"format: {getattr(self, '_active_format', self.fmt_combo.currentData())}   "
            f"collection: {getattr(self, '_active_collection', self.collection_edit.text().strip()) or '-'}\n"
            f"interval: {self.interval_spin.value()}s   "
            f"retries: {self.retries_spin.value()}   "
            f"workers: {self.workers_spin.value()}   "
            f"re-run done: {'yes' if self.force_cb.isChecked() else 'no'}\n"
            f"output: {getattr(self, '_active_out_dir', self.out_edit.text().strip())}\n"
            f"videos: {total}\n")

    def _on_logline(self, text: str) -> None:
        self.results.appendPlainText(f"» {text}")

    def _on_progress(self, attempted: int, total: int, item: str) -> None:
        self.progress.setValue(min(attempted, total))
        self.status_label.setText(f"{attempted}/{total}: {item}")
        self._current_item = item
        self._set_queue_status(item, "fetching")
        self.results.appendPlainText(f"→ [{attempted}/{total}] {item}")

    def _on_item_stage(self, item: str, stage: str) -> None:
        self.status_label.setText(stage)
        if stage.startswith("retry"):
            status = "fetching"
        elif stage.startswith("fetched") or stage.startswith("fetching"):
            status = "fetching"
        elif stage.startswith("clean"):
            status = "cleaning"
        else:
            status = stage
        self._set_queue_status(item, status)
        self.results.appendPlainText(f"     {stage}")

    def _on_item_saved(self, item: str, detail: str) -> None:
        self._set_queue_status(item, "saved")
        self.results.appendPlainText(f"     ✓ {detail}")

    def _on_item_failed(self, item: str, reason: str) -> None:
        self._set_queue_status(item, "failed", reason)
        self.results.appendPlainText(f"     ✗ {item}\n       {reason}")

    def _on_finished(self, report, docs) -> None:
        self._forget_worker()
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        n = len(docs or [])
        self.run_loader.stop()
        elapsed = time.monotonic() - getattr(self, "_run_t0", time.monotonic())
        lines = [
            f"Done: {report.done}   Failed: {report.failed}   "
            f"Skipped: {report.skipped}   Duplicates: {report.duplicates}   "
            f"({elapsed / 60:.1f} min)",
            f"Saved {n} document(s) to the library"
            + (f" (collection: {self._active_collection})"
               if getattr(self, "_active_collection", "") else ""),
            f"Files + citations-{getattr(self, '_active_style', 'apa')}.txt "
            f"→ {getattr(self, '_active_out_dir', self.out_edit.text().strip())}",
        ]
        for item, reason in report.failures:
            self._set_queue_status(item, "failed", reason)
            lines.append(f"FAILED {item}: {reason}")
        manifest = corpus.Manifest(
            getattr(self, "_active_manifest_path",
                    Path(self.out_edit.text().strip()) / "channel-manifest.json"))
        for entry in self._queue:
            if (entry["status"] == "queued" and
                    manifest.entries.get(entry["url"]) and
                    manifest.entries[entry["url"]].status == "done"):
                self._set_queue_status(entry["url"], "skipped")
        self.results.appendPlainText("\n" + "\n".join(lines))
        self.status_label.setText(lines[0])
        self.run_btn.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self._worker = None
        self._finish_scheduled_run()
        self._refresh_overview()
        lib_page = self.shell.findChild(_LibraryPage)
        if lib_page is not None:
            lib_page.refresh()
        self.shell._refresh_drawer()
        self.shell.notifications.send(
            "Channel fetch finished",
            f"{report.done} done, {report.failed} failed — {n} saved.",
            "error" if report.failed else "success")

    def _cancel_run(self) -> None:
        # cooperative: the batch checks this flag between items — terminating
        # a Python QThread mid-request segfaults (see crash report)
        if self._worker is not None:
            self._worker._cancelled = True
            self.status_label.setText("Cancelling after current item…")
            self.results.appendPlainText("── cancel requested ──")

    def _forget_worker(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None and worker in self.shell._channel_workers:
            self.shell._channel_workers.remove(worker)

    def _on_failed(self, message: str) -> None:
        self._forget_worker()
        self.run_loader.stop()
        self.progress.setRange(0, 1)
        self.status_label.setText(message)
        self.results.appendPlainText(f"ERROR: {message}")
        self.run_btn.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self._finish_scheduled_run()
        self._refresh_overview()

    def _finish_scheduled_run(self) -> None:
        source = getattr(self, "_scheduled_source", None)
        if source:
            self.shell.library().kv_set(
                "channel-last-run:" + source,
                datetime.now().isoformat(timespec="seconds"))
            self._scheduled_source = None


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

__all__ = ['_ChannelPage']
