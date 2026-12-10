"""Studio workspace page implementations."""
from ..common import *  # noqa: F403
from ..workers import *  # noqa: F403
from ..widgets import *  # noqa: F403

class _LibraryPage(QWidget):
    """Search and browse the SQLite library."""

    open_requested = Signal(str)

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        row = QHBoxLayout()
        row.setSpacing(shell.ui.s(8))
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search the library…")
        self.search_edit.textChanged.connect(self._schedule_refresh)
        row.addWidget(self.search_edit, 1)
        self.collection_combo = _SquircleCombo(self.shell.ui)
        self.collection_combo.addItem("All documents", "")
        self.collection_combo.currentIndexChanged.connect(lambda _=0: self.refresh())
        row.addWidget(self.collection_combo)
        self.count_label = QLabel("")
        row.addWidget(self.count_label)
        layout.addLayout(row)

        # -- per-document organisation -----------------------------------------
        org = QHBoxLayout()
        org.setSpacing(shell.ui.s(8))
        org.addWidget(QLabel("Selected:"))
        self.tag_btn = QPushButton("Tag…")
        self.tag_btn.clicked.connect(self._tag_selected)
        org.addWidget(self.tag_btn)
        self.folder_btn = QPushButton("Add to folder…")
        self.folder_btn.clicked.connect(self._folder_selected)
        org.addWidget(self.folder_btn)
        self.review_btn = QPushButton("Review queue")
        self.review_btn.setToolTip("Documents not opened recently")
        self.review_btn.clicked.connect(self._show_review_queue)
        org.addWidget(self.review_btn)
        org.addStretch(1)
        layout.addLayout(org)

        self.list = _RoundedList()
        self.list.itemActivated.connect(self._open_item)
        self.list.itemDoubleClicked.connect(self._open_item)
        layout.addWidget(self.list, 1)

        # j/k move the selection like a file manager; Enter opens.
        self.list.viewport().installEventFilter(self)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(250)
        self._debounce.timeout.connect(self.refresh)

    def on_show(self) -> None:
        self._load_collections()
        self.refresh()

    def _schedule_refresh(self) -> None:
        self._debounce.start()

    def _load_collections(self) -> None:
        lib = self.shell.library()
        current = self.collection_combo.currentData()
        self.collection_combo.blockSignals(True)
        self.collection_combo.clear()
        self.collection_combo.addItem("All documents", "")
        for name in lib.collections():
            self.collection_combo.addItem(f"◈ {name}", name)
        idx = self.collection_combo.findData(current or "")
        self.collection_combo.setCurrentIndex(max(0, idx))
        self.collection_combo.blockSignals(False)

    def refresh(self) -> None:
        lib = self.shell.library()
        query = self.search_edit.text().strip()
        collection = self.collection_combo.currentData() or None
        if query:
            rows = lib.search(query, limit=100)
            for r in rows:
                r.setdefault("snippet", "")
        else:
            rows = lib.list(collection=collection)
        self.list.clear()
        if not rows:
            empty = QListWidgetItem("Library is empty — fetch or paste on the Studio page")
            empty.setFlags(empty.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.list.addItem(empty)
        for r in rows:
            title = r.get("title") or "(untitled)"
            meta = " · ".join(x for x in (
                r.get("source_type", ""),
                (r.get("published") or r.get("retrieved") or "")[:10],
            ) if x)
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, r["id"])
            if meta:
                item.setToolTip(meta + (f"\n{r['snippet']}" if r.get("snippet") else ""))
            elif r.get("snippet"):
                item.setToolTip(r["snippet"])
            self.list.addItem(item)
            item.setText("")
            eye = self.shell._doc_eye_widget(str(r["id"]), title)
            self.list.setItemWidget(item, eye)
            item.setSizeHint(QSize(-1, self.shell.ui.s(34)))
        n = self.list.count()
        self.count_label.setText(f"{n} document{'s' if n != 1 else ''}")

    def eventFilter(self, obj, event):
        if obj is self.list.viewport() and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            row = self.list.currentRow()
            count = self.list.count()
            if key == Qt.Key.Key_J and row < count - 1:
                self.list.setCurrentRow(row + 1)
                return True
            if key == Qt.Key.Key_K and row > 0:
                self.list.setCurrentRow(row - 1)
                return True
        return super().eventFilter(obj, event)

    def _selected_doc_id(self) -> str | None:
        item = self.list.currentItem()
        if item is None:
            return None
        doc_id = item.data(Qt.ItemDataRole.UserRole)
        return str(doc_id) if doc_id else None

    def _tag_selected(self) -> None:
        doc_id = self._selected_doc_id()
        if not doc_id:
            self.shell.set_status("Select a document first", 3000)
            return
        lib = self.shell.library()
        current = ", ".join(lib.tags_of(doc_id))
        text, ok = QInputDialog.getText(
            self, "Tags", "Tags (comma separated):", text=current)
        if not ok:
            return
        wanted = {t.strip() for t in text.split(",") if t.strip()}
        for tag in wanted - set(lib.tags_of(doc_id)):
            lib.tag(doc_id, tag)
        for tag in set(lib.tags_of(doc_id)) - wanted:
            lib.untag(doc_id, tag)
        self.shell.set_status(f"Tags: {', '.join(sorted(wanted)) or '(none)'}", 3000)
        self.refresh()

    def _folder_selected(self) -> None:
        doc_id = self._selected_doc_id()
        if not doc_id:
            self.shell.set_status("Select a document first", 3000)
            return
        lib = self.shell.library()
        existing = ", ".join(lib.collections())
        text, ok = QInputDialog.getText(
            self, "Add to folder",
            f"Folder name{f' (existing: {existing})' if existing else ''}:", text="")
        name = (text or "").strip()
        if not ok or not name:
            return
        lib.add_to_collection(name, doc_id)
        self._load_collections()
        self.shell.set_status(f"Added to folder '{name}'", 3000)
        self.shell._refresh_drawer()

    def _show_review_queue(self) -> None:
        lib = self.shell.library()
        rows = lib.review_queue(days=30, limit=50)
        if not rows:
            self.shell.set_status("Nothing due for review", 3000)
            return
        menu = _SquircleMenu(self)
        for r in rows:
            label = f"{r['title'] or r['id']}  ({r['last_read'] or 'never read'})"
            menu.addAction(label[:80], lambda i=str(r["id"]): self.open_requested.emit(i))
        menu.exec(self.review_btn.mapToGlobal(self.review_btn.rect().bottomLeft()))

    def _open_item(self, item: QListWidgetItem) -> None:
        doc_id = item.data(Qt.ItemDataRole.UserRole)
        if doc_id:
            self.open_requested.emit(str(doc_id))

__all__ = ["_LibraryPage"]
