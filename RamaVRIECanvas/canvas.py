"""RamaVRIECanvas — full VRIE engine surface for TFCC workspaces.

RichPage (QWebEngine) with QTextBrowser fallback; smooth begin/stream/end
rendering, auto-scroll, and a ``.browser`` handle for host scroll sync.
Bulletproof: the fallback browser is kept in sync (throttled) and the rich
surface disables itself permanently on any render error.

v2: ``set_markdown`` / ``append_markdown`` are *incremental*. Growing text is
sent to the page as a delta into the same message (O(chunk), no clear, no
flicker, the reader's scroll position is respected); only a real replacement
restarts the message. The expensive QTextDocument conversion of the fallback
runs on a throttle instead of on every call.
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

    def __init__(self, parent=None, engine_delay_ms: int = 400, idle_end_ms: int = 450,
                 fallback_ms: int = 100, fallback_idle_ms: int = 1500):
        super().__init__(parent)
        self.rich_page = None
        self._engine_started = False
        self._rich_broken = False
        self._rich_ready = False
        self._fed_md = ""
        self._sent_len = 0            # how much of _fed_md the rich page already has
        self._msg_id = None
        self._stream_open = False
        self._fb_dirty = False
        self._fb_ms, self._fb_idle_ms = fallback_ms, fallback_idle_ms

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

        # no new chunk for idle_end_ms  ->  the message is finished (final render, action row, fallback sync)
        self._idle = QTimer(self)
        self._idle.setSingleShot(True)
        self._idle.setInterval(idle_end_ms)
        self._idle.timeout.connect(self.finish)
        self._fb = QTimer(self)
        self._fb.setSingleShot(True)
        self._fb.timeout.connect(self._sync_fallback)

        QTimer.singleShot(engine_delay_ms, self._start_engine)

    # -- engine -------------------------------------------------------------
    def _rich_ok(self) -> bool:
        return self.rich_page is not None and not self._rich_broken

    def _start_engine(self):
        if self._engine_started:
            return
        self._engine_started = True
        try:
            from .rich_workspace import RichPage
            self.rich_page = RichPage()
            self.rich_page.actionRequested.connect(self.actionRequested.emit)
            self.rich_page.ready.connect(self._on_rich_ready)
            self._stack.addWidget(self.rich_page)
            if self._fed_md:                         # text arrived before the engine was up: replay it once
                self._restart(self._fed_md)
            self._stack.setCurrentWidget(self.browser)   # stay on the fallback until the page has actually loaded
        except Exception:  # noqa: BLE001
            self._break_rich()

    def _on_rich_ready(self) -> None:
        self._rich_ready = True
        if self._sent_len:
            self._stack.setCurrentWidget(self.rich_page)

    def _handle_link(self, url: QUrl) -> None:
        if url.scheme() == "tfcc-chat-action":
            self.actionRequested.emit(url.host(), url.path().lstrip("/"))
        else:
            QDesktopServices.openUrl(url)

    # -- fallback browser ---------------------------------------------------
    def _schedule_fallback(self) -> None:
        self._fb_dirty = True
        if not self._fb.isActive():
            # while the rich page is healthy the fallback only needs to be roughly warm
            self._fb.start(self._fb_idle_ms if (self._rich_ok() and self._rich_ready) else self._fb_ms)

    def _sync_fallback(self) -> None:
        if not self._fb_dirty:
            return
        self._fb_dirty = False
        doc = QTextDocument()
        doc.setMarkdown(self._fed_md)
        self.browser.setHtml(doc.toHtml())
        bar = self.browser.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _break_rich(self) -> None:
        self._rich_broken = True
        self._stream_open = False
        self._sent_len = 0
        self._idle.stop()
        if self.rich_page is not None:
            try:
                self._stack.removeWidget(self.rich_page)
                self.rich_page.deleteLater()
            except Exception:  # noqa: BLE001
                pass
        self.rich_page = None
        self._fb_dirty = True
        self._sync_fallback()
        self._stack.setCurrentWidget(self.browser)

    # -- rich stream plumbing ---------------------------------------------------
    def _restart(self, md: str) -> None:
        """Replace everything: new message, full text."""
        rp = self.rich_page
        rp.clear()
        self._msg_id, self._stream_open, self._sent_len = None, False, 0
        if md.strip():
            self._msg_id = rp.begin()
            self._stream_open = True
            rp.stream(md)
            self._sent_len = len(md)
            rp.scroll_to_bottom()

    def _send_delta(self, delta: str) -> None:
        rp = self.rich_page
        if not self._stream_open:
            if self._msg_id:
                rp.resume(self._msg_id)              # more text for a message that already ended
            else:
                self._msg_id = rp.begin()
            self._stream_open = True
        rp.stream(delta)
        self._sent_len += len(delta)

    def _after_push(self) -> None:
        if self._sent_len:
            self._idle.start()
            if self._rich_ready:
                self._stack.setCurrentWidget(self.rich_page)

    def finish(self) -> None:
        """Close the current stream now (also called automatically after ``idle_end_ms`` without new text)."""
        self._idle.stop()
        if self._stream_open and self._rich_ok():
            try:
                self.rich_page.end()
            except Exception:  # noqa: BLE001
                self._break_rich()
                return
        self._stream_open = False
        self._sync_fallback()

    # -- content ------------------------------------------------------------
    def set_markdown(self, md: str) -> None:
        old, md = self._fed_md, md or ""
        self._fed_md = md
        self._schedule_fallback()
        if not self._rich_ok():
            self._stack.setCurrentWidget(self.browser)
            return
        try:
            if self._sent_len and self._sent_len == len(old) and md.startswith(old):
                if len(md) > len(old):               # pure growth -> stream only the delta
                    self._send_delta(md[len(old):])
            elif md or old:
                self._restart(md)
            self._after_push()
        except Exception:  # noqa: BLE001
            self._break_rich()

    def append_markdown(self, chunk: str) -> None:
        """Append to the current markdown. Incremental: only ``chunk`` is sent to the page."""
        if not chunk:
            return
        self._fed_md += chunk
        self._schedule_fallback()
        if not self._rich_ok():
            self._stack.setCurrentWidget(self.browser)
            return
        try:
            if self._sent_len:
                self._send_delta(chunk)
            else:
                self._restart(self._fed_md)
            self._after_push()
        except Exception:  # noqa: BLE001
            self._break_rich()

    def set_reveal(self, **kw) -> None:
        """Forwarded to RichPage.set_reveal (min_cps, tau_ms, word_snap, fade)."""
        if self._rich_ok():
            self.rich_page.set_reveal(**kw)
