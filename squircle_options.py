# squircle_options.py  (PySide6)  — requires squircle_ui.py + squircle_menu.py
from __future__ import annotations
from typing import Callable

from PySide6.QtCore import (
    Qt, Signal, QRectF, QPointF, QSize, QPoint, QTimer, QVariantAnimation, QEasingCurve,
)
from PySide6.QtGui import QColor, QPainter, QPen, QFontMetrics, QFont, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractButton, QWidget, QVBoxLayout, QApplication, QSizePolicy, QLabel, QButtonGroup,
)

from squircle_ui import theme, squircle_path, _Panel, _mix, SquircleButton
from squircle_menu import _Separator


def _small(font: QFont, k=0.85) -> QFont:
    f = QFont(font)
    if f.pointSizeF() > 0:
        f.setPointSizeF(f.pointSizeF() * k)
    elif f.pixelSize() > 0:
        f.setPixelSize(int(f.pixelSize() * k))
    return f


# ───────────────────────── Switch ─────────────────────────
class SquircleSwitch(QAbstractButton):
    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(42, 24)
        self.setCursor(Qt.PointingHandCursor)
        self._pos = 1.0 if checked else 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._set_pos)
        self.toggled.connect(self._animate)
        theme.changed.connect(self.update)

    def _set_pos(self, v):
        self._pos = float(v)
        self.update()

    def _animate(self, on: bool):
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def paintEvent(self, _):
        t = theme.t
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()

        track = squircle_path(QRectF(0.5, 0.5, w - 1, h - 1), h / 2.2)
        off = QColor(t.pressed)
        p.setPen(Qt.NoPen)
        p.setBrush(_mix(off, QColor(t.accent), self._pos))
        p.drawPath(track)
        if self._pos < 1:  # outline fades out as the switch turns on
            c = QColor(t.border); c.setAlpha(int(255 * (1 - self._pos)))
            p.setPen(QPen(c, 1)); p.setBrush(Qt.NoBrush)
            p.drawPath(track)

        k = h - 8
        x = 4 + self._pos * (w - k - 8)
        knob = squircle_path(QRectF(x, 4, k, k), k / 2.4)
        p.setPen(Qt.NoPen)
        p.setBrush(_mix(QColor(t.text_muted), QColor(t.accent_text), self._pos))
        p.drawPath(knob)


