"""Viewer text-selection context menu actions."""
from __future__ import annotations

from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWidgets import QMenu

def _add_viewer_selection_actions(menu: QMenu, selected_text: str) -> QMenu | None:
    selected_text = selected_text.strip()
    if not selected_text:
        return None
    from components.shared.context_panel import SEARCH_URL, TRANSLATE_URL, look_up, open_url, speak
    from urllib.parse import quote

    menu.addSeparator()
    menu.addAction("Look Up", lambda: look_up(selected_text))
    menu.addAction("Read Aloud", lambda: speak(selected_text))
    services = QMenu("Services", menu)
    menu.addMenu(services)
    services.addAction(
        "Search the web",
        lambda: open_url(SEARCH_URL.format(q=quote(selected_text))),
    )
    services.addAction(
        "Translate…",
        lambda: open_url(TRANSLATE_URL.format(q=quote(selected_text))),
    )
    return services


def _add_viewer_core_actions(menu: QMenu, page: QWebEnginePage) -> None:
    menu.addAction(page.action(QWebEnginePage.WebAction.Copy))
    menu.addAction(page.action(QWebEnginePage.WebAction.SelectAll))
