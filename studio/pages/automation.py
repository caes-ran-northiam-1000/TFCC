"""Studio transcript, citation, corpus, and automation pages."""
from ..common import *  # noqa: F403
from ..workers import *  # noqa: F403
from ..widgets import *  # noqa: F403

class _AutomationPage(QWidget):
    """Automation Hub: watched folders and serve hooks."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        # -- watched folders -----------------------------------------------------
        layout.addWidget(QLabel("Watched folders (scanned on demand or via CLI `tfcc watch`):"))
        self.watches_list = _RoundedList()
        layout.addWidget(self.watches_list, 1)
        wrow = QHBoxLayout()
        add_w = QPushButton("Add folder…")
        add_w.clicked.connect(self._add_watch)
        wrow.addWidget(add_w)
        run_w = QPushButton("Scan now")
        run_w.clicked.connect(self._run_watch)
        wrow.addWidget(run_w)
        del_w = QPushButton("Remove")
        del_w.clicked.connect(self._remove_watch)
        wrow.addWidget(del_w)
        wrow.addStretch(1)
        layout.addLayout(wrow)

        # -- hooks -----------------------------------------------------------------
        layout.addWidget(QLabel("Serve hooks (~/.tfcc/config.toml):"))
        self.hooks_view = CodeBlock(language="text",
                                    max_height=int(self.shell.ui.s(140)))
        layout.addWidget(self.hooks_view)

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        from tfcc import automation
        lib = self.shell.library()
        self.watches_list.clear()
        for w in automation.list_watches(lib):
            self.watches_list.addItem(
                f"{w['folder']}  —  preset {w.get('preset', 'default')}"
                + (f", tag {w['tag']}" if w.get("tag") else ""))
        if self.watches_list.count() == 0:
            item = QListWidgetItem("(none — add a folder to auto-clean new files)")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.watches_list.addItem(item)
        hooks = automation.list_hooks()
        self.hooks_view.set_code(
            "\n".join(f"tag={h.get('tag')}  →  {h.get('command')}" for h in hooks)
            or "(none configured)")

    def _selected_watch(self) -> str | None:
        item = self.watches_list.currentItem()
        if item is None:
            return None
        text = item.text()
        return text.split("  —")[0].strip() if "  —" in text else None

    def _add_watch(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Folder to watch")
        if not folder:
            return
        from tfcc import automation
        automation.add_watch(self.shell.library(), folder)
        self.refresh()
        self.shell.set_status(f"Watching {folder}", 4000)

    def _run_watch(self) -> None:
        folder = self._selected_watch()
        if not folder:
            self.shell.set_status("Select a watched folder", 3000)
            return
        from tfcc import automation
        report = automation.run_watch(self.shell.library(), folder)
        self.shell.notifications.send(
            "Watch scan", f"+{report['added']} new, {report['failed']} failed.",
            "error" if report["failed"] else "success")
        self.shell._refresh_all_pages()

    def _remove_watch(self) -> None:
        folder = self._selected_watch()
        if not folder:
            return
        from tfcc import automation
        automation.remove_watch(self.shell.library(), folder)
        self.refresh()

__all__ = ["_AutomationPage"]
