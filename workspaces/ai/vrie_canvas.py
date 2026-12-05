"""RamaVRIECanvas — full VRIE engine surface for TFCC workspaces.

RichPage (QWebEngine) with QTextBrowser fallback; smooth begin/stream/end
rendering, auto-scroll, and a ``.browser`` handle for host scroll sync.
Bulletproof: the fallback browser is always kept in sync and the rich
surface disables itself permanently on any render error.
"""
from __future__ import annotations

from PySide6.QtCore import QTimer, Signal, QUrl
from PySide6.QtGui import QDesktopServices, QTextDocument
from PySide6.QtWidgets import QTextBrowser, QVBoxLayout, QWidget, QStackedWidget


class RamaVRIECanvas(QWidget):
    """Full VRIE engine surface: RichPage when WebEngine is available,
    QTextBrowser fallback otherwise. ``set_markdown(md)`` renders rich
    output; ``.browser`` exposes the fallback for scrollbar syncing."""
    actionRequested = Signal(str, str)

    def __init__(self, parent=None, engine_delay_ms: int = 400):
        super().__init__(parent)
        self.rich_page = None
        self._engine_started = False
        self._rich_broken = False
        self._fed_md = ""

        self._stack = QStackedWidget(self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._stack, 1)

        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(False)
        self.browser.anchorClicked.connect(self._handle_link)
        self.browser.setStyleSheet(
            "QTextBrowser { background: transparent; border: none; }")
        self._stack.addWidget(self.browser)

        QTimer.singleShot(engine_delay_ms, self._start_engine)

    # -- engine -------------------------------------------------------------
    def _start_engine(self):
        if self._engine_started:
            return
        self._engine_started = True
        try:
            from workspaces.viewer.rich_workspace import RichPage
            self.rich_page = RichPage()
            self.rich_page.actionRequested.connect(self.actionRequested.emit)
            self._stack.addWidget(self.rich_page)
            if self._fed_md:
                self.set_markdown(self._fed_md)
            else:
                self._stack.setCurrentWidget(self.browser)
        except Exception:  # noqa: BLE001
            self.rich_page = None

    def _handle_link(self, url: QUrl) -> None:
        if url.scheme() == "tfcc-chat-action":
            self.actionRequested.emit(url.host(), url.path().lstrip("/"))
        else:
            QDesktopServices.openUrl(url)

    # -- content ------------------------------------------------------------
    def set_markdown(self, md: str) -> None:
        self._fed_md = md or ""
        # always keep the fallback browser in sync — bulletproof rendering
        doc = QTextDocument()
        doc.setMarkdown(self._fed_md)
        self.browser.setHtml(doc.toHtml())
        bar = self.browser.verticalScrollBar()
        bar.setValue(bar.maximum())
        if self.rich_page is not None and not self._rich_broken:
            try:
                self.rich_page.clear()
                if self._fed_md.strip():
                    self.rich_page.begin()
                    self.rich_page.stream(self._fed_md)
                    self.rich_page.end()
                try:
                    self.rich_page.page().runJavaScript(
                        "window.scrollTo(0, document.body.scrollHeight)")
                except Exception:  # noqa: BLE001
                    pass
                self._stack.setCurrentWidget(self.rich_page)
                return
            except Exception:  # noqa: BLE001
                self._rich_broken = True
                try:
                    self._stack.removeWidget(self.rich_page)
                    self.rich_page.deleteLater()
                except Exception:  # noqa: BLE001
                    pass
                self.rich_page = None
        self._stack.setCurrentWidget(self.browser)

    def append_markdown(self, chunk: str) -> None:
        """Convenience: append to current markdown and re-render."""
        if chunk:
            self.set_markdown(self._fed_md + chunk)
