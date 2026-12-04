"""Temporary demo components — ported UI widgets pending framework integration.

Everything here was imported from standalone prototype files (hover.py,
squircle.py, selection_panel.py, dropdown.py, side_panel.py,
loading_overlay.py, app_window.py, mac_window.py) and adapted to UIStyle.
These are candidates for promotion into rama_shell_v4 proper; keep them
isolated until we decide what becomes framework vs demo-only.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import (
    QEvent, QPointF, QRectF, Qt, QTimer, QVariantAnimation, QEasingCurve, Signal,
)
from PySide6.QtGui import (
    QColor, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QToolButton, QVBoxLayout, QWidget,
)

def _page() -> tuple[QWidget, QVBoxLayout]:
    w = QWidget()
    lay = QVBoxLayout(w)
    m = 28
    lay.setContentsMargins(m, m, m, m)
    lay.setSpacing(14)
    return w, lay


def _heading(ui, text: str, size: int = 22, color: str = "text") -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(
        f"font-size: {ui.s(size)}px; font-weight: 700; color: {ui.colors[color]};"
    )
    return label


def _caption(ui, text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(f"font-size: {ui.s(12)}px; color: {ui.colors['muted']};")
    label.setWordWrap(True)
    return label


def _section_title(ui, text: str) -> QLabel:
    label = QLabel(text.upper())
    label.setStyleSheet(
        f"font-size: {ui.s(11)}px; font-weight: 600; letter-spacing: 1px;"
        f" color: {ui.colors['muted']};"
    )
    return label


def _hrow(*widgets: QWidget, spacing: int = 10) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(spacing)
    for w in widgets:
        row.addWidget(w)
    row.addStretch(1)
    return row


def _vrow(*widgets: QWidget, spacing: int = 8) -> QVBoxLayout:
    col = QVBoxLayout()
    col.setSpacing(spacing)
    for w in widgets:
        col.addWidget(w)
    return col


def _card_shell(ui, title: str) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("demoCard")
    frame.setStyleSheet(
        f"QFrame#demoCard {{ background: {ui.colors['card']};"
        f" border: 1px solid {ui.colors['border']}; border-radius: {ui.s(10)}px; }}"
    )
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(ui.s(16), ui.s(14), ui.s(16), ui.s(16))
    lay.setSpacing(ui.s(10))
    lay.addWidget(_section_title(ui, title))
    return frame, lay





class _HoverFrame(QFrame):
    """Port of hover.py: soft theme-aware hover/press surface for any content."""
    clicked = Signal()

    def __init__(self, ui, parent=None, *, radius=10, duration=120, clickable=True):
        super().__init__(parent)
        self.ui = ui
        self._radius, self._clickable = radius, clickable
        self._pressed = False
        self._level = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(ui.ms("hover_ms") or duration)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        ui.watch(self, self.update)

    def _animate_to(self, target):
        self._anim.stop()
        self._anim.setStartValue(self._level)
        self._anim.setEndValue(target)
        self._anim.start()

    def _on_anim(self, v):
        self._level = float(v)
        self.update()

    def enterEvent(self, e):
        self._animate_to(1.0); super().enterEvent(e)

    def leaveEvent(self, e):
        self._pressed = False
        self._animate_to(0.0); super().leaveEvent(e)

    def mousePressEvent(self, e):
        if self._clickable and e.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self.update()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if self._pressed and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        if self._level > 0.001 or self._pressed:
            base = QColor(self.ui.colors["hover"])
            base.setAlphaF(base.alphaF() * (1.6 if self._pressed else self._level))
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(base)
            p.drawRoundedRect(QRectF(self.rect()), self._radius, self._radius)
            p.end()
        super().paintEvent(e)



def _squircle_path(rect: QRectF, radius: float, smoothing: float = 0.6) -> QPainterPath:
    """Rounded rect with Apple-style continuous corners (from squircle.py)."""
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    p = min(radius * (1.0 + smoothing), min(w, h) / 2.0)
    k = 0.35 * p
    path = QPainterPath()
    path.moveTo(x + p, y)
    path.lineTo(x + w - p, y)
    path.cubicTo(x + w - k, y, x + w, y + k, x + w, y + p)
    path.lineTo(x + w, y + h - p)
    path.cubicTo(x + w, y + h - k, x + w - k, y + h, x + w - p, y + h)
    path.lineTo(x + p, y + h)
    path.cubicTo(x + k, y + h, x, y + h - k, x, y + h - p)
    path.lineTo(x, y + p)
    path.cubicTo(x, y + k, x + k, y, x + p, y)
    path.closeSubpath()
    return path


class _SquircleFrame(QFrame):
    """Squircle container/selection box (from squircle.py), theme-driven."""
    toggled = Signal(bool)

    def __init__(self, ui, parent=None, *, radius=14, smoothing=0.6,
                 accent=True, selectable=False):
        super().__init__(parent)
        self.ui = ui
        self._radius, self._smooth = radius, smoothing
        self._accent, self._selectable = accent, selectable
        self._selected = False
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        if selectable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        ui.watch(self, self.update)

    def is_selected(self):
        return self._selected

    def set_selected(self, on: bool) -> None:
        if on != self._selected:
            self._selected = on
            self.update()
            self.toggled.emit(on)

    def mousePressEvent(self, e):
        if self._selectable and e.button() == Qt.MouseButton.LeftButton:
            self.set_selected(not self._selected)
        super().mousePressEvent(e)

    def paintEvent(self, e):
        if self._selected:
            base = QColor(self.ui.colors["accent" if self._accent else "hover"])
            fill = QColor(base)
            fill.setAlpha(46 if self._accent else base.alpha())
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            path = _squircle_path(r, self._radius, self._smooth)
            p.fillPath(path, fill)
            if self._accent:
                p.setPen(QPen(base, 1.0))
                p.drawPath(path)
            p.end()
        super().paintEvent(e)


class _SquircleHoverFrame(QFrame):
    """HoverFrame variant painted as a squircle (from hover (1).py)."""
    clicked = Signal()

    def __init__(self, ui, parent=None, *, radius=14, duration=120, clickable=True):
        super().__init__(parent)
        self.ui = ui
        self._radius, self._clickable = radius, clickable
        self._pressed = False
        self._level = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(duration)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        ui.watch(self, self.update)

    def _animate_to(self, target):
        self._anim.stop()
        self._anim.setStartValue(self._level)
        self._anim.setEndValue(target)
        self._anim.start()

    def _on_anim(self, v):
        self._level = float(v)
        self.update()

    def enterEvent(self, e):
        self._animate_to(1.0); super().enterEvent(e)

    def leaveEvent(self, e):
        self._pressed = False
        self._animate_to(0.0); super().leaveEvent(e)

    def mousePressEvent(self, e):
        if self._clickable and e.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self.update()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if self._pressed and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        if self._level > 0.001 or self._pressed:
            base = QColor(self.ui.colors["hover"])
            base.setAlphaF(base.alphaF() * (1.6 if self._pressed else self._level))
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(base)
            p.drawPath(_squircle_path(QRectF(self.rect()), self._radius))
            p.end()
        super().paintEvent(e)



@dataclass
class _PanelItem:
    value: str
    title: str
    subtitle: str = ""
    icon: str | None = None


class _SelRow(QFrame):
    """One selectable row inside _SelectionPanel (from selection_panel.py)."""
    clicked = Signal(str)

    def __init__(self, item, ui, radius, parent=None):
        super().__init__(parent)
        self.item, self.ui, self._radius = item, ui, radius
        self._squircle_shape = None
        self._hover = self._selected = False
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(48)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 6, 12, 6)
        lay.setSpacing(12)
        self._glyph = QLabel()
        self._glyph.setFixedWidth(22)
        self._title = QLabel(item.title)
        self._sub = QLabel(item.subtitle)
        self._sub.setVisible(bool(item.subtitle))
        if item.icon:
            from ._composer.icons import pixmap
            lay.addWidget(self._glyph)
            self._glyph.setPixmap(pixmap(item.icon, ui.colors["muted"], 20))
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(self._title)
        col.addWidget(self._sub)
        lay.addLayout(col, 1)
        self._apply_theme()
        ui.watch(self, self._apply_theme)

    def _apply_theme(self):
        c, s = self.ui.colors, self.ui.s
        self._title.setStyleSheet(f"color:{c['text']};font-size:{s(13)}px;background:transparent;")
        self._sub.setStyleSheet(f"color:{c['muted']};font-size:{s(11)}px;background:transparent;")
        self.update()

    def set_selected(self, on):
        self._selected = on
        self.update()

    def enterEvent(self, e):
        self._hover = True; self.update()

    def leaveEvent(self, e):
        self._hover = False; self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit(self.item.value)
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        c = self.ui.colors
        if self._selected:
            col = QColor(c["accent"]); col.setAlpha(46)
        elif self._hover:
            col = QColor(c["hover"])
        else:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        shape = getattr(self, "_squircle_shape", None)
        if shape:
            p.drawPath(shape(r))
        else:
            p.drawRoundedRect(r, self._radius, self._radius)


class _SelectionPanel(QWidget):
    """Rounded panel of selectable rows with keyboard nav (from selection_panel.py)."""
    chosen = Signal(str)
    currentChanged = Signal(str)

    def __init__(self, ui, parent=None, *, radius=22, row_radius=14):
        super().__init__(parent)
        self.ui = ui
        self._radius, self._row_radius = radius, row_radius
        self._rows = []
        self._index = -1
        self._squircle = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(8, 8, 8, 8)
        self._lay.setSpacing(2)
        self.setStyleSheet("background: transparent;")
        ui.watch(self, self._apply_panel_theme)

    def _apply_panel_theme(self):
        self.update()

    def paintEvent(self, e):
        c = self.ui.colors
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._squircle:
            path = _squircle_path(r, self.ui.s(self._radius))
        else:
            path = QPainterPath()
            path.addRoundedRect(r, self.ui.s(self._radius), self.ui.s(self._radius))
        p.fillPath(path, QColor(c["card"]))
        p.setPen(QPen(QColor(c["border"]), 1))
        p.drawPath(path)

    def set_items(self, items, current=None):
        for r in self._rows:
            self._lay.removeWidget(r)
            r.deleteLater()
        self._rows = []
        for it in items:
            row = _SelRow(it, self.ui, self.ui.s(self._row_radius))
            if self._squircle:
                row._squircle_shape = lambda rr, rad=self._row_radius: _squircle_path(rr, rad)
            row.clicked.connect(self._pick)
            self._lay.addWidget(row)
            self._rows.append(row)
        vals = [it.value for it in items]
        self._select(vals.index(current) if current in vals else (0 if items else -1))

    def current(self):
        return self._rows[self._index].item.value if self._index >= 0 else None

    def set_current(self, value):
        for i, r in enumerate(self._rows):
            if r.item.value == value:
                self._select(i)

    def _select(self, index):
        if not self._rows:
            self._index = -1
            return
        self._index = index % len(self._rows)
        for i, r in enumerate(self._rows):
            r.set_selected(i == self._index)
        self.currentChanged.emit(self._rows[self._index].item.value)

    def _pick(self, value):
        self.set_current(value)
        self.chosen.emit(value)

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Down:
            self._select(self._index + 1)
        elif k == Qt.Key.Key_Up:
            self._select(self._index - 1)
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if self.current() is not None:
                self.chosen.emit(self.current())
        else:
            super().keyPressEvent(e)



class _Grip(QWidget):
    """Thin drag strip on the panel's left edge (from side_panel.py)."""
    dragged = Signal(int)

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedWidth(8)
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self._x = None

    def mousePressEvent(self, e):
        self._x = int(e.globalPosition().x())

    def mouseMoveEvent(self, e):
        if self._x is not None:
            x = int(e.globalPosition().x())
            self.dragged.emit(x - self._x)
            self._x = x

    def mouseReleaseEvent(self, e):
        self._x = None


