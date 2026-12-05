"""Qt WebEngine navigation and JavaScript bridge helpers."""
from __future__ import annotations

import json
import os
from typing import Any
from PySide6.QtCore import QObject, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWidgets import QFileDialog

_FENCE = "`" * 10                                   # long fence so shell output can't close it
_DL_CONNECTED = False


def _dumps(o: Any) -> str:
    return json.dumps(o, default=str, ensure_ascii=False)


def _open_external(url: QUrl) -> None:
    if url.scheme() in ("http", "https", "mailto"):
        QDesktopServices.openUrl(url)


def _fence_safe(text: str) -> str:
    out, run = [], 0
    for ch in text:
        run = run + 1 if ch == "`" else 0
        out.append("`\u200b" if run >= 8 else ch)
        if run >= 8:
            run = 0
    return "".join(out)


class _Bridge(QObject):
    message = Signal(object)

    @Slot(str)
    def post(self, payload: str) -> None:
        try:
            msg = json.loads(payload)
            if isinstance(msg, dict):
                self.message.emit(msg)
        except Exception:
            pass


class _Catcher(QWebEnginePage):                       # target=_blank links land here and go to the OS browser
    def acceptNavigationRequest(self, url, nav_type, is_main):
        _open_external(url)
        return False


class _Page(QWebEnginePage):
    owner: "RichPage"

    def acceptNavigationRequest(self, url, nav_type, is_main):
        if not is_main:
            return True
        NT = QWebEnginePage.NavigationType
        if nav_type == NT.NavigationTypeLinkClicked:
            if url.scheme() == "tfcc-chat-action":
                self.owner.actionRequested.emit(
                    url.host(), url.path().lstrip("/"))
                return False
            _open_external(url)
            return False
        if nav_type in (NT.NavigationTypeFormSubmitted, NT.NavigationTypeBackForward):
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main)

    def createWindow(self, _type):
        return _Catcher(self.profile(), self)

    def javaScriptConsoleMessage(self, level, message, line, source):
        if os.environ.get("RICH_DEBUG"):
            print(f"[js:{level.name if hasattr(level, 'name') else level}] {message} ({source}:{line})")


def _on_download(dl) -> None:                          # one profile-wide handler; routes to the originating page
    page = dl.page()
    parent = getattr(page, "owner", None)
    name = dl.downloadFileName() or "download"
    path, _ = QFileDialog.getSaveFileName(parent, "Save", os.path.join(os.path.expanduser("~"), name))
    if not path:
        dl.cancel()
        return
    dl.setDownloadDirectory(os.path.dirname(path))
    dl.setDownloadFileName(os.path.basename(path))
    dl.accept()
