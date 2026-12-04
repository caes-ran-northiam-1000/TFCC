"""Helpers for migrating an existing QMainWindow into the shell."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMainWindow, QToolBar, QWidget, QWidgetAction

if TYPE_CHECKING:
    from .shell import AppShell


def adopt_main_window(shell: AppShell, old: QMainWindow) -> QWidget:
    """Move an old QMainWindow into the shell: returns its central widget
    (use it as the main page), keeps its shortcuts working and moves its
    toolbar items into the visible header action strip. Toolbar *widgets* (combos, spin boxes, ...) are moved into the
    header instead of being dropped, and checkable actions keep their state.

        shell_page = adopt_main_window(self, LegacyWindow())
    """
    central = old.takeCentralWidget()
    shell._adopted = old  # keep the old window (and its actions) alive
    for act in old.findChildren(QAction):
        if not act.shortcut().isEmpty():
            act.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            shell.addAction(act)
    for bar in old.findChildren(QToolBar):
        for act in bar.actions():
            if act.isSeparator():
                continue
            if isinstance(act, QWidgetAction):
                widget = bar.widgetForAction(act)
                if widget is not None:
                    shell.add_header_widget(widget)   # reparents out of the toolbar
                continue
            if act.text() or not act.icon().isNull():
                shell.add_header_action(act)
        bar.hide()
    old.menuBar().hide()
    return central