class _RetractablePanel(QWidget):
    """Right-side slide-in panel (from side_panel.py), theme-driven."""
    expandedChanged = Signal(bool)

    def __init__(self, ui, title="", parent=None, *, width=340, min_width=240,
                 max_width=640, expanded=False, radius=20, duration=220,
                 resizable=True):
        super().__init__(parent)
        self.ui = ui
        self._target = width
        self._min, self._max = min_width, max_width
        self._expanded = expanded
        self._radius = radius
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(duration)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(lambda v: self.setFixedWidth(int(v)))
        self._anim.finished.connect(self._on_anim_done)

        self._inner = QWidget(self)
        lay = QVBoxLayout(self._inner)
        lay.setContentsMargins(16, 12, 12, 12)
        lay.setSpacing(8)
        head = QHBoxLayout()
        self._title = QLabel(title)
        self._close = QToolButton()
        self._close.setText("✕")
        self._close.setFixedSize(28, 28)
        self._close.setToolTip("Close panel")
        self._close.clicked.connect(self.collapse)
        head.addWidget(self._title, 1)
        head.addWidget(self._close)
        lay.addLayout(head)
        self._body = QVBoxLayout()
        self._body.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(self._body, 1)

        self._grip = _Grip(self)
        self._grip.setVisible(resizable)
        self._grip.dragged.connect(self._on_drag)
        self._apply_theme()
        ui.watch(self, self._apply_theme)
        self.setFixedWidth(width if expanded else 0)
        self.setVisible(expanded)

    def set_content(self, widget):
        while self._body.count():
            w = self._body.takeAt(0).widget()
            if w:
                w.setParent(None)
        self._body.addWidget(widget)

    def set_title(self, title):
        self._title.setText(title)

    def is_expanded(self):
        return self._expanded

    def toggle(self):
        self.set_expanded(not self._expanded)

    def expand(self):
        self.set_expanded(True)

    def collapse(self):
        self.set_expanded(False)

    def set_expanded(self, on, animate=True):
        if on == self._expanded:
            return
        self._expanded = on
        end = self._target if on else 0
        self.setVisible(True)
        self._anim.stop()
        if animate:
            self._anim.setStartValue(self.width())
            self._anim.setEndValue(end)
            self._anim.start()
        else:
            self.setFixedWidth(end)
            self._on_anim_done()
        self.expandedChanged.emit(on)

    def _on_anim_done(self):
        if not self._expanded:
            self.setVisible(False)

    def _on_drag(self, dx):
        if not self._expanded:
            return
        self._target = max(self._min, min(self._max, self._target - dx))
        self.setFixedWidth(self._target)

    def resizeEvent(self, e):
        full = max(self._target, self.width())
        self._inner.setGeometry(0, 0, full, self.height())
        self._grip.setGeometry(0, 0, 8, self.height())
        super().resizeEvent(e)

    def _apply_theme(self):
        c, s = self.ui.colors, self.ui.s
        self._title.setStyleSheet(
            f"color:{c['text']};font-size:{s(14)}px;font-weight:600;background:transparent;")
        self._close.setStyleSheet(
            f"QToolButton {{ color:{c['muted']}; background:transparent; border:none;"
            f" border-radius:{s(6)}px; }} QToolButton:hover {{ background:{c['hover']}; color:{c['text']}; }}")
        self.update()

    def paintEvent(self, e):
        if self.width() < 2:
            return
        c, s = self.ui.colors, self.ui.s
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(c["card"]))
        p.setPen(QPen(QColor(c["border"]), 1))
        r = QRectF(self.rect()).adjusted(0.5, 0.5, s(self._radius), -0.5)
        p.drawRoundedRect(r, s(self._radius), s(self._radius))



