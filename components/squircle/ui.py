# squircle_ui.py  (PySide6)
from __future__ import annotations
import math
from dataclasses import dataclass, replace

from PySide6.QtCore import Qt, QObject, Signal, QRectF, QPointF, QSize, QPoint
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QFontMetrics
from PySide6.QtWidgets import (
    QAbstractButton, QWidget, QVBoxLayout, QGraphicsDropShadowEffect,
    QApplication, QHBoxLayout, QSizePolicy,
)


# ───────────────────────── Theme ─────────────────────────
# Uniform design language: delegate to squircle_select's ThemeManager so
# every squircle widget (dropdowns, options menus, buttons) shares one theme.
@dataclass(frozen=True)
class Tokens:
    bg: str
    panel: str
    border: str
    text: str
    text_muted: str
    accent: str
    accent_text: str
    hover: str
    pressed: str
    shadow: str


def _ss_theme():
    from . import select as squircle_select
    return squircle_select.ThemeManager.instance()


def _tokens(st) -> Tokens:
    def hx(c) -> str:
        return c.name()
    return Tokens(
        bg=hx(st.window), panel=hx(st.surface), border=hx(st.border),
        text=hx(st.text), text_muted=hx(st.muted), accent=hx(st.accent),
        accent_text="#ffffff" if st.name == "light" else "#10111a",
        hover=hx(st.hover), pressed=hx(st.field),
        shadow=f"#{st.shadow:02x}000000")


