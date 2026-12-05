"""Squircle menu primitives shared by squircle_options.py."""
from __future__ import annotations

from PySide6.QtCore import Qt, QRectF, QPoint, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from squircle_ui import theme, squircle_path, _Panel, SquircleButton


class _Separator(QWidget):
    """Thin horizontal rule inside option panels."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(9)

    def paintEvent(self, _):
        t = theme.t
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y = self.height() / 2
        p.setPen(QPen(QColor(t.border), 1))
        p.drawLine(10, y, self.width() - 10, y)


class _MenuHeader(QWidget):
    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setFixedHeight(26)
        self._text = text

    def paintEvent(self, _):
        t = theme.t
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = self.font()
        f.setPointSizeF(max(8.0, f.pointSizeF() * 0.85))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(t.text_muted))
        p.drawText(QRectF(14, 0, self.width() - 28, self.height()),
                   Qt.AlignVCenter | Qt.AlignLeft, self._text.upper())


class SquircleContextMenu(QWidget):
    """Squircle-styled popup menu — same visual language as SquircleOptionsMenu
    but for arbitrary action lists (context menus, overflow menus).

    add_action(text, callback, shortcut="", enabled=True, danger=False,
               checkable=False, checked=False)
    add_header(text) / add_separator()
    popup(global_pos) — shows clamped inside the screen.
    """
    MARGIN = 16

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint
                         | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setMinimumWidth(200 + self.MARGIN * 2)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(*(self.MARGIN,) * 4)
        self.panel = _Panel(self)
        outer.addWidget(self.panel)
        self._lay = QVBoxLayout(self.panel)
        self._lay.setContentsMargins(6, 6, 6, 6)
        self._lay.setSpacing(2)

    def add_header(self, text: str):
        self._lay.addWidget(_MenuHeader(text, self.panel))

    def add_separator(self):
        self._lay.addWidget(_Separator(), 0, Qt.AlignCenter)

    def add_action(self, text: str, callback=None, shortcut: str = "",
                   enabled: bool = True, danger: bool = False,
                   checkable: bool = False, checked: bool = False):
        b = SquircleButton(text, "ghost", 10, self.panel)
        b.align_left = True
        b.setFixedHeight(34)
        b.setEnabled(enabled)
        b.setCheckable(checkable)
        b.setChecked(checked)
        if danger:
            b.danger = True
        if shortcut:
            b.setToolTip(shortcut)
        if callback is not None:
            b.clicked.connect(lambda _=False, fn=callback: (self.close(), fn()))
        self._lay.addWidget(b)
        return b

    def popup(self, global_pos: QPoint):
        self.adjustSize()
        m = self.MARGIN
        area = (QGuiApplication.screenAt(global_pos)
                or QApplication.primaryScreen()).availableGeometry()
        x = max(area.left() - m, min(global_pos.x() - m,
                                     area.right() - self.width() + m))
        y = global_pos.y() - m
        if y + self.height() - m > area.bottom():
            y = global_pos.y() - self.height() + m
        y = max(area.top() - m, y)
        self.move(x, y)
        self.show()