class _SquircleDropdown(QWidget):
    """Squircle trigger + floating squircle option list (from dropdown.py)."""
    valueChanged = Signal(str)

    def __init__(self, ui, items=(), value=None, parent=None, *, radius=14,
                 min_width=140, placeholder="Select…"):
        super().__init__(parent)
        self.ui = ui
        self._items = list(items)
        self._value = value
        self._radius = radius
        self._min_w = min_width
        self._placeholder = placeholder
        self._hover = self._open = False
        self.setFixedHeight(ui.s(36))
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        from ._composer.icons import pixmap
        self._chev = pixmap("chevron_down", ui.colors["muted"], 16)
        self._panel = _SelectionPanel(ui, radius=20, row_radius=13)
        # squircle-flavoured panel rows
        self._panel._squircle = True
        self._popup = QFrame(self, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self._popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._popup.setStyleSheet("background: transparent;")
        pl = QVBoxLayout(self._popup)
        pl.setContentsMargins(14, 10, 14, 18)
        pl.addWidget(self._panel)
        self._popup.hide()
        self._panel.chosen.connect(self._on_chosen)
        self.set_items(self._items, value)
        ui.watch(self, self.update)

    def set_items(self, items, value=None):
        self._items = list(items)
        keys = [i.value for i in self._items]
        self._value = value if value in keys else (keys[0] if keys else None)
        self._panel.set_items(self._items, self._value)
        self.update()

    def value(self):
        return self._value

    def set_value(self, value):
        if value in [i.value for i in self._items]:
            self._value = value
            self._panel.set_current(value)
            self.update()

    def _label(self):
        for i in self._items:
            if i.value == self._value:
                return i.title
        return self._placeholder

    def open_popup(self):
        if not self._items:
            return
        self._panel.set_current(self._value or self._items[0].value)
        self._panel.setFixedWidth(max(self.width(), self.ui.s(240)))
        self._popup.adjustSize()
        below = self.mapToGlobal(QPoint(0, self.height()))
        above = self.mapToGlobal(QPoint(0, 0))
        screen = self.screen().availableGeometry()
        h = self._popup.height()
        y = below.y() - self.ui.s(8) if below.y() + h < screen.bottom() else above.y() - h + self.ui.s(8)
        self._popup.move(below.x() - self.ui.s(14), y)
        self._popup.show()
        self._panel.setFocus()
        self._open = True
        self.update()

    def _on_chosen(self, value):
        self._popup.hide()
        self._open = False
        if value != self._value:
            self._value = value
            self.valueChanged.emit(value)
        self.update()

    def enterEvent(self, e):
        self._hover = True; self.update()

    def leaveEvent(self, e):
        self._hover = False; self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.open_popup()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space, Qt.Key.Key_Down):
            self.open_popup()
        else:
            super().keyPressEvent(e)

    def sizeHint(self):
        return QSize(max(self._min_w, self.ui.s(140)), self.ui.s(36))

    def paintEvent(self, e):
        ui = self.ui
        c = ui.colors
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = _squircle_path(r, ui.s(self._radius))
        p.fillPath(path, QColor(c["card"]))
        if self._hover or self._open:
            p.fillPath(path, QColor(c["hover"]))
        p.setPen(QPen(QColor(c["accent" if self.hasFocus() else "border"]), 1))
        p.drawPath(path)
        f = self.font()
        p.setFont(f)
        p.setPen(QColor(c["text"]))
        text_r = QRectF(ui.s(14), 0, self.width() - ui.s(44), self.height())
        p.drawText(text_r, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                   self.fontMetrics().elidedText(self._label(), Qt.TextElideMode.ElideRight, int(text_r.width())))
        dpr = self._chev.devicePixelRatio()
        p.drawPixmap(int(self.width() - ui.s(28)),
                     int((self.height() - self._chev.height() / dpr) / 2), self._chev)