class ThemeManager(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        _ss_theme().changed.connect(self.changed)

    @property
    def t(self) -> Tokens:
        return _tokens(_ss_theme().theme)

    @property
    def name(self) -> str:
        return _ss_theme().theme.name

    def set_theme(self, name: str, overrides: dict | None = None):
        _ss_theme().set_mode(name)

    def toggle(self):
        _ss_theme().set_mode("light" if self.name == "dark" else "dark")


theme = ThemeManager()


# ───────────────────────── Squircle geometry ─────────────────────────
def squircle_path(rect: QRectF, radius: float, n: float = 4.0, steps: int = 14) -> QPainterPath:
    """Rounded rect whose corners are superellipse arcs (|x|^n + |y|^n = r^n).
    n=2 is a normal circular corner; 4-5 gives the 'squircle' look."""
    r = max(0.0, min(radius, rect.width() / 2, rect.height() / 2))
    L, T, R, B = rect.left(), rect.top(), rect.right(), rect.bottom()
    e = 2.0 / n

    def arc(cx, cy, sx, sy, t0, t1):
        pts = []
        for i in range(steps + 1):
            t = t0 + (t1 - t0) * i / steps
            c = abs(math.cos(t)) ** e
            s = abs(math.sin(t)) ** e
            pts.append(QPointF(cx + sx * r * c, cy + sy * r * s))
        return pts

    h = math.pi / 2
    pts = (
        arc(R - r, T + r, +1, -1, h, 0)    # top-right
        + arc(R - r, B - r, +1, +1, 0, h)  # bottom-right
        + arc(L + r, B - r, -1, +1, h, 0)  # bottom-left
        + arc(L + r, T + r, -1, -1, 0, h)  # top-left
    )
    p = QPainterPath(pts[0])
    for pt in pts[1:]:
        p.lineTo(pt)
    p.closeSubpath()
    return p


def _mix(a: QColor, b: QColor, f: float) -> QColor:
    return QColor(
        int(a.red() + (b.red() - a.red()) * f),
        int(a.green() + (b.green() - a.green()) * f),
        int(a.blue() + (b.blue() - a.blue()) * f),
        int(a.alpha() + (b.alpha() - a.alpha()) * f),
    )


# ───────────────────────── Squircle button ─────────────────────────
class SquircleButton(QAbstractButton):
    """Theme-aware squircle button. variant: 'ghost' | 'filled' | 'outline'.
    Set `align_left=True` and `show_check=True` for use as a menu option."""

    def __init__(self, text="", variant="ghost", radius=12, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.variant = variant
        self.radius = radius
        self.align_left = False
        self.show_check = False
        self.setCursor(Qt.PointingHandCursor)
        self.setCheckable(False)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setMinimumHeight(36)
        self.setAttribute(Qt.WA_Hover, True)
        theme.changed.connect(self.update)

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        return QSize(fm.horizontalAdvance(self.text()) + 40, 38)

    def paintEvent(self, _):
        t = theme.t
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = squircle_path(rect, self.radius)

        hovered, down = self.underMouse(), self.isDown()
        selected = self.isChecked()
        enabled = self.isEnabled()

        if self.variant == "filled" or selected:
            base = QColor(t.accent)
            fill = _mix(base, QColor("#000000"), 0.18) if down else \
                   _mix(base, QColor("#FFFFFF"), 0.12) if hovered else base
            fg, border = QColor(t.accent_text), QColor(0, 0, 0, 0)
            if selected and self.variant != "filled":
                # soft accent tint for selected options
                fill = _mix(QColor(t.panel), QColor(t.accent), 0.22 if not down else 0.32)
                fg = QColor(t.accent)
        else:
            fill = QColor(t.pressed) if down else QColor(t.hover) if hovered else QColor(0, 0, 0, 0)
            fg = QColor(t.text)
            border = QColor(t.border) if self.variant == "outline" else QColor(0, 0, 0, 0)

        if not enabled:
            fg = QColor(t.text_muted)
            fill.setAlpha(fill.alpha() // 2)
        elif getattr(self, "danger", False):
            fg = QColor("#e5484d")

        p.setPen(QPen(border, 1) if border.alpha() else Qt.NoPen)
        p.setBrush(fill)
        p.drawPath(path)

        # label
        pad = 14
        text_rect = QRectF(self.rect()).adjusted(pad, 0, -pad - (18 if self.show_check else 0), 0)
        p.setPen(fg)
        p.setFont(self.font())
        flags = (Qt.AlignVCenter | (Qt.AlignLeft if self.align_left else Qt.AlignHCenter))
        text = QFontMetrics(self.font()).elidedText(self.text(), Qt.ElideRight, int(text_rect.width()))
        p.drawText(text_rect, flags, text)

        # check mark
        if self.show_check and selected:
            cx, cy = self.width() - pad - 5, self.height() / 2
            pen = QPen(fg, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            p.setPen(pen)
            p.drawPolyline([QPointF(cx - 5, cy), QPointF(cx - 1.5, cy + 3.5), QPointF(cx + 5, cy - 4)])

    def enterEvent(self, e):
        self.update(); super().enterEvent(e)

    def leaveEvent(self, e):
        self.update(); super().leaveEvent(e)


# ───────────────────────── Popup panel ─────────────────────────
class _Panel(QWidget):
    """Squircle panel surface with soft shadow."""
    RADIUS = 18

    def __init__(self, parent=None):
        super().__init__(parent)
        self._fx = QGraphicsDropShadowEffect(self)
        self._fx.setBlurRadius(28)
        self._fx.setOffset(0, 8)
        self.setGraphicsEffect(self._fx)
        self._apply_shadow()
        theme.changed.connect(self._apply_shadow)
        theme.changed.connect(self.update)

    def _apply_shadow(self):
        self._fx.setColor(QColor(theme.t.shadow))

    def paintEvent(self, _):
        t = theme.t
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        path = squircle_path(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.RADIUS)
        p.setPen(QPen(QColor(t.border), 1))
        p.setBrush(QColor(t.panel))
        p.drawPath(path)


class SquirclePopup(QWidget):
    """Frameless translucent popup holding the option list."""
    optionChosen = Signal(int)

    MARGIN = 16  # room for the shadow

    def __init__(self, options: list[str], current: int, min_width: int, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(*(self.MARGIN,) * 4)
        self.panel = _Panel(self)
        outer.addWidget(self.panel)

        lay = QVBoxLayout(self.panel)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)

        self.buttons: list[SquircleButton] = []
        for i, text in enumerate(options):
            b = SquircleButton(text, variant="ghost", radius=12)
            b.align_left = True
            b.show_check = True
            b.setCheckable(True)
            b.setChecked(i == current)
            b.clicked.connect(lambda _=False, idx=i: self._choose(idx))
            lay.addWidget(b)
            self.buttons.append(b)

        self.setMinimumWidth(min_width + self.MARGIN * 2)

    def _choose(self, idx: int):
        self.optionChosen.emit(idx)
        self.close()


# ───────────────────────── Dropdown ─────────────────────────
class SquircleDropdown(QAbstractButton):
    currentIndexChanged = Signal(int)
    currentTextChanged = Signal(str)

    def __init__(self, options: list[str] | None = None, placeholder="Select…", parent=None):
        super().__init__(parent)
        self._options: list[str] = list(options or [])
        self._index = -1
        self._placeholder = placeholder
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(40)
        self.setMinimumWidth(180)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_Hover, True)
        self.clicked.connect(self.open_menu)
        theme.changed.connect(self.update)
        if self._options:
            self._index = 0

    # API
    def setOptions(self, options: list[str]):
        self._options = list(options)
        self._index = 0 if options else -1
        self.update()

    def currentIndex(self) -> int:
        return self._index

    def currentText(self) -> str:
        return self._options[self._index] if 0 <= self._index < len(self._options) else ""

    def setCurrentIndex(self, i: int):
        if i == self._index or not (0 <= i < len(self._options)):
            return
        self._index = i
        self.update()
        self.currentIndexChanged.emit(i)
        self.currentTextChanged.emit(self.currentText())

    def sizeHint(self) -> QSize:
        return QSize(220, 40)

    # popup
    def open_menu(self):
        if not self._options:
            return
        pop = SquirclePopup(self._options, self._index, self.width())
        pop.optionChosen.connect(self.setCurrentIndex)
        pop.adjustSize()
        origin = self.mapToGlobal(QPoint(0, self.height()))
        pop.move(origin.x() - pop.MARGIN, origin.y() - pop.MARGIN + 4)
        pop.show()

    # paint
    def paintEvent(self, _):
        t = theme.t
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = squircle_path(rect, 14)

        fill = QColor(t.pressed) if self.isDown() else QColor(t.hover) if self.underMouse() else QColor(t.panel)
        p.setPen(QPen(QColor(t.border), 1))
        p.setBrush(fill)
        p.drawPath(path)

        txt = self.currentText() or self._placeholder
        p.setPen(QColor(t.text if self.currentText() else t.text_muted))
        p.setFont(self.font())
        p.drawText(QRectF(self.rect()).adjusted(16, 0, -40, 0), Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetrics(self.font()).elidedText(txt, Qt.ElideRight, self.width() - 56))

        # chevron
        cx, cy = self.width() - 22, self.height() / 2
        p.setPen(QPen(QColor(t.text_muted), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(cx - 4.5, cy - 2), QPointF(cx, cy + 2.5), QPointF(cx + 4.5, cy - 2)])

    def enterEvent(self, e):
        self.update(); super().enterEvent(e)

    def leaveEvent(self, e):
        self.update(); super().leaveEvent(e)
