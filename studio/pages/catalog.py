"""Studio transcript, citation, corpus, and automation pages."""
from ..common import *  # noqa: F403
from ..workers import *  # noqa: F403
from ..widgets import *  # noqa: F403

class _CitationPage(QWidget):
    """Citation Manager: pick documents, export citations in bulk."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        row = QHBoxLayout()
        row.addWidget(QLabel("Format:"))
        self.format_combo = _SquircleCombo(self.shell.ui)
        for fmt in list(citations.EXPORTS) + ["apa", "mla", "chicago"]:
            self.format_combo.addItem(fmt.upper(), fmt)
        row.addWidget(self.format_combo)
        self.select_all_btn = QPushButton("Select all")
        self.select_all_btn.clicked.connect(lambda: self._set_all(True))
        row.addWidget(self.select_all_btn)
        self.none_btn = QPushButton("None")
        self.none_btn.clicked.connect(lambda: self._set_all(False))
        row.addWidget(self.none_btn)
        row.addStretch(1)
        for text, slot in (("Copy", self._copy), ("Export…", self._export)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        layout.addLayout(row)

        self.list = _RoundedList()
        layout.addWidget(QLabel("Documents (check to include)"))
        layout.addWidget(self.list, 1)

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        lib = self.shell.library()
        self.list.clear()
        for r in lib.list():
            item = QListWidgetItem(f"{r['title'] or '(untitled)'}  —  {r['source_type']}")
            item.setData(Qt.ItemDataRole.UserRole, r["id"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.list.addItem(item)

    def _set_all(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def _selected(self) -> list[str]:
        return [str(self.list.item(i).data(Qt.ItemDataRole.UserRole))
                for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.CheckState.Checked]

    def _render(self) -> str:
        fmt = str(self.format_combo.currentData() or "apa")
        lib = self.shell.library()
        parts = []
        missing_total = 0
        for doc_id in self._selected():
            try:
                doc = lib.get(doc_id)
            except KeyError:
                continue
            if fmt in citations.EXPORTS:
                out = citations.export(doc, fmt)
                parts.append(out if isinstance(out, str) else json.dumps(out, ensure_ascii=False))
            else:
                text, missing = citations.format_citation(doc, fmt)
                missing_total += len(missing)
                parts.append(text + (f"  [missing: {', '.join(missing)}]" if missing else ""))
        return ("\n\n".join(parts) + "\n") if parts else ""

    def _copy(self) -> None:
        text = self._render()
        if not text:
            self.shell.set_status("Check at least one document", 3000)
            return
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setText(text)
        self.shell.set_status("Citations copied", 3000)

    def _export(self) -> None:
        text = self._render()
        if not text:
            self.shell.set_status("Check at least one document", 3000)
            return
        fmt = str(self.format_combo.currentData() or "apa")
        path, _ = QFileDialog.getSaveFileName(
            self, "Export citations", f"citations.{fmt}",
            "BibTeX (*.bib);;RIS (*.ris);;CSL-JSON (*.json);;Text (*.txt)")
        if not path:
            return
        Path(path).write_text(text, encoding="utf-8")
        self.shell.set_status(f"Exported {Path(path).name}", 4000)

class _CorpusPage(QWidget):
    """Corpus Lab: statistics, terms, KWIC and duplicates across the library."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        row = QHBoxLayout()
        row.addWidget(QLabel("KWIC term:"))
        self.kwic_edit = QLineEdit()
        self.kwic_edit.setPlaceholderText("keyword…")
        self.kwic_edit.returnPressed.connect(self._kwic)
        row.addWidget(self.kwic_edit, 1)
        for text, slot in (("Refresh", self.refresh), ("KWIC", self._kwic), ("Duplicates…", self._dupes)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        layout.addLayout(row)

        self.stats_label = QLabel("")
        self.stats_label.setObjectName("fieldHint")
        self.stats_label.setWordWrap(True)
        layout.addWidget(self.stats_label)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("Top terms"))
        self.terms_list = _RoundedList()
        ll.addWidget(self.terms_list, 1)
        split.addWidget(left)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(QLabel("KWIC results"))
        self.kwic_list = _RoundedList()
        rl.addWidget(self.kwic_list, 1)
        split.addWidget(right)
        split.setSizes([280, 560])
        layout.addWidget(split, 1)

    def on_show(self) -> None:
        self.refresh()

    def _docs(self):
        from tfcc.corpus_tools import tokens  # noqa: F401
        lib = self.shell.library()
        return [lib.get(r["id"]) for r in lib.list()]

    def refresh(self) -> None:
        from tfcc import corpus_tools
        docs = self._docs()
        stats = corpus_tools.corpus_stats(docs)
        self.stats_label.setText(
            f"{stats['documents']} docs · {stats['words']:,} words · "
            f"median {stats['median_words']} · {stats['unique_words']:,} unique words "
            f"(TTR {stats['type_token_ratio']}) · by type: "
            + ", ".join(f"{k} {v}" for k, v in stats["by_source_type"].items()))
        self.terms_list.clear()
        for term, count in corpus_tools.term_frequencies(docs, top=40):
            self.terms_list.addItem(f"{count:6d}  {term}")

    def _kwic(self) -> None:
        from tfcc import corpus_tools
        term = self.kwic_edit.text().strip()
        if not term:
            return
        rows = corpus_tools.kwic(self._docs(), term, width=50)
        self.kwic_list.clear()
        for r in rows[:100]:
            self.kwic_list.addItem(f"{r['title'][:24]}  …{r['left']} [{r['match']}] {r['right']}…")
        self.shell.set_status(f"{len(rows)} occurrence(s) of '{term}'", 4000)

    def _dupes(self) -> None:
        from tfcc import similarity
        docs = self._docs()
        pairs = similarity.near_duplicates(docs, threshold=0.6)
        dialog = QDialog(self)
        dialog.setWindowTitle("Near-duplicates")
        dialog.resize(640, 480)
        lay = QVBoxLayout(dialog)
        view = QPlainTextEdit(dialog)
        view.setReadOnly(True)
        titles = {d.id: d.title or d.id for d in docs}
        view.setPlainText("\n".join(
            f"{s:.2f}  {titles[a][:40]}  <->  {titles[b][:40]}" for a, b, s in pairs)
            or "No near-duplicates found")
        lay.addWidget(view)
        dialog.exec()

__all__ = ["_CitationPage", "_CorpusPage"]
