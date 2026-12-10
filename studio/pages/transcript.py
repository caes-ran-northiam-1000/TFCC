"""Studio transcript, citation, corpus, and automation pages."""
from ..common import *  # noqa: F403
from ..workers import *  # noqa: F403
from ..widgets import *  # noqa: F403

class _TranscriptPage(QWidget):
    """Transcript Studio: media-first view of one fetched document."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        self._doc: Document | None = None
        self._worker: _FetchWorker | None = None
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        # Row 1: Address bar
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Video/page URL:"))
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("YouTube or video URL…")
        self.url_edit.returnPressed.connect(self._fetch)
        row1.addWidget(self.url_edit, 1)
        self.fetch_btn = QPushButton("Fetch")
        self.fetch_btn.clicked.connect(self._fetch)
        row1.addWidget(self.fetch_btn)
        layout.addLayout(row1)

        # Row 2: Engine (Preset) selection
        row2 = QHBoxLayout()
        row2.setSpacing(shell.ui.s(8))
        row2.addWidget(QLabel("Engine (Preset):"))
        self.preset_combo = _SquircleCombo(shell.ui)
        from tfcc import session as tfcc_session
        for name in tfcc_session.preset_names():
            self.preset_combo.addItem(name, name)
        # Load saved preference or default to youtube-auto
        try:
            saved_preset = str(shell.prefs.get("tfcc.transcript_preset", "youtube-auto") or "youtube-auto")
            idx = self.preset_combo.findData(saved_preset)
            if idx >= 0:
                self.preset_combo.setCurrentIndex(idx)
            else:
                self.preset_combo.setCurrentText("youtube-auto")
        except Exception:
            self.preset_combo.setCurrentText("youtube-auto")
        row2.addWidget(self.preset_combo)

        self.apply_preset_btn = QPushButton("Apply")
        self.apply_preset_btn.setMaximumWidth(shell.ui.s(70))
        self.apply_preset_btn.clicked.connect(self._apply_preset)
        row2.addWidget(self.apply_preset_btn)
        row2.addStretch(1)
        layout.addLayout(row2)

        # Row 3: Citation style selection
        row3 = QHBoxLayout()
        row3.setSpacing(shell.ui.s(8))
        row3.addWidget(QLabel("Citation Style:"))
        from tfcc import citations
        self.citation_combo = _SquircleCombo(shell.ui)
        for style in citations.STYLES:
            self.citation_combo.addItem(style.upper(), style)
        # Load saved preference or default to apa
        try:
            saved_citation = str(shell.prefs.get("tfcc.transcript_citation", "apa") or "apa")
            idx = self.citation_combo.findData(saved_citation)
            if idx >= 0:
                self.citation_combo.setCurrentIndex(idx)
            else:
                self.citation_combo.setCurrentText("APA")
        except Exception:
            self.citation_combo.setCurrentText("APA")
        row3.addWidget(self.citation_combo)

        self.apply_citation_btn = QPushButton("Apply")
        self.apply_citation_btn.setMaximumWidth(shell.ui.s(70))
        self.apply_citation_btn.clicked.connect(self._apply_citation)
        row3.addWidget(self.apply_citation_btn)
        row3.addStretch(1)
        layout.addLayout(row3)

        self.meta_label = QLabel("")
        self.meta_label.setObjectName("fieldHint")
        self.meta_label.setWordWrap(True)
        layout.addWidget(self.meta_label)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("Chapters / sections"))
        self.chapters = _RoundedList()
        self.chapters.itemActivated.connect(self._open_chapter)
        self.chapters.itemDoubleClicked.connect(self._open_chapter)
        ll.addWidget(self.chapters, 1)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(QLabel("Speakers"))
        self.speakers = _RoundedList()
        rl.addWidget(self.speakers)
        rl.addWidget(QLabel("Timestamps"))
        self.timestamps = _RoundedList()
        self.timestamps.setMaximumHeight(self.shell.ui.s(140))
        rl.addWidget(self.timestamps, 1)
        acts = QHBoxLayout()
        for text, slot in (("Save to library", self._save), ("Polish…", self._polish),
                           ("Open document", self._open_doc), ("View Markdown", self._view_markdown)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            acts.addWidget(b)
        acts.addStretch(1)
        rl.addLayout(acts)
        split.addWidget(right)
        split.setSizes([300, 500])
        layout.addWidget(split, 1)

    def _apply_preset(self) -> None:
        preset = self.preset_combo.currentData()
        # Save as preference
        self.shell.prefs.set("tfcc.transcript_preset", preset)
        self.shell.set_status(f"Preset applied and saved: {preset}", 3000)
        # Visual feedback
        original_text = self.apply_preset_btn.text()
        self.apply_preset_btn.setText("✓ Applied")
        self.apply_preset_btn.setEnabled(False)
        QTimer.singleShot(2000, lambda: self._reset_apply_button(self.apply_preset_btn, original_text))

    def _apply_citation(self) -> None:
        style = self.citation_combo.currentData()
        # Save as preference
        self.shell.prefs.set("tfcc.transcript_citation", style)
        self.shell.set_status(f"Citation style applied and saved: {style}", 3000)
        # Visual feedback
        original_text = self.apply_citation_btn.text()
        self.apply_citation_btn.setText("✓ Applied")
        self.apply_citation_btn.setEnabled(False)
        QTimer.singleShot(2000, lambda: self._reset_apply_button(self.apply_citation_btn, original_text))

    def _reset_apply_button(self, button: QPushButton, original_text: str) -> None:
        button.setText(original_text)
        button.setEnabled(True)

    def _fetch(self) -> None:
        src = self.url_edit.text().strip()
        if not src or (self._worker and self._worker.isRunning()):
            return
        # Use saved preferences (set by Apply buttons) or current dropdown values
        preset = str(self.shell.prefs.get("tfcc.transcript_preset", self.preset_combo.currentData()) or self.preset_combo.currentData() or "youtube-auto")
        citation_style = str(self.shell.prefs.get("tfcc.transcript_citation", self.citation_combo.currentData()) or self.citation_combo.currentData() or "apa")
        self._worker = _FetchWorker(src, preset=preset, citation_style=citation_style)
        self._worker.done.connect(self._on_doc)
        self._worker.failed.connect(lambda m: self.shell.set_status(f"Fetch failed: {m}", 8000))
        self._worker.finished.connect(lambda: setattr(self, "_worker", None))
        self._worker.start()
        self.shell.set_status(f"Fetching {src} with preset '{preset}' and citation '{citation_style}'…")

    def _on_doc(self, doc: Document) -> None:
        from tfcc.pipeline import clean_document
        from tfcc import citations

        # Use the preset and citation style from the worker
        preset = self._worker.preset if self._worker else "youtube-auto"
        citation_style = self._worker.citation_style if self._worker else "apa"

        # Step 1: Run the engine (preset) to clean the document
        session.clean_in_place(doc, preset=preset)
        self.shell.set_status(f"Engine '{preset}' applied — adding citations…", 2000)

        # Step 2: Add citations to the document at the end
        try:
            citations.add_citations(doc, style=citation_style)
        except Exception:
            pass  # Citations may fail for some sources

        self._doc = doc

        # Generate complete markdown text
        from tfcc.pipeline import render_text_blocks
        markdown_text = render_text_blocks(doc.blocks, markdown=True)

        # Add frontmatter metadata
        frontmatter = f"""---