class _LoadingOverlay(QWidget):
    """Greys out + blocks input on a target widget (from loading_overlay.py)."""
    def __init__(self, ui, target: QWidget, *, fade_ms=160):
        super().__init__(target)
        self.ui = ui
        self._target = target
        self._count = 0
        self._message = ""
        self._opacity = 0.0
        self._angle = 0
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.BusyCursor)
        self.setMouseTracking(True)
        self.hide()
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(fade_ms)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.valueChanged.connect(self._on_fade)
        self._fade.finished.connect(self._on_fade_done)
        self._spin = QTimer(self)
        self._spin.setInterval(16)
        self._spin.timeout.connect(self._tick)
        target.installEventFilter(self)
        ui.watch(self, self.update)

    def is_loading(self):
        return self._count > 0

    def start(self, message=""):
        self._count += 1
        if message or self._count == 1:
            self._message = message
        if self._count > 1:
            self.update()
            return
        self._cover()
        self.show()
        self.raise_()
        self.setFocus()
        self._spin.start()
        QApplication.instance().installEventFilter(self)
        self._animate_to(1.0)

    def stop(self):
        if self._count == 0:
            return
        self._count -= 1
        if self._count == 0:
            QApplication.instance().removeEventFilter(self)
            self._animate_to(0.0)

    def set_message(self, message):
        self._message = message
        self.update()

    def busy(self, message=""):
        from contextlib import contextmanager
        @contextmanager
        def _cm():
            self.start(message)
            try:
                yield self
            finally:
                self.stop()
        return _cm()

    def _animate_to(self, v):
        self._fade.stop()
        self._fade.setStartValue(self._opacity)
        self._fade.setEndValue(v)
        self._fade.start()

    def _on_fade(self, v):
        self._opacity = float(v)
        self.update()

    def _on_fade_done(self):
        if self._count == 0:
            self._spin.stop()
            self.hide()

    def _tick(self):
        self._angle = (self._angle + 7) % 360
        self.update()

    def _cover(self):
        self.setGeometry(self._target.rect())

    def eventFilter(self, obj, ev):
        if obj is self._target and ev.type() == QEvent.Type.Resize:
            self._cover()
        elif self._count > 0 and ev.type() in (
                QEvent.Type.KeyPress, QEvent.Type.KeyRelease,
                QEvent.Type.ShortcutOverride)                 and isinstance(obj, QWidget)                 and obj.window() is self._target.window():
            return True
        return False

    def mousePressEvent(self, e): e.accept()
    def mouseReleaseEvent(self, e): e.accept()
    def mouseDoubleClickEvent(self, e): e.accept()
    def wheelEvent(self, e): e.accept()

    def paintEvent(self, _e):
        c = self.ui.colors
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        scrim = QColor(c["overlay"] if "overlay" in c else (0, 0, 0))
        scrim.setAlphaF(0.45 * self._opacity)
        p.fillRect(self.rect(), scrim)
        cx, cy, r = self.width() / 2, self.height() / 2 - self.ui.s(8), self.ui.s(20)
        box = QRectF(cx - r, cy - r, 2 * r, 2 * r)
        white = QColor(255, 255, 255)
        track = QColor(white); track.setAlphaF(0.25 * self._opacity)
        p.setPen(QPen(track, 4))
        p.drawEllipse(box)
        arc = QColor(white); arc.setAlphaF(self._opacity)
        pen = QPen(arc, 4); pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(box, int(-self._angle * 16), 100 * 16)
        if self._message:
            f = self.font(); f.setPixelSize(self.ui.s(13)); p.setFont(f)
            p.setPen(arc)
            p.drawText(QRectF(0, cy + r + self.ui.s(14), self.width(), self.ui.s(30)),
                       int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop),
                       self._message)