# ───────────────────────── Row (toggle / radio / plain) ─────────────────────────
class SquircleOptionRow(QAbstractButton):
    """kind: 'toggle' (trailing switch) | 'radio' (leading dot) | 'plain'."""
    RADIUS = 11

    def __init__(self, text, desc="", kind="toggle", checked=False, parent=None):
        super().__init__(text, parent)
        self.desc, self.kind = desc, kind
        self.setCheckable(kind in ("toggle", "radio"))
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(50 if desc else 38)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_Hover, True)
        self.switch = None
        if kind == "toggle":
            self.switch = SquircleSwitch(checked, self)
            self.switch.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.toggled.connect(self.switch.setChecked)
        theme.changed.connect(self.update)

    def sizeHint(self):
        return QSize(260, self.height())

    def resizeEvent(self, e):
        if self.switch:
            self.switch.move(self.width() - 14 - self.switch.width(),
                             (self.height() - self.switch.height()) // 2)
        super().resizeEvent(e)

    def paintEvent(self, _):
        t = theme.t
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        path = squircle_path(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.RADIUS)
        fill = QColor(t.pressed) if self.isDown() else QColor(t.hover) if self.underMouse() else QColor(0, 0, 0, 0)
        p.setPen(Qt.NoPen); p.setBrush(fill); p.drawPath(path)

        pad = 14
        left = pad
        if self.kind == "radio":
            c = QPointF(pad + 8, self.height() / 2)
            ring = squircle_path(QRectF(c.x() - 8, c.y() - 8, 16, 16), 6.5)
            on = self.isChecked()
            p.setPen(QPen(QColor(t.accent if on else t.border), 1.6))
            p.setBrush(Qt.NoBrush)
            p.drawPath(ring)
            if on:
                dot = squircle_path(QRectF(c.x() - 3.5, c.y() - 3.5, 7, 7), 3)
                p.setPen(Qt.NoPen); p.setBrush(QColor(t.accent)); p.drawPath(dot)
            left = pad + 26

        right = self.width() - pad - (self.switch.width() + 12 if self.switch else 0)
        fm = QFontMetrics(self.font())
        p.setFont(self.font())
        p.setPen(QColor(t.text))
        label = fm.elidedText(self.text(), Qt.ElideRight, int(right - left))
        if self.desc:
            p.drawText(QRectF(left, 6, right - left, 20), Qt.AlignVCenter | Qt.AlignLeft, label)
            sf = _small(self.font())
            p.setFont(sf); p.setPen(QColor(t.text_muted))
            d = QFontMetrics(sf).elidedText(self.desc, Qt.ElideRight, int(right - left))
            p.drawText(QRectF(left, 26, right - left, 18), Qt.AlignVCenter | Qt.AlignLeft, d)
        else:
            p.drawText(QRectF(left, 0, right - left, self.height()), Qt.AlignVCenter | Qt.AlignLeft, label)


# ───────────────────────── Slider row ─────────────────────────
class SquircleSliderRow(QWidget):
    valueChanged = Signal(int)

    def __init__(self, text, lo=0, hi=100, value=50, suffix="", parent=None):
        super().__init__(parent)
        self.text, self.lo, self.hi, self.suffix = text, lo, hi, suffix
        self._v = max(lo, min(hi, value))
        self.setFixedHeight(58)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        theme.changed.connect(self.update)

    def value(self): return self._v

    def _track(self) -> QRectF:
        return QRectF(14 + 9, 40, self.width() - 28 - 18, 6)

    def _from_x(self, x):
        tr = self._track()
        f = min(1.0, max(0.0, (x - tr.left()) / tr.width()))
        v = round(self.lo + f * (self.hi - self.lo))
        if v != self._v:
            self._v = v
            self.update()
            self.valueChanged.emit(v)

    def mousePressEvent(self, e): self._from_x(e.position().x())
    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._from_x(e.position().x())

    def paintEvent(self, _):
        t = theme.t
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setFont(self.font()); p.setPen(QColor(t.text))
        p.drawText(QRectF(14, 6, self.width() - 28, 22), Qt.AlignVCenter | Qt.AlignLeft, self.text)
        p.setPen(QColor(t.text_muted))
        p.drawText(QRectF(14, 6, self.width() - 28, 22), Qt.AlignVCenter | Qt.AlignRight,
                   f"{self._v}{self.suffix}")

        tr = self._track()
        f = (self._v - self.lo) / max(1, self.hi - self.lo)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t.pressed)); p.drawPath(squircle_path(tr, 3))
        p.setBrush(QColor(t.accent))
        p.drawPath(squircle_path(QRectF(tr.left(), tr.top(), max(6.0, f * tr.width()), tr.height()), 3))

        cx, cy = tr.left() + f * tr.width(), tr.center().y()
        knob = squircle_path(QRectF(cx - 9, cy - 9, 18, 18), 7)
        p.setPen(QPen(QColor(t.accent), 2.5)); p.setBrush(QColor(t.panel)); p.drawPath(knob)


# ───────────────────────── Segmented control ─────────────────────────
class SquircleSegmented(QWidget):
    currentChanged = Signal(int)

    def __init__(self, options: list[str], current=0, parent=None):
        super().__init__(parent)
        self.options, self._i = list(options), current
        self.setFixedHeight(40)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        theme.changed.connect(self.update)

    def _seg_w(self): return (self.width() - 6) / max(1, len(self.options))

    def mousePressEvent(self, e):
        i = max(0, min(len(self.options) - 1, int((e.position().x() - 3) / self._seg_w())))
        if i != self._i:
            self._i = i
            self.update()
            self.currentChanged.emit(i)

    def paintEvent(self, _):
        t = theme.t
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor(t.border), 1)); p.setBrush(QColor(t.hover))
        p.drawPath(squircle_path(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 13))

        sw = self._seg_w()
        sel = QRectF(3 + self._i * sw, 3, sw, self.height() - 6)
        p.setPen(Qt.NoPen); p.setBrush(QColor(t.accent))
        p.drawPath(squircle_path(sel, 10))

        p.setFont(self.font())
        for i, name in enumerate(self.options):
            p.setPen(QColor(t.accent_text if i == self._i else t.text_muted))
            p.drawText(QRectF(3 + i * sw, 3, sw, self.height() - 6), Qt.AlignCenter, name)


class _Header(QLabel):
    def __init__(self, text, parent=None):
        super().__init__(text.upper(), parent)
        self.setContentsMargins(14, 6, 14, 2)
        theme.changed.connect(self._style)
        self._style()

    def _style(self):
        self.setStyleSheet(f"color:{theme.t.text_muted}; font-size:10px; font-weight:600; background:transparent;")