title: "{doc.title or 'Untitled'}"
source: "{doc.source_url}"
retrieved: "{doc.retrieved}"
licence: "{doc.licence}"
word_count: {doc.word_count}
reading_time: "{doc.reading_time} min"
preset: "{preset}"
citation_style: "{citation_style}"
---

{markdown_text}
"""

        # Store the complete markdown in doc.extra for access
        doc.extra["complete_markdown"] = frontmatter

        self.meta_label.setText(
            f"{doc.title or '(untitled)'} · {doc.source_type} · "
            f"{doc.word_count:,} words · preset: {preset} · citation: {citation_style.upper()}")
        self.chapters.clear()
        for b in doc.blocks:
            if b.kind == "heading":
                self.chapters.addItem(b.text)
        if self.chapters.count() == 0:
            item = QListWidgetItem("(no chapters)")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.chapters.addItem(item)
        # Speaker stats
        from collections import Counter
        counts = Counter(b.speaker for b in doc.blocks if b.speaker)
        self.speakers.clear()
        for name, n in counts.most_common():
            self.speakers.addItem(f"{name}  ({n} blocks)")
        if self.speakers.count() == 0:
            item = QListWidgetItem("(single voice)")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.speakers.addItem(item)
        # Timestamps
        self.timestamps.clear()
        timed = [b for b in doc.blocks if b.start is not None]
        for b in timed[:200]:
            s = int(b.start)
            label = f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}  {b.text[:60]}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, float(b.start))
            self.timestamps.addItem(item)
        self.shell.set_status(f"Complete: Engine '{preset}' ran, citations '{citation_style}' added", 5000)

    def _open_chapter(self, item: QListWidgetItem) -> None:
        if self._doc is None or not item.text() or item.text() == "(no chapters)":
            return
        url = self._doc.source_url or ""
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _save(self) -> None:
        if self._doc is None:
            return
        doc_id, is_new, flags = session.store_document(self._doc, self.shell.library())
        self.shell.set_status(f"{'Saved' if is_new else 'Already in library'}: {doc_id}", 5000)
        if flags:
            self.shell.set_status("Quality flags: " + "; ".join(flags[:2]), 8000)
        self.shell._refresh_all_pages()

    def _polish(self) -> None:
        if self._doc is None:
            return
        if getattr(self, "_polish_worker", None) is not None and self._polish_worker.isRunning():
            self.shell.set_status("Polish already running", 3000)
            return
        self.shell.library().add(self._doc)
        cfg = dict(self.shell._cfg)
        cfg.update({k: self.shell.prefs.get(f"tfcc.{k}", cfg.get(k))
                    for k in ("ollama_url", "ollama_model", "allow_remote_models", "polish_threshold")})
        self._polish_worker = _PolishWorker(self._doc, cfg)
        self._polish_worker.done.connect(self._on_polished)
        self._polish_worker.failed.connect(self._on_polish_failed)
        self._polish_worker.start()
        self.shell.set_status("Polishing with local model…", 5000)

    def _on_polished(self, doc: Document) -> None:
        self.shell.library().update(doc)
        self._doc = doc
        self.shell._load_note(doc.id)
        self.shell.show_page("Home")
        self.shell.set_status("Polished and saved to library", 5000)
        self.shell.notifications.send(
            "Polish complete", f"{doc.title or doc.id} was polished.", "success")

    def _on_polish_failed(self, message: str) -> None:
        self.shell.set_status(f"Polish failed: {message}", 8000)
        self.shell.notifications.send("Polish failed", message, "error")

    def _open_doc(self) -> None:
        if self._doc is None:
            return
        self.shell.library().add(self._doc)
        self.shell._open_document(self._doc.id)

    def _view_markdown(self) -> None:
        if self._doc is None:
            return
        markdown = self._doc.extra.get("complete_markdown", "")
        if not markdown:
            self.shell.set_status("No markdown available", 3000)
            return

        # Create a dialog to display the markdown
        from ..widgets import _RoundedDialog
        dialog = _RoundedDialog(self.shell, "Complete Markdown", shell=self.shell)
        dialog.setMinimumSize(self.shell.ui.s(800), self.shell.ui.s(600))

        layout = QVBoxLayout(dialog)
        text_edit = QTextEdit()
        text_edit.setPlainText(markdown)
        text_edit.setReadOnly(True)
        layout.addWidget(text_edit)

        # Add copy button
        btn_layout = QHBoxLayout()
        copy_btn = QPushButton("Copy to Clipboard")
        copy_btn.clicked.connect(lambda: self._copy_markdown(markdown))
        btn_layout.addWidget(copy_btn)
        btn_layout.addStretch(1)
        layout.addLayout(btn_layout)

        dialog.exec()

    def _copy_markdown(self, text: str) -> None:
        from PySide6.QtGui import QClipboard
        clipboard = QApplication.clipboard()
        clipboard.setText(text)
        self.shell.set_status("Markdown copied to clipboard", 3000)

__all__ = ["_TranscriptPage"]