class _WinGlyph(QWidget):
    """Min/max/restore/close glyph button (from app_window.py _WinButton)."""
    clicked = Signal()

    def __init__(self, ui, kind, parent=None):
        super().__init__(parent)
        self.ui = ui
        self.kind = kind
        self._hover = False
        self.setFixedSize(ui.s(40), ui.s(28))
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        ui.watch(self, self.update)

    def set_kind(self, kind):
        self.kind = kind
        self.update()

    def enterEvent(self, e):
        self._hover = True; self.update()

    def leaveEvent(self, e):
        self._hover = False; self.update()

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def paintEvent(self, _e):
        ui = self.ui
        c = ui.colors
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        danger = self.kind == "close"
        if self._hover:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c["danger"]) if danger else QColor(c["hover"]))
            p.drawRoundedRect(QRectF(self.rect()), ui.s(8), ui.s(8))
        color = QColor("#ffffff") if (danger and self._hover) else QColor(c["muted"])
        p.setPen(QPen(color, 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx, cy = self.width() / 2, self.height() / 2
        if self.kind == "min":
            p.drawLine(QPointF(cx - 5, cy), QPointF(cx + 5, cy))
        elif self.kind == "max":
            p.drawRoundedRect(QRectF(cx - 5, cy - 5, 10, 10), 2, 2)
        elif self.kind == "restore":
            p.drawRoundedRect(QRectF(cx - 5, cy - 2, 8, 8), 2, 2)
            p.drawRoundedRect(QRectF(cx - 3, cy - 4, 8, 8), 2, 2)
        elif self.kind == "close":
            p.drawLine(QPointF(cx - 4, cy - 4), QPointF(cx + 4, cy + 4))
            p.drawLine(QPointF(cx + 4, cy - 4), QPointF(cx - 4, cy + 4))


class _ChromeTitleBar(QWidget):
    """Frameless-window title bar (from app_window.py TitleBar), theme-driven."""
    def __init__(self, ui, parent=None):
        super().__init__(parent)
        self.ui = ui
        self._hover = False
        self.setFixedHeight(ui.s(38))
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(ui.s(12), 0, ui.s(6), 0)
        lay.setSpacing(ui.s(6))
        self._title = QLabel("Rama Shell — frameless demo")
        self._title.setStyleSheet(f"color:{ui.colors['text']}; font-size:{ui.s(12)}px;")
        lay.addWidget(self._title)
        lay.addStretch(1)
        self.min_btn = _WinGlyph(ui, "min")
        self.max_btn = _WinGlyph(ui, "max")
        self.close_btn = _WinGlyph(ui, "close")
        lay.addWidget(self.min_btn)
        lay.addWidget(self.max_btn)
        lay.addWidget(self.close_btn)
        ui.watch(self, self._apply_theme)
        self._apply_theme()

    def _apply_theme(self):
        c, s = self.ui.colors, self.ui.s
        self.setStyleSheet(
            f"background: {c['titlebar'] if 'titlebar' in c else c['sidebar']};"
            f" border-bottom: 1px solid {c['border']};")

    def mouseDoubleClickEvent(self, e):
        self.max_btn.clicked.emit()
        super().mouseDoubleClickEvent(e)


class _FramelessPreview(QWidget):
    """Miniature frameless window: title bar + content + rounded shadow."""
    def __init__(self, ui, parent=None):
        super().__init__(parent)
        self.ui = ui
        self.setMinimumHeight(ui.s(300))
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.title_bar = _ChromeTitleBar(ui)
        v.addWidget(self.title_bar)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(ui.s(18), ui.s(14), ui.s(18), ui.s(14))
        bl.setSpacing(ui.s(10))
        bl.addWidget(_caption(ui, "This is the app_window.py chrome: custom title "
                                   "bar with min / max / close glyphs, drag-to-move "
                                   "and edge-resize handled by the OS."))
        bl.addStretch(1)
        v.addWidget(body, 1)
        ui.watch(self, self._apply)
        self._apply()

    def _apply(self):
        c, s = self.ui.colors, self.ui.s
        self.setStyleSheet(
            f"background: {c['window']}; border: 1px solid {c['border']};"
            f" border-radius: {s(12)}px;")



# macOS traffic-light palette (fixed system colours, not theme tokens)
_MAC_LIGHTS = (
    ("close", "#ff5f57", "#e0443e", "#820005"),
    ("min",   "#febc2e", "#dea123", "#985712"),
    ("zoom",  "#28c840", "#1aab29", "#0a630f"),
)
_MAC_D, _MAC_GAP, _MAC_PL, _MAC_PR = 12, 8, 14, 10


class _TrafficLights(QWidget):
    """macOS close/min/zoom buttons (from mac_window.py), self-contained."""
    activated = Signal(int)   # 0 close, 1 min, 2 zoom

    def __init__(self, ui, parent=None, *, height=38):
        super().__init__(parent)
        self.ui = ui
        self._hover = self._down = False
        self._down_i = -1
        self._h = ui.s(height)
        self.setFixedSize(ui.s(_MAC_PL + 3 * _MAC_D + 2 * _MAC_GAP + _MAC_PR), self._h)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        ui.watch(self, self.update)

    def _center(self, i):
        return QPointF(self.ui.s(_MAC_PL + _MAC_D / 2 + i * (_MAC_D + _MAC_GAP)), self.height() / 2)

    def _index_at(self, pos):
        for i in range(3):
            c = self._center(i)
            if (pos.x() - c.x()) ** 2 + (pos.y() - c.y()) ** 2 <= 81:
                return i
        return -1

    def enterEvent(self, e): self._hover = True; self.update()
    def leaveEvent(self, e): self._hover = False; self.update()
    def mouseMoveEvent(self, e): self.update()

    def mousePressEvent(self, e):
        i = self._index_at(e.position())
        if e.button() == Qt.MouseButton.LeftButton and i >= 0:
            self._down_i = i
            self.update()
            e.accept()
        else:
            e.ignore()

    def mouseReleaseEvent(self, e):
        i, self._down_i = self._down_i, -1
        self.update()
        if i >= 0 and self._index_at(e.position()) == i:
            self.activated.emit(i)

    def paintEvent(self, _e):
        ui = self.ui
        colored = self._hover or self.window().isActiveWindow()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i, (_k, fill, ring, glyph) in enumerate(_MAC_LIGHTS):
            on = colored
            f, r = (QColor(fill), QColor(ring)) if on else (QColor("#d0d0d0"), QColor("#bdbdbd"))
            if on and self._down_i == i:
                f, r = f.darker(120), r.darker(120)
            p.setPen(QPen(r, 1))
            p.setBrush(f)
            c = self._center(i)
            p.drawEllipse(c, _MAC_D / 2 - 0.5, _MAC_D / 2 - 0.5)
            if on and self._hover:
                x, y = c.x(), c.y()
                p.setPen(QPen(QColor(glyph), 1.2, Qt.PenStyle.SolidLine,
                              Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.setBrush(Qt.BrushStyle.NoBrush)
                if i == 0:
                    p.drawLine(QPointF(x - 2.5, y - 2.5), QPointF(x + 2.5, y + 2.5))
                    p.drawLine(QPointF(x - 2.5, y + 2.5), QPointF(x + 2.5, y - 2.5))
                elif i == 1:
                    p.drawLine(QPointF(x - 3, y), QPointF(x + 3, y))
                else:
                    p.drawLine(QPointF(x - 3, y), QPointF(x + 3, y))
                    p.drawLine(QPointF(x, y - 3), QPointF(x, y + 3))


class _MacTitleBar(QWidget):
    """Unified macOS-style title bar band (from mac_window.py _TitleBar)."""
    def __init__(self, ui, title="Rama Shell — macOS chrome", parent=None):
        super().__init__(parent)
        self.ui = ui
        self._lights = _TrafficLights(ui, self)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, ui.s(12), 0)
        lay.setSpacing(0)
        lay.addWidget(self._lights)
        lay.addStretch(1)
        self._title_lbl = QLabel(title)
        self._title_lbl.setStyleSheet(
            f"color:{ui.colors['text']}; font-size:{ui.s(13)}px; font-weight:600;")
        self._title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._title_lbl, 0)
        lay.addStretch(1)
        spacer = QWidget(); spacer.setFixedWidth(ui.s(120))
        lay.addWidget(spacer)
        ui.watch(self, self._apply)
        self._apply()

    def _apply(self):
        c = self.ui.colors
        self.setStyleSheet(
            f"background: {c['titlebar'] if 'titlebar' in c else c['sidebar']};"
            f" border-bottom: 1px solid {c['border']};")


class _MacChromePreview(QWidget):
    """Rounded window frame: traffic-light title bar over content."""
    def __init__(self, ui, parent=None):
        super().__init__(parent)
        self.ui = ui
        self.setMinimumHeight(ui.s(280))
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.title_bar = _MacTitleBar(ui)
        v.addWidget(self.title_bar)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(ui.s(18), ui.s(14), ui.s(18), ui.s(14))
        bl.setSpacing(ui.s(10))
        bl.addWidget(_caption(ui, "mac_window.py chrome — traffic lights, "
                                   "unified title bar, rounded frame and shadow. "
                                   "Hover the lights to reveal glyphs."))
        bl.addStretch(1)
        v.addWidget(body, 1)
        ui.watch(self, self._apply)
        self._apply()

    def _apply(self):
        c, s = self.ui.colors, self.ui.s
        self.setStyleSheet(
            f"background: {c['window']}; border: 1px solid {c['border']};"
            f" border-radius: {s(12)}px;")