# ───────────────────────── Options menu ─────────────────────────
class SquircleOptionsMenu(QWidget):
    """Popup settings panel. Pass a shared `values` dict so state survives rebuilds."""
    changed = Signal(str, object)   # key, new value
    MARGIN = 16

    def __init__(self, values: dict | None = None, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setMinimumWidth(280 + self.MARGIN * 2)
        self.values = values if values is not None else {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(*(self.MARGIN,) * 4)
        self.panel = _Panel(self)
        outer.addWidget(self.panel)
        self._lay = QVBoxLayout(self.panel)
        self._lay.setContentsMargins(6, 6, 6, 6)
        self._lay.setSpacing(2)

    def _set(self, key, val):
        self.values[key] = val
        self.changed.emit(key, val)

    # ---- builders ----
    def add_header(self, text):
        self._lay.addWidget(_Header(text))

    def add_separator(self):
        self._lay.addWidget(_Separator())

    def add_toggle(self, key, text, desc="", default=False):
        row = SquircleOptionRow(text, desc, "toggle", bool(self.values.setdefault(key, default)))
        row.toggled.connect(lambda on, k=key: self._set(k, on))
        self._lay.addWidget(row)
        return row

    def add_choice(self, key, options: list[str], default=0):
        cur = self.values.setdefault(key, default)
        grp = QButtonGroup(self)
        grp.setExclusive(True)
        for i, name in enumerate(options):
            row = SquircleOptionRow(name, kind="radio", checked=(i == cur))
            grp.addButton(row)
            row.clicked.connect(lambda _=False, k=key, idx=i: self._set(k, idx))
            self._lay.addWidget(row)

    def add_slider(self, key, text, lo=0, hi=100, default=50, suffix=""):
        s = SquircleSliderRow(text, lo, hi, self.values.setdefault(key, default), suffix)
        s.valueChanged.connect(lambda v, k=key: self._set(k, v))
        self._lay.addWidget(s)
        return s

    def add_segmented(self, key, options: list[str], default=0, label=""):
        if label:
            self.add_header(label)
        seg = SquircleSegmented(options, self.values.setdefault(key, default))
        seg.currentChanged.connect(lambda i, k=key: self._set(k, i))
        wrap = QWidget(); wl = QVBoxLayout(wrap)
        wl.setContentsMargins(8, 2, 8, 6); wl.addWidget(seg)
        self._lay.addWidget(wrap)
        return seg

    def add_button(self, text, callback: Callable | None = None, variant="outline", close=True):
        b = SquircleButton(text, variant=variant, radius=12)
        wrap = QWidget(); wl = QVBoxLayout(wrap)
        wl.setContentsMargins(8, 4, 8, 4); wl.addWidget(b)

        def go():
            if close: self.close()
            if callback: QTimer.singleShot(0, callback)
        b.clicked.connect(go)
        self._lay.addWidget(wrap)
        return b

    # ---- showing ----
    def popup_below(self, anchor: QWidget, align="right"):
        self.adjustSize()
        m, w, h = self.MARGIN, self.width(), self.height()
        bl = anchor.mapToGlobal(QPoint(0, anchor.height()))
        tl = anchor.mapToGlobal(QPoint(0, 0))
        x = (bl.x() + anchor.width() - w + m) if align == "right" else (bl.x() - m)
        y = bl.y() + 4 - m

        area = (QGuiApplication.screenAt(bl) or QApplication.primaryScreen()).availableGeometry()
        if y + h - m > area.bottom():
            y = tl.y() - h + m - 4
        x = max(area.left() - m, min(x, area.right() - w + m))
        self.move(x, max(area.top() - m, y))
        self.show()


# ───────────────────────── Trigger button (sliders icon) ─────────────────────────
class SquircleOptionsButton(SquircleButton):
    """Icon button that opens an options menu. builder() must return a SquircleOptionsMenu."""

    def __init__(self, builder: Callable[[], SquircleOptionsMenu], parent=None):
        super().__init__("", variant="outline", radius=13, parent=parent)
        self.setFixedSize(40, 40)
        self._builder = builder
        self.clicked.connect(lambda: builder().popup_below(self))

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        c = QColor(theme.t.text)
        p.setPen(QPen(c, 1.8, Qt.SolidLine, Qt.RoundCap))
        cx, cy = self.width() / 2, self.height() / 2
        for dy, kx in ((-5, -3), (5, 3)):
            p.drawLine(QPointF(cx - 8, cy + dy), QPointF(cx + 8, cy + dy))
            p.setBrush(QColor(theme.t.panel))
            p.drawEllipse(QPointF(cx + kx, cy + dy), 2.8, 2.8)
