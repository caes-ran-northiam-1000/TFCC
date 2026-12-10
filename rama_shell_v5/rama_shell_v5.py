"""
rama_shell_v5.py - the new Rama Shell: empty 3-pane app shell (PySide6),
all-QPainter chrome, with rama_shell_v5 merged in as the feature library.

  top railing  = ONE rounded track, tab labels ride on it, one pill slides
  left drawer  = retractable (animated), icon toggle on the top bar
  main page    = empty wireframe canvas, one per tab
  right panel  = retractable (animated), toggle floats at the right edge

The three panes read as one rounded card inside the rounded window frame.
Both divider lines are draggable; each resizes only its adjacent pane and
the centre pane absorbs the difference.

Run:  pip install PySide6  &&  python rama_shell_v5.py
"""
import math
import os
import sys

from PySide6.QtCore import (
    QAbstractAnimation, QEasingCurve, QEvent, QPoint, QPointF, QRectF, Qt,
    QTimer, QVariantAnimation, Signal,
)
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetrics, QKeySequence, QPainter,
    QPainterPath, QPen, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QSpacerItem, QStyledItemDelegate,
    QSizeGrip, QSizePolicy, QStackedWidget, QStyle, QStyleOptionViewItem,
    QVBoxLayout, QWidget,
)

# ----------------------------------------------------------------------------
# Rama Shell v4 integration (optional): used as a library inside this frame.
# ----------------------------------------------------------------------------
V4_DIR = os.path.expanduser("~/Desktop")
V4_OK = False
try:
    if V4_DIR not in sys.path:
        sys.path.insert(0, V4_DIR)
    import rama_shell_v5 as _v4
    from rama_shell_v5.core import runtime as _v4_runtime
    from rama_shell_v5.core.prefs import Prefs as _V4Prefs
    from rama_shell_v5.core.themes import THEMES as _V4_THEMES
    from rama_shell_v5.settings.page import SettingsPage as _V4SettingsPage
    from rama_shell_v5.style.ui_style import UIStyle as _V4UIStyle
    from rama_shell_v5._composer.composer import Composer as _Composer
    from rama_shell_v5.widgets.nav import SectionedNav as _V4Nav
    V4_OK = True
except Exception:
    V4_OK = False


def _squircle(rect, radius, smoothing=0.6):
    # superellipse (squircle) via cubic approximation
    path = QPainterPath()
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    k = radius * (1.0 - smoothing * 0.55)
    path.moveTo(x + w, y + k)
    path.cubicTo(x + w, y + k * 0.3, x + w - k * 0.3, y, x + w - k, y)
    path.lineTo(x + k, y)
    path.cubicTo(x + k * 0.3, y, x, y + k * 0.3, x, y + k)
    path.lineTo(x, y + h - k)
    path.cubicTo(x, y + h - k * 0.3, x + k * 0.3, y + h, x + k, y + h)
    path.lineTo(x + w - k, y + h)
    path.cubicTo(x + w - k * 0.3, y + h, x + w, y + h - k * 0.3, x + w, y + h - k)
    path.closeSubpath()
    return path


class SquircleDelegate(QStyledItemDelegate):
    """Drawer rows: thick squircle background at rest; hover and selection
    are squircles too, fading in via a short animation on every state change."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.t = 1.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._tick)
        if parent is not None:
            try:
                parent.viewport().installEventFilter(self)
            except Exception:
                pass
        self._last_row = -1

    def _tick(self, v):
        self.t = float(v)
        vp = self.parent()
        if vp is not None:
            vp.viewport().update()

    def pulse(self):
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()

    def eventFilter(self, obj, event):
        et = event.type()
        if et == QEvent.Type.MouseMove:
            lst = self.parent()
            row = (lst.indexAt(event.position().toPoint()).row()
                   if hasattr(lst, "indexAt") else -1)
            if row != self._last_row:
                self._last_row = row
                self.pulse()
        elif et in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress):
            self._last_row = -1
            self.pulse()
        return False

    @staticmethod
    def _blend(a, b, t):
        return QColor(
            int(a.red() + (b.red() - a.red()) * t),
            int(a.green() + (b.green() - a.green()) * t),
            int(a.blue() + (b.blue() - a.blue()) * t))

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        rect = QRectF(opt.rect).adjusted(4, -2, -4, 2)
        hovered = bool(opt.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        if not selected and hovered:               # neutral gray hover only
            brush = self._blend(C_TRACK, C_PILL, self.t)
            painter.fillPath(_squircle(rect, 14), QBrush(brush))
        painter.save()
        f = painter.font()
        f.setPointSizeF(11)
        painter.setFont(f)
        painter.setPen(QPen(C_TEXT if selected else C_MUTED))
        painter.drawText(rect, Qt.AlignVCenter | Qt.AlignLeft,
                         "  " + str(index.data(Qt.ItemDataRole.DisplayRole) or ""))
        painter.restore()

# ----------------------------------------------------------------------------
# Palette / metrics
# ----------------------------------------------------------------------------
C_WINDOW = QColor("#141416")
C_WINDOW_EDGE = QColor("#2b2b30")
C_PANE = QColor("#1b1b1e")
C_WIRE = QColor("#44444c")
C_TRACK = QColor("#252529")
C_PILL = QColor("#3c3c43")
C_TEXT = QColor("#ffffff")
C_MUTED = QColor("#8d8d97")
C_HOVER = QColor("#c9c9d1")

R_WINDOW = 24
R_INNER = 14          # corner radius of the rounded body card
GAP = 10

# ----------------------------------------------------------------------------
# Theme: dark / light palettes, switched live from the OS appearance
# ----------------------------------------------------------------------------
_DARK = {
    "C_WINDOW": "#141416", "C_WINDOW_EDGE": "#2b2b30", "C_PANE": "#1b1b1e",
    "C_WIRE": "#44444c", "C_TRACK": "#252529", "C_PILL": "#3c3c43",
    "C_TEXT": "#ffffff", "C_MUTED": "#8d8d97", "C_HOVER": "#c9c9d1",
}
_LIGHT = {
    "C_WINDOW": "#f2f2f5", "C_WINDOW_EDGE": "#d8d8de", "C_PANE": "#ffffff",
    "C_WIRE": "#dcdce2", "C_TRACK": "#e6e6ea", "C_PILL": "#d4d4da",
    "C_TEXT": "#1c1c1e", "C_MUTED": "#8a8a93", "C_HOVER": "#4a4a52",
}


def apply_palette(dark):
    for name, hexv in (_DARK if dark else _LIGHT).items():
        globals()[name] = QColor(hexv)


def system_is_dark():
    app = QApplication.instance()
    if app is not None:
        scheme = app.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return True
        if scheme == Qt.ColorScheme.Light:
            return False
    try:                                    # macOS fallback
        import subprocess
        r = subprocess.run(
            ["defaults", "read", "-g", "AppleInterfaceStyle"],
            capture_output=True, text=True, timeout=1)
        return r.stdout.strip() == "Dark"
    except Exception:
        return True


def lerp(a, b, t):
    return a + (b - a) * t


def smooth_anim(parent, ms=280):
    a = QVariantAnimation(parent)
    a.setDuration(ms)
    a.setEasingCurve(QEasingCurve.InOutCubic)
    return a


# ----------------------------------------------------------------------------
# Wireframe pane: rounded card with dashed outline, optional inner canvas
# ----------------------------------------------------------------------------
class Pane(QWidget):
    """Flat pane; selected corners rounded so the body reads as one card."""

    def __init__(self, radius=0, parent=None, color_key="C_PANE"):
        super().__init__(parent)
        self.corners = set()
        self.radius = radius
        self.color_key = color_key          # palette name, resolved at paint time

    def set_corners(self, corners):
        corners = set(corners)
        if corners != self.corners:
            self.corners = corners
            self.update()

    def _path(self):
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        r = min(self.radius, rect.width() / 2, rect.height() / 2)
        if r <= 0:
            path = QPainterPath()
            path.addRect(rect)
            return path
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        tl = Qt.TopLeftCorner in self.corners
        tr = Qt.TopRightCorner in self.corners
        bl = Qt.BottomLeftCorner in self.corners
        br = Qt.BottomRightCorner in self.corners
        path = QPainterPath()
        path.moveTo(x + (r if tl else 0), y)
        path.lineTo(x + w - (r if tr else 0), y)
        if tr:
            path.arcTo(x + w - 2 * r, y, 2 * r, 2 * r, 90, -90)
        path.lineTo(x + w, y + h - (r if br else 0))
        if br:
            path.arcTo(x + w - 2 * r, y + h - 2 * r, 2 * r, 2 * r, 0, -90)
        path.lineTo(x + (r if bl else 0), y + h)
        if bl:
            path.arcTo(x, y + h - 2 * r, 2 * r, 2 * r, 270, -90)
        path.lineTo(x, y + (r if tl else 0))
        if tl:
            path.arcTo(x, y, 2 * r, 2 * r, 180, -90)
        path.closeSubpath()
        return path

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillPath(self._path(), QBrush(globals()[self.color_key]))


# ----------------------------------------------------------------------------
# Straight 1px divider line between panes
# ----------------------------------------------------------------------------
class Divider(QWidget):
    """Invisible 1px drag strip between panes — no visible line, the panes
    stay divided by their edge. Drag resizes only the pane it borders; the
    centre pane absorbs the difference. Collapses to zero width when its
    pane is closed."""

    DIV_W = 9                                # invisible grab strip width

    def __init__(self, slot, shell, parent=None):
        super().__init__(parent)
        self.slot = slot                    # pane it borders; hides when that pane closes
        self.shell = shell
        self.press_x = None
        self.setFixedWidth(self.DIV_W)             # invisible grab strip
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setCursor(Qt.SplitHCursor)
        self.hide()

    def sync(self):
        # overlay strip: visible only while its pane is open; real geometry
        # is set by the shell's _place_dividers()
        self.setVisible(self.slot.width() > 1)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.slot.width() > 1:
            self.press_x = e.globalPosition().x()
            self.grabMouse()
            self.shell._begin_resize(self)

    def mouseMoveEvent(self, e):
        if self.press_x is not None:
            self.shell._resize_by(self, e.globalPosition().x() - self.press_x)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.press_x = None
            self.releaseMouse()

    # no paintEvent: fully invisible, just an invisible drag handle


# ----------------------------------------------------------------------------
# The railing: one track, labels on it, one pill gliding under the active label
# ----------------------------------------------------------------------------
class Railing(QWidget):
    currentChanged = Signal(int)
    H = 31
    PAD = 4
    HPAD = 20

    def __init__(self, labels, parent=None):
        super().__init__(parent)
        self.labels = labels
        self.current = 0
        self.hover = -1
        self.pos_f = 0.0          # animated "fractional index" of the pill
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(self.H)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._font = QFont(self.font())
        self._font.setPointSizeF(9.5)
        self._font.setWeight(QFont.Medium)
        self._anim = smooth_anim(self, 320)
        self._anim.setEasingCurve(QEasingCurve.OutQuart)
        self._anim.valueChanged.connect(self._on_anim)
        self._w_anim = smooth_anim(self, 240)
        self._w_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._w_anim.valueChanged.connect(lambda v: self.setFixedWidth(int(v)))
        self._visible = len(labels)
        w = self._item_rects()[-1].right() + self.PAD
        self.setFixedWidth(int(w))

    def _widths(self):
        fm = QFontMetrics(self._font)
        return [fm.horizontalAdvance(t) + self.HPAD * 2 for t in self.labels]

    def set_available(self, avail: int) -> None:
        """Fit as many leading tabs as `avail` px allows; the rest hide."""
        widths = self._widths()
        avail = max((widths[0] if widths else 0) + self.PAD, avail)
        total, n = 0.0, 0
        for w in widths:
            if total + w + self.PAD <= avail or n == 0:
                total += w
                n += 1
            else:
                break
        self._visible = n
        new_w = int(total + self.PAD)
        if new_w != self.width():
            self._w_anim.stop()
            self._w_anim.setStartValue(float(self.width()))
            self._w_anim.setEndValue(float(new_w))
            self._w_anim.start()
        self.update()

    # -- geometry
    def _item_rects(self):
        fm = QFontMetrics(self._font)
        x, rects = self.PAD, []
        for t in self.labels[: self._visible]:
            w = fm.horizontalAdvance(t) + self.HPAD * 2
            rects.append(QRectF(x, self.PAD, w, self.H - self.PAD * 2))
            x += w
        return rects

    def _pill_rect(self):
        rects = self._item_rects()
        i = max(0, min(len(rects) - 1, int(math.floor(self.pos_f))))
        j = min(len(rects) - 1, i + 1)
        t = min(1.0, max(0.0, self.pos_f - i))
        l = lerp(rects[i].left(), rects[j].left(), t)
        r = lerp(rects[i].right(), rects[j].right(), t)
        return QRectF(l, rects[0].top(), r - l, rects[0].height())

    # -- interaction
    def _index_at(self, pt):
        for i, r in enumerate(self._item_rects()):
            if r.contains(pt):
                return i
        return -1

    def mouseMoveEvent(self, e):
        h = self._index_at(e.position())
        if h != self.hover:
            self.hover = h
            self.update()

    def leaveEvent(self, _):
        self.hover = -1
        self.update()

    def mousePressEvent(self, e):
        i = self._index_at(e.position())
        if i >= 0 and e.button() == Qt.LeftButton:
            self.setCurrent(i)

    def setCurrent(self, i):
        if i == self.current:
            return
        self.current = i
        self._anim.stop()
        self._anim.setStartValue(float(self.pos_f))
        self._anim.setEndValue(float(i))
        self._anim.start()
        self.currentChanged.emit(i)

    def _on_anim(self, v):
        self.pos_f = float(v)
        self.update()

    # -- painting
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        full = QRectF(self.rect())
        p.setBrush(C_TRACK)
        p.drawRoundedRect(full, full.height() / 2, full.height() / 2)

        pill = self._pill_rect()
        p.setBrush(C_PILL)
        p.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)

        p.setFont(self._font)
        for i, r in enumerate(self._item_rects()):
            # colour fades with how close the pill is to this item
            closeness = max(0.0, 1.0 - abs(self.pos_f - i))
            base = C_HOVER if i == self.hover else C_MUTED
            col = QColor(
                int(lerp(base.red(), C_TEXT.red(), closeness)),
                int(lerp(base.green(), C_TEXT.green(), closeness)),
                int(lerp(base.blue(), C_TEXT.blue(), closeness)),
            )
            p.setPen(col)
            p.drawText(r, Qt.AlignCenter, self.labels[i])


# ----------------------------------------------------------------------------
# Small painted round buttons
# ----------------------------------------------------------------------------
class Dot(QWidget):
    clicked = Signal()

    def __init__(self, color, parent=None):
        super().__init__(parent)
        self.color = QColor(color)
        self.setFixedSize(14, 14)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self.color)
        p.drawEllipse(self.rect())

    def mouseReleaseEvent(self, e):
        if self.rect().contains(e.position().toPoint()):
            self.clicked.emit()


class SideToggle(QWidget):
    """Round button with a 'sidebar' icon (left or right) drawn by hand."""
    toggled = Signal(bool)

    def __init__(self, side="left", parent=None):
        super().__init__(parent)
        self.side = side
        self.on = True
        self.hover = False
        self.setFixedSize(20, 20)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)

    def enterEvent(self, _):
        self.hover = True
        self.update()

    def leaveEvent(self, _):
        self.hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if self.rect().contains(e.position().toPoint()):
            self.on = not self.on
            self.update()
            self.toggled.emit(self.on)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)

        col = C_MUTED                       # neutral gray, no highlight
        icon = QRectF(0, 0, 12, 9)
        icon.moveCenter(QPointF(self.width() / 2, self.height() / 2))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(col, 1.5))
        p.drawRoundedRect(icon, 3, 3)
        x = icon.left() + 6 if self.side == "left" else icon.right() - 6
        p.drawLine(QPointF(x, icon.top() + 1), QPointF(x, icon.bottom() - 1))
        if self.on:                                    # filled sidebar when open
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            w = 5
            if self.side == "left":
                fill = QRectF(icon.left() + 2, icon.top() + 2, w, icon.height() - 4)
            else:
                fill = QRectF(icon.right() - 2 - w, icon.top() + 2, w, icon.height() - 4)
            p.drawRoundedRect(fill, 1.5, 1.5)


class ExpandToggle(QWidget):
    """Round 'expand' button (four corner brackets) — toggles the right
    panel between its normal width and fully expanded over the body."""
    toggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.on = False
        self.hover = False
        self.setFixedSize(20, 20)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)

    def enterEvent(self, _):
        self.hover = True
        self.update()

    def leaveEvent(self, _):
        self.hover = False
        self.update()

    def mouseReleaseEvent(self, e):
        if self.rect().contains(e.position().toPoint()):
            self.on = not self.on
            self.update()
            self.toggled.emit(self.on)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)

        col = C_MUTED                       # neutral gray, no highlight
        icon = QRectF(0, 0, 12, 9)
        icon.moveCenter(QPointF(self.width() / 2, self.height() / 2))
        l, t, r, b = icon.left(), icon.top(), icon.right(), icon.bottom()
        a = 2.2
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(col, 1.5))
        # four corner brackets pointing outward = "expand to fill"
        for cx, cy, sx, sy in ((l, t, 1, 1), (r, t, -1, 1),
                               (l, b, 1, -1), (r, b, -1, -1)):
            p.drawLine(QPointF(cx, cy + sy * a), QPointF(cx, cy))
            p.drawLine(QPointF(cx, cy), QPointF(cx + sx * a, cy))


# ----------------------------------------------------------------------------
# Retractable slot: animates its width; the pane inside fills the slot and
# squishes during the slide (empty wireframe, so reflow is invisible).
# ----------------------------------------------------------------------------
class Slot(QWidget):
    def __init__(self, full_width, parent=None):
        super().__init__(parent)
        self.open_w = full_width
        self.pane = Pane(R_INNER, parent=self)
        self.setFixedWidth(full_width)
        self._anim = smooth_anim(self, 300)
        self._anim.valueChanged.connect(lambda v: self.setFixedWidth(int(v)))

    def resizeEvent(self, _):
        self.pane.setGeometry(0, 0, self.width(), self.height())

    def set_width(self, w):
        self._anim.stop()
        w = int(w)
        if w > 0:
            self.open_w = w
        self.setFixedWidth(w)

    def setOpen(self, open_):
        self._anim.stop()
        self._anim.setStartValue(self.width())
        self._anim.setEndValue(self.open_w if open_ else 0)
        self._anim.start()


# ----------------------------------------------------------------------------
# Top bar (drag to move, double-click to maximise)
# ----------------------------------------------------------------------------
class TopBar(QWidget):
    def __init__(self, win, tabs, parent=None):
        super().__init__(parent)
        self.win = win
        self.setFixedHeight(31)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 0, 8, 0)
        lay.setSpacing(8)

        # left cluster (window dots + drawer toggle) grouped so its width can
        # be mirrored on the right, keeping the rail centred in the full bar
        left = QWidget()
        ll = QHBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(8)

        try:
            try:
                from .traffic_lights import TrafficLights
            except ImportError:
                from components.traffic_lights import TrafficLights
            self.lights = TrafficLights(left)
            self.lights.bind(win, zoom="maximize")
            ll.addWidget(self.lights)
        except Exception:                       # component unavailable -> dots
            for colour, fn in (("#ff5f57", win.close),
                               ("#febc2e", win.showMinimized),
                               ("#28c840", self.toggle_max)):
                d = Dot(colour)
                d.clicked.connect(fn)
                ll.addWidget(d)

        ll.addSpacing(8)
        self.left_toggle = SideToggle("left")
        ll.addWidget(self.left_toggle)
        lay.addWidget(left)

        # fixed thin gap, never stretches: all spare width collects at right
        self.rail = Railing(tabs)
        lay.addStretch(1)
        lay.addWidget(self.rail)
        lay.addStretch(1)
        left_w = left.sizeHint().width()
        if left_w <= 0:
            left_w = 118
        self._left_w = left_w
        lay.addItem(QSpacerItem(
            left_w, left_w, QSizePolicy.Fixed, QSizePolicy.Fixed))
        self.rail.set_available(self.width() - 2 * left_w - 48)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.rail.set_available(self.width() - 2 * self._left_w - 48)

    def toggle_max(self):
        self.win.showNormal() if self.win.isMaximized() else self.win.showMaximized()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.win.windowHandle():
            self.win.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, _):
        self.toggle_max()


# ----------------------------------------------------------------------------
# Settings pull page: slides in over the body from the right edge
# ----------------------------------------------------------------------------
class SettingsOverlay(QWidget):
    """Pull page: slides in over the body's right edge; parked off-window
    when closed. `t` goes 0 (closed) -> 1 (open)."""
    W = 400

    def __init__(self, shell, parent=None):
        super().__init__(parent or shell)
        self.shell = shell
        self.page = None
        self._open = False
        self._t = 0.0
        self._anim = smooth_anim(self, 280)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(lambda v: self._place(float(v)))
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.hide()

    # -- geometry ---------------------------------------------------------
    def _body_rect(self):
        p = self.shell.main.mapTo(self.shell, QPoint(0, 0))
        right = self.shell.panel.mapTo(
            self.shell, QPoint(self.shell.panel.width(), 0)).x() \
            if self.shell.panel.width() > 1 else p.x() + self.shell.main.width()
        return p.x(), p.y(), right - p.x(), self.shell.main.height()

    def _closed_x(self):
        return self.shell.width() - 12

    def _place(self, t):
        self._t = t
        x, y, w, h = self._body_rect()
        self.setGeometry(int(self._closed_x() - t * self.W), y,
                         self.W, h)
        if self.page is not None:
            self.page.setGeometry(8, 8, self.W - 16, h - 16)

    def set_page(self, w):
        self.page = w
        w.setParent(self)
        self._place(self._t)

    # -- open / close -----------------------------------------------------
    def setOpen(self, open_):
        open_ = bool(open_)
        if open_ == self._open:
            return
        self._open = open_
        self._anim.stop()
        self._anim.setStartValue(self._t)
        self._anim.setEndValue(1.0 if open_ else 0.0)
        self.show()
        self.raise_()
        self._anim.start()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(C_WINDOW_EDGE, 1))
        p.setBrush(C_PANE)
        p.drawRoundedRect(r, R_INNER, R_INNER)


# ----------------------------------------------------------------------------
# Settings window: independent frameless window hosting the v4 SettingsPage
# ----------------------------------------------------------------------------
class SettingsWin(QWidget):
    def __init__(self, shell, page):
        super().__init__()
        self.shell = shell
        self.setWindowTitle("Settings")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(920, 640)
        self.setMinimumSize(560, 400)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(GAP)

        bar = QWidget()
        bar.setFixedHeight(36)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(4, 0, 4, 0)
        close = Dot("#ff5f57")
        close.clicked.connect(self.close)
        bl.addWidget(close)
        bl.addStretch(1)
        root.addWidget(bar)

        lay = QVBoxLayout()
        lay.setContentsMargins(4, 0, 4, 0)
        lay.addWidget(page)
        root.addLayout(lay, 1)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(C_WINDOW_EDGE, 1))
        p.setBrush(C_WINDOW)
        p.drawRoundedRect(r, R_WINDOW, R_WINDOW)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()

    def closeEvent(self, e):
        if self.shell.top.rail.current == len(self.shell.TABS) - 1:
            self.shell.top.rail.setCurrent(0)
        super().closeEvent(e)


# ----------------------------------------------------------------------------
# Window
# ----------------------------------------------------------------------------
class Shell(QWidget):
    TABS = ["Home", "Design", "Components", "Fonts", "Build", "Review",
            "VRIE", "Settings"]

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Rama Shell")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(1280, 800)
        self.setMinimumSize(760, 480)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 12)
        root.setSpacing(GAP)

        self.top = TopBar(self, self.TABS)
        root.addWidget(self.top)

        body = QHBoxLayout()
        body.setSpacing(0)
        root.addLayout(body, 1)

        self.drawer = Slot(240)
        self.main = Pane(R_INNER)
        self.panel = Slot(300)

        # right-panel toggle: floats at the top-right of whichever pane is
        # currently rightmost (main when panel closed, panel when open)
        self.panel_toggle = SideToggle("right")
        self.panel_toggle.setParent(self)
        self.panel_toggle.show()

        # expand button sits just left of the drawer toggle: fully expands
        # the right panel over the whole body (main collapses to zero)
        self.panel_expand = ExpandToggle()
        self.panel_expand.setParent(self)
        self._panel_expanded = False
        self._panel_saved_w = self.panel.open_w
        # slide-in/out from the right edge: _expand_shown tracks the logical
        # state, the animation only runs on transitions
        self._expand_shown = False
        self._expand_target = QPoint()
        self._expand_anim = smooth_anim(self.panel_expand, 240)
        self._expand_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._expand_anim.valueChanged.connect(
            lambda v: self.panel_expand.move(
                int(v), self._expand_target.y()))
        self._expand_anim.finished.connect(self._expand_anim_done)
        self._slide_anim = None

        self.div1 = Divider(self.drawer, self, parent=self)
        self.div2 = Divider(self.panel, self, parent=self)
        body.addWidget(self.drawer)
        body.addWidget(self.main, 1)
        body.addWidget(self.panel)

        self.top.left_toggle.toggled.connect(self._toggle_drawer)
        self.panel_toggle.toggled.connect(self._toggle_panel)
        self.panel_expand.toggled.connect(self._toggle_panel_expand)
        self.top.rail.currentChanged.connect(self._tab_changed)

        for slot, div in ((self.drawer, self.div1), (self.panel, self.div2)):
            slot._anim.valueChanged.connect(
                lambda _v, d=div: self._on_slot_anim(d))
            slot._anim.finished.connect(
                lambda d=div: self._on_slot_anim(d))

        # start: left drawer + centre open, right panel closed
        self.panel.setFixedWidth(0)
        self.panel_toggle.on = False
        self.panel_toggle.update()

        self._sync_corners()
        self.div1.sync()
        self.div2.sync()
        QTimer.singleShot(0, self._place_dividers)
        QTimer.singleShot(0, self._place_panel_toggle)

        self._dark = system_is_dark()
        apply_palette(self._dark)
        self._theme_timer = QTimer(self)
        self._theme_timer.setInterval(2000)
        self._theme_timer.timeout.connect(self._check_theme)
        self._theme_timer.start()

        self._setup_v4()

        self._grip = QSizeGrip(self)
        self._grip.setFixedSize(14, 14)

        # universal context panel: every text widget gets the designed menu
        try:
            from .context_panel import install_app_context
            install_app_context(self)
        except Exception:
            pass

        # styled squircle hover tips on every widget
        try:
            from .tool_tips import install_hover_tips
            install_hover_tips()
        except Exception:
            pass

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if getattr(self, "_geo_restored", False):
            return
        self._geo_restored = True
        prefs = getattr(self, "v4_prefs", None)
        if prefs is not None:
            try:
                prefs.restore_geometry(self)
            except Exception:
                pass

    def closeEvent(self, event):  # noqa: N802
        prefs = getattr(self, "v4_prefs", None)
        if prefs is not None:
            try:
                prefs.save_geometry(self)
                prefs.sync()
            except Exception:
                pass
        super().closeEvent(event)

    def _toggle_drawer(self, on):
        self.drawer.setOpen(on)

    def _toggle_panel(self, on):
        if not on and self._panel_expanded:
            # closing while expanded: restore main, panel animates to zero
            self._stop_slide()
            self._panel_expanded = False
            self.panel_expand.on = False
            self.panel_expand.update()
            self.panel.open_w = self._panel_saved_w
            self.main.setMinimumWidth(0)
            self.main.setMaximumWidth(16777215)
        self.panel.setOpen(on)
        self._sync_corners()
        self.div1.sync()
        self.div2.sync()
        self._place_dividers()
        self._place_panel_toggle()

    def _toggle_panel_expand(self, on):
        self._set_panel_expanded(on)

    def _set_panel_expanded(self, on):
        if on == self._panel_expanded:
            return
        self._panel_expanded = on
        self.panel_expand.on = on
        self.panel_expand.update()
        if on:
            self._panel_saved_w = self.panel.open_w
            self.panel.open_w = self._panel_full_width()
            # drive panel + main widths in lockstep: panel's right edge
            # stays anchored while its left edge slides max to the left
            # and the centre pane slides out from behind to zero
            self._slide_from = (self.panel.width(), self.main.width())
            self._slide_to = self.panel.open_w
            self._stop_slide()
            self._slide_anim = smooth_anim(self, 300)
            self._slide_anim.setEasingCurve(QEasingCurve.InOutCubic)
            self._slide_anim.valueChanged.connect(self._slide_tick)
            self._slide_anim.finished.connect(self._slide_done)
            self._slide_anim.setStartValue(0.0)
            self._slide_anim.setEndValue(1.0)
            self.main.setFixedWidth(self._slide_from[1])
            self._slide_anim.start()
        else:
            self._stop_slide()
            self.panel.open_w = self._panel_saved_w
            if self.panel.width() > 1:
                self.panel.setOpen(True)             # slides back
            self.main.setMinimumWidth(0)
            self.main.setMaximumWidth(16777215)
        self._sync_corners()
        self.div1.sync()
        self.div2.sync()
        self._place_dividers()
        self._place_panel_toggle()

    def _panel_full_width(self):
        # body width minus the root layout's side margins and the left
        # drawer; dividers are overlays and take no layout space
        body_w = self.width() - 24
        return max(self.MIN_SIDE, int(body_w - self.drawer.width()))

    # -- expand slide: panel grows while main shrinks, right edge anchored --
    def _stop_slide(self):
        if self._slide_anim is not None:
            self._slide_anim.stop()
            self._slide_anim = None

    def _slide_tick(self, v):
        t = float(v)
        p0, m0 = self._slide_from
        self.panel.set_width(int(lerp(p0, self._slide_to, t)))
        self.main.setFixedWidth(int(lerp(m0, 0, t)))
        self._place_dividers()
        self._place_panel_toggle()

    def _slide_done(self):
        self._slide_anim = None
        self.panel.set_width(self._slide_to)
        self.main.setFixedWidth(0)          # pinned; exit paths unpin it
        self._sync_corners()
        self._place_dividers()
        self._place_panel_toggle()

    def _tab_changed(self, i):
        self.main.update()          # hook: swap your page content per tab here
        if hasattr(self, "v4_stack"):
            self.v4_stack.setCurrentIndex(i)
        if i == len(self.TABS) - 1:
            self._open_settings()

    # =========================================================================
    # Rama Shell v4 integration: prefs, themes, settings, nav, widgets
    # =========================================================================
    def _setup_v4(self):
        if not V4_OK:
            return
        try:
            self.v4_prefs = _V4Prefs("Rama", "Shell5")
            self.v4_ui = _V4UIStyle(self.v4_prefs)
            _v4_runtime.set_current(prefs=self.v4_prefs, ui=self.v4_ui)
            self.v4_ui.set_scope(None)          # app-wide: covers settings window too
            self.v4_ui.apply()
            # per-window context, same as v4 AppShell does for its windows
            _v4_runtime.bind_window(
                self, prefs=self.v4_prefs, ui=self.v4_ui, primary=True)
        except Exception:
            return

        # -- theme bridge: v4 theme choice drives the v5 palette -------------
        try:
            self.v4_prefs.changed.connect(self._sync_v5_theme)
            self._sync_v5_theme()
        except Exception:
            pass

        # -- left drawer: ONE monolist tree (pages + pinned + recents) -------
        # apps may replace it entirely via _drawer_custom_widget()
        _custom_drawer = None
        try:
            _hook = getattr(self, "_drawer_custom_widget", None)
            if _hook is not None:
                _custom_drawer = _hook()
        except Exception:
            _custom_drawer = None
        try:
            from .rounded_list import RoundedListView, CardItemDelegate
        except Exception:
            RoundedListView = None
        if _custom_drawer is not None:
            try:
                dlay = QVBoxLayout(self.drawer.pane)
                dlay.setContentsMargins(8, 8, 8, 8)
                dlay.setSpacing(0)
                dlay.addWidget(_custom_drawer, 1)
                self.drawer.pane.setLayout(dlay)
            except Exception:
                pass
        elif RoundedListView is not None:
            try:
                tree = RoundedListView(self.drawer.pane)
                tree.setItemDelegate(CardItemDelegate(tree))
                tree.setStyleSheet(
                    "QListView { border: none; outline: none;"
                    " background: transparent; }")
                tree.viewport().setStyleSheet("background: transparent;")
                tree.viewport().setAutoFillBackground(False)
                tree.add_option("Pages", enabled=False)
                for label, i in self._drawer_page_entries():
                    tree.add_option(label, subtitle="", data=("tab", i))
                pinned = self._drawer_pinned_entries()
                if pinned:
                    tree.add_option("Pinned", enabled=False)
                    for label, i in pinned:
                        tree.add_option(label, subtitle="pinned",
                                        data=("tab", i))
                recents = self._drawer_recent_entries()
                if recents:
                    tree.add_option("Recents", enabled=False)
                    for label in recents:
                        tree.add_option(label, subtitle="recent",
                                        data=("tab", 0))

                def _tree_nav(_row, _t=tree):
                    idx = _t.currentIndex()
                    d = idx.data(Qt.UserRole) if idx.isValid() else None
                    if isinstance(d, tuple) and d[0] == "tab":
                        self.top.rail.setCurrent(int(d[1]))
                tree.currentRowChanged.connect(_tree_nav)

                lay = QVBoxLayout(self.drawer.pane)
                lay.setContentsMargins(8, 8, 8, 8)
                lay.setSpacing(0)
                lay.addWidget(tree, 1)
                self.drawer.pane.setLayout(lay)
            except Exception:
                pass

        # -- main: one v4-powered page per rail tab ---------------------------
        try:
            self.v4_stack = QStackedWidget()
            self.v4_stack.setStyleSheet("background: transparent;")
            for i, tab in enumerate(self.TABS):
                page = self._v4_page(tab)
                page.setStyleSheet("background: transparent;")
                self.v4_stack.addWidget(page)
            lay = QVBoxLayout(self.main)
            lay.setContentsMargins(12, 12, 12, 12)
            lay.addWidget(self.v4_stack)
            self.main.setLayout(lay)
        except Exception:
            pass

        # -- settings: independent frameless window (opened via Settings tab) -
        try:
            self.settings_page = _V4SettingsPage(self.v4_prefs, self.v4_ui)
            try:
                self.settings_page.add_section(
                    "Shell",
                    "V5 integration fields persisted through v4 prefs.",
                    fields=[
                        _v4.Toggle("v5_demo_toggle", "Demo toggle", default=False),
                        _v4.Number("v5_demo_number", "Demo number",
                                   default=5, lo=0, hi=100),
                        _v4.Choice("v5_demo_choice", "Demo choice",
                                   options=[("One", 1), ("Two", 2)]),
                    ],
                )
            except Exception:
                pass
        except Exception:
            pass
        self._settings_win = None

        # native shortcuts: Ctrl maps to Cmd on macOS
        # -- right panel: inspector monolist ----------------------------------
        try:
            if RoundedListView is not None:
                side = RoundedListView(self.panel.pane)
                side.setItemDelegate(CardItemDelegate(side))
                side.setStyleSheet(
                    "QListView { border: none; outline: none;"
                    " background: transparent; }")
                side.viewport().setStyleSheet("background: transparent;")
                side.viewport().setAutoFillBackground(False)
                for label, sub in self._inspector_entries():
                    side.add_option(label, subtitle=sub or "")
                play = QVBoxLayout(self.panel.pane)
                play.setContentsMargins(8, 8, 8, 8)
                play.setSpacing(0)
                play.addWidget(side, 1)
                self.panel.pane.setLayout(play)
        except Exception:
            pass
        for key, fn in (
            ("Ctrl+Q", QApplication.instance().quit),
            ("Ctrl+W", self.close),
            ("Ctrl+M", self.showMinimized),
            ("Ctrl+,", self._open_settings),
        ):
            try:
                sc = QShortcut(QKeySequence(key), self)
                sc.setContext(Qt.ShortcutContext.WindowShortcut)
                sc.activated.connect(fn)
            except Exception:
                pass

    def _open_settings(self):
        if getattr(self, "settings_page", None) is None:
            return
        if self._settings_win is None:
            self._settings_win = SettingsWin(self, self.settings_page)
            try:
                _v4_runtime.bind_window(
                    self._settings_win, prefs=self.v4_prefs, ui=self.v4_ui)
            except Exception:
                pass
        self._settings_win.show()
        self._settings_win.raise_()
        self._settings_win.activateWindow()

    def _v4_nav(self, key):
        if key == "panel":
            if not self.panel_toggle.on:
                self._toggle_panel(True)
            return
        try:
            idx = int(key)
            if 0 <= idx < len(self.TABS):
                self.top.rail.setCurrent(idx)
        except (TypeError, ValueError):
            pass

    def _drawer_page_entries(self):
        return [(t, i) for i, t in enumerate(self.TABS)]

    def _drawer_pinned_entries(self):
        return [("Main workspace", 0), ("Components", 2), ("Theme lab", 1)]

    def _drawer_recent_entries(self):
        return ["Untitled page", "Draft layout", "Shell v4"]

    def _inspector_entries(self):
        return [("Notes", ""), ("Tags", ""), ("Collections", ""),
                ("Research questions", "4 open"),
                ("Key claims", "12 tracked"),
                ("Follow-ups", "2 pending")]

    def _v4_page(self, tab):
        if tab == "Home":
            return self._home_page()
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(10)
        title = QLabel(tab)
        title.setStyleSheet(
            "font-size: 20px; font-weight: 600; background: transparent;")
        lay.addWidget(title)
        sub = QLabel(
            f"{tab} page — powered by rama_shell_v5 widgets, "
            "prefs and themes inside the v5 frame.")
        sub.setWordWrap(True)
        sub.setStyleSheet("background: transparent;")
        lay.addWidget(sub)
        if tab == "Components":
            return self._components_page()
        if tab == "Fonts":
            return self._fonts_page()
        if tab == "VRIE":
            return self._vrie_page()
        if tab == "Settings":
            btn = QLabel("Settings live in the independent window — "
                         "click the Settings tab to open it.")
            btn.setWordWrap(True)
            btn.setStyleSheet("background: transparent;")
            lay.addWidget(btn)
            lay.addStretch(1)
        else:
            lay.addStretch(1)
        return w

    # -- theme bridge: the active v4 theme's colours drive the whole v5
    #    palette, so every v4 theme fully reskins this shell ---------------
    _V4_TO_V5 = {
        "C_WINDOW": "window", "C_WINDOW_EDGE": "border",
        "C_PANE": "card", "C_WIRE": "border",
        "C_TRACK": "sidebar", "C_PILL": "accent",
        "C_TEXT": "text", "C_MUTED": "muted", "C_HOVER": "hover",
    }

    def _fonts_page(self):
        """Font browser + context-panel showcase."""
        from .font_browser import FontBrowser
        from .context_panel import install_text_context
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(8, 8, 8, 8)
        note = QLabel("Right-click the text field for the context panel — "
                      "select text first for the selection actions.")
        note.setWordWrap(True)
        note.setStyleSheet("background: transparent;")
        lay.addWidget(note)
        edit = QPlainTextEdit()
        edit.setPlaceholderText("Sample text — right-click me")
        edit.setPlainText("The quick brown fox jumps over the lazy dog.\n"
                          "https://doc.qt.io/\nhello@example.com")
        edit.setMaximumHeight(120)
        install_text_context(edit)
        lay.addWidget(edit)
        browser = FontBrowser()
        lay.addWidget(browser, 1)
        return wrap

    # -- Home page: functional TFCC Studio workspace (real tfcc core) -------
    def _home_page(self):
        """Working TFCC Home demo: Fetch/Clean/Cite run the real tfcc core."""
        from PySide6.QtWidgets import (QComboBox, QLabel, QLineEdit,
                                       QPlainTextEdit, QPushButton,
                                       QSplitter, QToolButton)
        wrap = QWidget()
        lay = QVBoxLayout(wrap)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        self._demo_doc = None
        # fetch row — mirrors TFCC Home: source, Fetch, preset, citation style
        row = QHBoxLayout()
        row.setSpacing(8)
        src = QLineEdit()
        src.setPlaceholderText(
            "YouTube or video URL, web page, file, feed — or paste text below")
        src.returnPressed.connect(self._demo_fetch)
        self._demo_src = src
        row.addWidget(src, 1)
        paste_btn = QPushButton("Paste")
        paste_btn.setToolTip("Paste text from the clipboard into the address field")
        paste_btn.clicked.connect(self._demo_paste)
        self._demo_paste_btn = paste_btn
        row.addWidget(paste_btn)
        fetch_btn = QPushButton("Fetch")
        fetch_btn.clicked.connect(self._demo_fetch)
        row.addWidget(fetch_btn)
        preset = QComboBox()
        try:
            from tfcc.pipeline import PRESETS
            preset.addItems(["auto"] + sorted(PRESETS))
        except Exception:  # noqa: BLE001
            preset.addItems(["auto", "default", "youtube-auto", "lecture",
                             "podcast", "article", "wikipedia",
                             "wikipedia_auto_2", "code_auto_01", "news_auto_01",
                             "recipe_auto_01", "procedure_auto_01"])
        preset.setToolTip("Cleaning preset")
        self._demo_preset = preset
        row.addWidget(preset)
        style = QComboBox()
        style.addItems(["APA", "MLA", "Chicago", "IEEE", "Vancouver"])
        style.setToolTip("Citation style")
        self._demo_style = style
        row.addWidget(style)
        lay.addLayout(row)
        self._demo_status_label = QLabel("")
        self._demo_status_label.setObjectName("fieldHint")
        self._demo_status_label.setWordWrap(True)
        lay.addWidget(self._demo_status_label)

        # action row — mirrors TFCC Home: Markdown toggle + all actions
        acts = QHBoxLayout()
        acts.setSpacing(8)
        self._demo_md_cb = QPushButton("Markdown")
        self._demo_md_cb.setCheckable(True)
        self._demo_md_cb.setChecked(True)
        self._demo_md_cb.setToolTip("Show cleaned text as rich markdown")
        self._demo_md_cb.clicked.connect(self._demo_markdown_toggle)
        acts.addWidget(self._demo_md_cb)
        for label, fn in (("Clean", self._demo_clean),
                          ("Copy", self._demo_copy),
                          ("Save", self._demo_save)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            acts.addWidget(b)
        acts.addStretch(1)
        lay.addLayout(acts)

        split = QSplitter(Qt.Horizontal)
        raw = QPlainTextEdit()
        raw.setPlaceholderText("Raw text appears here after Fetch…")
        raw.setReadOnly(True)
        cleaned = QPlainTextEdit()
        cleaned.setPlaceholderText("Cleaned output appears here…")
        cleaned.setReadOnly(False)
        cleaned.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self._demo_raw = raw
        self._demo_cleaned = cleaned
        split.addWidget(raw)
        split.addWidget(cleaned)
        split.setSizes([480, 480])
        lay.addWidget(split, 1)

        stats = QHBoxLayout()
        self._demo_stats = QLabel("Cleaned text — 0 words · ~0 min")
        stats.addWidget(self._demo_stats)
        stats.addStretch(1)
        eye = QToolButton()
        eye.setText("👁")
        eye.setFixedSize(26, 26)
        eye.setToolTip("Open in Viewer")
        eye.clicked.connect(self._demo_open_viewer)
        stats.addWidget(eye)
        self._demo_eye = eye
        self._demo_update_btn = QPushButton("Update")
        self._demo_update_btn.setFixedHeight(26)
        self._demo_update_btn.setToolTip(
            "Push edited cleaned text to the Viewer and stats")
        self._demo_update_btn.clicked.connect(self._demo_update)
        stats.addWidget(self._demo_update_btn)
        lay.addLayout(stats)
        return wrap

    # -- Home demo actions (real tfcc core) ------------------------------------
    def _demo_status(self, msg: str) -> None:
        status_label = getattr(self, "_demo_status_label", None)
        if status_label is not None:
            status_label.setText(msg)
        try:
            self.set_status(msg, 4000)
        except Exception:  # noqa: BLE001
            pass

    def _demo_paste(self) -> None:
        clipboard = QApplication.clipboard()
        mime_data = clipboard.mimeData()
        if mime_data is None or not mime_data.hasText():
            self._demo_status("Clipboard is empty or does not contain text.")
            return
        text = clipboard.text().strip()
        if not text:
            self._demo_status("Clipboard contains no text.")
            return
        self._demo_src.setText(text)
        self._demo_src.setFocus()
        self._demo_src.setCursorPosition(len(text))
        self._demo_status("Pasted text from clipboard.")

    def _demo_fetch(self) -> None:
        src = self._demo_src.text().strip()
        if not src:
            src = (self._demo_doc.extra.get("raw_envelope")
                   if self._demo_doc else "") or ""
        if not src:
            self._demo_status("Paste a URL, transcript, or note first")
            return
        self._demo_status("Fetching…")
        try:
            from tfcc import session as tfcc_session
            doc = tfcc_session.fetch_document(src)
            self._demo_doc = doc
            self._demo_raw.setPlainText(
                doc.extra.get("raw_text") or doc.text)
            self._demo_cleaned.setPlainText(doc.text)
            self._demo_update_stats()
            self._demo_status(f"Fetched: {doc.title or src}")
        except Exception as exc:  # noqa: BLE001
            self._demo_status(f"Fetch failed: {exc}")

    def _demo_clean(self) -> None:
        doc = self._demo_doc
        if doc is None:
            # ad-hoc text: clean whatever is in the raw pane
            raw = self._demo_raw.toPlainText().strip()
            if not raw:
                self._demo_status("Nothing to clean — Fetch or paste text first")
                return
            from tfcc.model import Block, Document
            doc = Document(title="Demo document",
                           blocks=[Block(kind="paragraph", text=raw)])
            self._demo_doc = doc
        preset = self._demo_preset.currentText()
        preset = "default" if preset in ("", "auto") else preset
        try:
            from tfcc import session as tfcc_session
            tfcc_session.clean_in_place(doc, preset=preset)
            self._demo_cleaned.setPlainText(doc.text)
            self._demo_update_stats()
            self._demo_status(f"Cleaned with preset: {preset}")
        except Exception as exc:  # noqa: BLE001
            self._demo_status(f"Clean failed: {exc}")

    def _demo_cite(self) -> None:
        doc = self._demo_doc
        if doc is None:
            self._demo_status("Nothing to cite — Fetch or Clean first")
            return
        try:
            from tfcc import session as tfcc_session
            rendered = tfcc_session.render(
                doc, style=self._demo_style.currentText().lower(),
                markdown=True)
            self._demo_cleaned.setPlainText(rendered)
            self._demo_status("Rendered with citations (APA)")
        except Exception as exc:  # noqa: BLE001
            self._demo_status(f"Cite failed: {exc}")

    def _demo_markdown_toggle(self) -> None:
        on = self._demo_md_cb.isChecked()
        self._demo_cleaned.setReadOnly(not on)

    def _demo_copy(self) -> None:
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self._demo_cleaned.toPlainText())
        self._demo_status("Copied to clipboard")

    def _demo_save(self) -> None:
        text = self._demo_cleaned.toPlainText()
        if not text.strip():
            self._demo_status("Nothing to save — Clean or Fetch first")
            return
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, "Save document", "demo-output.md",
            "Markdown (*.md);;Text files (*.txt)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            self._demo_status(f"Saved {path}")
        except OSError as exc:
            self._demo_status(f"Save failed: {exc}")

    def _demo_update_stats(self) -> None:
        text = self._demo_cleaned.toPlainText()
        words = len(text.split())
        minutes = max(1, round(words / 200))
        self._demo_stats.setText(
            f"Cleaned text — {words:,} words · ~{minutes} min")

    def _demo_open_viewer(self) -> None:
        try:
            self.top.rail.setCurrent(self.TABS.index("VRIE"))
        except Exception:  # noqa: BLE001
            pass

    def _demo_update(self) -> None:
        """Update button: loading animation, then push cleaned text to VRIE."""
        btn = self._demo_update_btn
        btn.setEnabled(False)
        btn.setText("Updating…")
        text = self._demo_cleaned.toPlainText()
        QTimer.singleShot(400, lambda: self._demo_apply_update(text, btn))

    def _demo_apply_update(self, text: str, btn) -> None:
        try:
            wrap = getattr(self, "_vrie_wrap", None)
            if wrap is not None:
                wrap.viewer.set_markdown(text)
            if self._demo_doc is not None:
                from tfcc.model import Block as _B
                self._demo_doc.blocks = [_B(kind="paragraph", text=text)]
            self._demo_update_stats()
            self._demo_status("Cleaned text updated — Viewer synced")
        finally:
            btn.setEnabled(True)
            btn.setText("Update")

    # -- VRIE page: rich viewer + recents side panel demo --------------------
    def _vrie_page(self):
        from .vrie import VRIEWorkspace
        wrap = VRIEWorkspace()
        self._vrie_wrap = wrap
        wrap.viewer.set_markdown(
            "# VRIE — View · Read · Interact · Edit-free\n\n"
            "A self-contained rich document workspace for rama_shell_v5.\n\n"
            "- **Viewer**: Markdown → rich HTML surface\n"
            "- **Streaming**: `append_markdown()` flushes chunks smoothly\n"
            "- **Recents panel**: searchable card list, emits "
            "`item_activated(id)`\n\n"
            "Try the **Play** button to stream a demo transcript.")
        wrap.set_items([
            {"id": "1", "title": "Q3 Earnings Call",
             "subtitle": "Opened 2026-02-10"},
            {"id": "2", "title": "Transformer Architectures Survey",
             "subtitle": "Opened 2026-02-09"},
            {"id": "3", "title": "Podcast: Rust in Production",
             "subtitle": "Opened 2026-02-08"},
            {"id": "4", "title": "Lecture 12 — Attention Mechanisms",
             "subtitle": "Opened 2026-02-07"},
        ])
        wrap.item_activated.connect(
            lambda doc_id: wrap.viewer.set_markdown(
                f"# Document {doc_id}\n\nLoaded from the Recents panel — "
                "wire `item_activated` to your document store."))
        return wrap

    # -- Components page: every reusable rama-shell component, one by one ---
    def _components_page(self):
        from PySide6.QtWidgets import QScrollArea, QFrame, QComboBox
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(14)
        ui = self.v4_ui

        def sec(title):
            lab = QLabel(title)
            lab.setStyleSheet(
                "font-size: 14px; font-weight: 600;"
                " background: transparent;")
            lay.addWidget(lab)

        def row(*widgets):
            h = QHBoxLayout()
            h.setSpacing(10)
            for w in widgets:
                if w is not None:
                    h.addWidget(w)
            h.addStretch(1)
            lay.addLayout(h)

        def add(fn, *a, **k):
            try:
                return fn(*a, **k)
            except Exception:
                return None

        # ---- Buttons -----------------------------------------------------
        sec("Buttons")
        row(
            add(_v4.HoverButton, "HoverButton", parent=inner, ui=ui),
            add(_v4.MaterialButton, ui, "Filled", _v4.ButtonVariant.FILLED,
                _v4.ButtonSize.MEDIUM, parent=inner),
            add(_v4.MaterialButton, ui, "Tonal", _v4.ButtonVariant.TONAL,
                _v4.ButtonSize.MEDIUM, parent=inner),
            add(_v4.MaterialButton, ui, "Outlined", _v4.ButtonVariant.OUTLINED,
                _v4.ButtonSize.MEDIUM, parent=inner),
            add(_v4.FluentButton, ui, "Fluent", parent=inner),
        )
        row(
            add(_v4.MaterialButton, ui, "Small", _v4.ButtonVariant.FILLED,
                _v4.ButtonSize.SMALL, parent=inner),
            add(_v4.MaterialButton, ui, "Large", _v4.ButtonVariant.FILLED,
                _v4.ButtonSize.LARGE, parent=inner),
            add(_v4.HoverButton, "Ghost", "ghost", parent=inner, ui=ui),
        )

        # ---- Inputs ------------------------------------------------------
        sec("Inputs")
        row(
            add(_v4.MaterialTextField, ui, label="Filled", parent=inner),
            add(_v4.MaterialTextField, ui, label="Outlined",
                variant=_v4.TextFieldVariant.OUTLINED, parent=inner),
            add(_v4.FluentTextField, ui, placeholder="Fluent field",
                parent=inner),
        )
        combo = add(QComboBox)
        if combo is not None:
            combo.addItems(["Option A", "Option B", "Option C"])
            combo.setMaximumWidth(220)
            row(add(_v4.DropDown, combo, parent=inner, ui=ui))
        row(add(_v4.SelectTrigger, parent=inner, ui=ui))

        # ---- Selection ---------------------------------------------------
        sec("Selection")
        row(
            add(_v4.MaterialSwitch, "Material switch", ui, parent=inner),
            add(_v4.FluentSwitch, "Fluent switch", ui, parent=inner),
            add(_v4.MaterialCheckbox, "Checkbox", ui, parent=inner),
        )
        seg = add(_v4.MaterialSegmentedControl,
                  [("One", 1), ("Two", 2), ("Three", 3)], ui, parent=inner)
        if seg is not None:
            row(seg)

        # ---- Feedback ----------------------------------------------------
        sec("Feedback")
        row(
            add(_v4.MaterialChip, ui, "Chip", parent=inner),
            add(_v4.MaterialChip, ui, "Selectable", selectable=True,
                parent=inner),
            add(_v4.MaterialBadge, "Badge", ui, parent=inner),
            add(_v4.MaterialProgressRing, ui, 0.66, parent=inner),
        )
        info = add(_v4.MaterialInfoBar, "Info bar message", ui, parent=inner)
        if info is not None:
            lay.addWidget(info)

        # ---- Cards & lists -----------------------------------------------
        sec("Cards & Lists")
        card = add(_v4.MaterialCard, ui, parent=inner)
        if card is not None:
            row(card)
        row(
            add(_v4.MaterialListItem, "List item", ui,
                subtitle="With subtitle", parent=inner),
        )

        # ---- Navigation --------------------------------------------------
        sec("Navigation")
        nav = add(_v4.SectionedNav, parent=inner, ui=ui)
        if nav is not None:
            try:
                nav.add_section("Demo", [
                    ("a", "First item", "◈"), ("b", "Second item", "◈"),
                    ("c", "Third item", "◈"),
                ])
                nav.finish()
                nav.setMaximumHeight(180)
            except Exception:
                pass
            lay.addWidget(nav)

        # ---- Composer ----------------------------------------------------
        sec("Composer")
        comp = add(_Composer, parent=inner)
        if comp is None:
            comp = add(_Composer)
        if comp is not None:
            lay.addWidget(comp)

        lay.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    def _sync_v5_theme(self, *_args):
        try:
            if self.v4_prefs["follow_system_theme"]:
                key = self.v4_prefs[
                    "theme_dark" if system_is_dark() else "theme_light"]
            else:
                key = self.v4_prefs["theme"]
            theme = _V4_THEMES.get(key)
            cols = theme.colors
            for v5_name, v4_key in self._V4_TO_V5.items():
                val = cols.get(v4_key)
                globals()[v5_name] = (
                    val if isinstance(val, QColor) else QColor(str(val)))
            self._dark = getattr(theme, "mode", "dark") == "dark"
        except Exception:
            return
        for w in self.findChildren(QWidget):
            w.update()
        self.update()

    # -- rounded body card: extreme corners belong to whichever pane is outermost
    def _sync_corners(self):
        left = {Qt.TopLeftCorner, Qt.BottomLeftCorner}
        right = {Qt.TopRightCorner, Qt.BottomRightCorner}
        d_open = self.drawer.width() > 1
        p_open = self.panel.width() > 1
        self.drawer.pane.set_corners(left if d_open else set())
        self.panel.pane.set_corners(right if p_open else set())
        mc = set()
        if not d_open:
            mc |= left
        if not p_open:
            mc |= right
        self.main.set_corners(mc)

    def _on_slot_anim(self, div):
        self._sync_corners()
        div.sync()
        self._place_dividers()
        self._place_panel_toggle()

    def _place_dividers(self):
        # invisible grab strips centred on each pane seam, spanning the body
        y = self.main.mapTo(self, QPoint(0, 0)).y()
        h = self.main.height()
        dx = self.drawer.mapTo(
            self, QPoint(self.drawer.width(), 0)).x()
        self.div1.setGeometry(dx - self.div1.DIV_W // 2, y,
                              self.div1.DIV_W, h)
        px = self.panel.mapTo(self, QPoint(0, 0)).x()
        self.div2.setGeometry(px - self.div2.DIV_W // 2, y,
                              self.div2.DIV_W, h)
        self.div1.raise_()
        self.div2.raise_()

    def _place_panel_toggle(self):
        host = self.panel if self.panel.width() > 1 else self.main
        pos = host.mapTo(self, QPoint(
            host.width() - self.panel_toggle.width() - 6, 6))
        self.panel_toggle.move(pos)
        self.panel_toggle.raise_()
        # expand button slides in from the right edge while the panel is
        # open and not fully expanded (the drawer toggle alone remains then)
        self._expand_target = QPoint(
            pos.x() - self.panel_expand.width() - 4, pos.y())
        want = self.panel.width() > 1 and not self._panel_expanded
        if want != self._expand_shown:
            self._expand_shown = want
            self._animate_expand(want)
        elif self._expand_anim.state() != QAbstractAnimation.State.Running:
            if want:
                self.panel_expand.move(self._expand_target)
            else:
                self.panel_expand.hide()
        self.panel_expand.raise_()

    def _animate_expand(self, show):
        self._expand_anim.stop()
        if show:
            # start parked off the right edge (or mid-flight if reversing)
            sx = float(self.panel_expand.x()) \
                if self.panel_expand.isVisible() else float(self.width())
            self.panel_expand.move(int(sx), self._expand_target.y())
            self.panel_expand.show()
        else:
            sx = float(self.panel_expand.x())
        self.panel_expand.raise_()
        self._expand_anim.setStartValue(sx)
        self._expand_anim.setEndValue(
            float(self._expand_target.x()) if show else float(self.width()))
        self._expand_anim.start()

    def _expand_anim_done(self):
        if self._expand_shown:
            self.panel_expand.move(self._expand_target)
        else:
            self.panel_expand.hide()

    # -- divider drag: only the dragged line's pane resizes; centre absorbs
    MIN_SIDE, MIN_MAIN = 100, 220

    def _begin_resize(self, div):
        self._rw = (self.drawer.width(), self.panel.width(),
                    self.main.width())

    def _resize_by(self, div, dx):
        d0, p0, m0 = self._rw
        total = d0 + p0 + m0                          # pane widths only
        if div is self.div1:                        # left line: drawer only
            wd = min(max(d0 + dx, self.MIN_SIDE),
                     total - p0 - self.MIN_MAIN)
            self.drawer.set_width(wd)
        else:                                       # right line: panel only
            if self._panel_expanded:
                # dragging the seam while expanded slides the centre pane
                # back out from behind the panel; panel can shrink from
                # full width but never grow past it
                self._stop_slide()
                self._panel_expanded = False
                self.panel_expand.on = False
                self.panel_expand.update()
                self.main.setMinimumWidth(0)
                self.main.setMaximumWidth(16777215)
                wp = min(max(p0 - dx, self.MIN_SIDE), p0)
            else:
                wp = min(max(p0 - dx, self.MIN_SIDE),   # panel's right edge is anchored,
                         total - d0 - self.MIN_MAIN)     # so its left edge moves opposite
            self.panel.set_width(wp)
        self._sync_corners()
        self._place_dividers()
        self._place_panel_toggle()

    def _check_theme(self):
        dark = system_is_dark()
        if dark != self._dark:
            self._dark = dark
            apply_palette(dark)
            for w in self.findChildren(QWidget):
                w.update()
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(C_WINDOW_EDGE, 1))
        p.setBrush(C_WINDOW)
        p.drawRoundedRect(r, R_WINDOW, R_WINDOW)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._grip.move(self.width() - 22, self.height() - 22)
        if self._panel_expanded and self.panel.width() > 1:
            self.panel.set_width(self._panel_full_width())
        self._place_dividers()
        self._place_panel_toggle()
        if hasattr(self, "_settings_win") and self._settings_win is not None:
            self._place_panel_toggle()


if __name__ == "__main__":
    # GPU-accelerated Qt rendering (RHI/OpenGL) where the platform allows it
    os.environ.setdefault("QSG_RHI_BACKEND", "opengl")
    os.environ.setdefault("QT_OPENGL", "desktop")
    app = QApplication(sys.argv)
    w = Shell()

    # ---- TFCC-style demo: monolist tree drawer + editor-like centre ---------
    try:
        from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLineEdit,
                                       QPlainTextEdit, QVBoxLayout, QWidget)
        from rama_shell_v5.rounded_list import (RoundedListView,
    CardItemDelegate, install_edge_jump)
        from rama_shell_v5.squircle_select import SquircleSelect
        from rama_shell_v5.faucet import CodeBlock

        # left drawer: ONE tree — workspaces / folders / recents / actions
        tree = RoundedListView()
        tree.setItemDelegate(CardItemDelegate(tree))
        tree.setFrameShape(QFrame.NoFrame)
        tree.setStyleSheet(
            "QListView { border: none; outline: none; background: transparent; }")
        tree.viewport().setStyleSheet("background: transparent;")
        tree.viewport().setAutoFillBackground(False)
        for head in ("Workspaces", "Folders", "Recent", "Actions"):
            tree.add_option(head, enabled=False)
        for label, sub in (
            ("Editor", "Fetch, clean & cite"),
            ("Library", "Search & browse"),
            ("Transcript Studio", "Speakers & chapters"),
            ("Citation Manager", "Bibliography & styles"),
            ("Corpus Lab", "Themes & gaps"),
            ("Automation", "Watchers & hooks"),
            ("Settings", "Preferences"),
        ):
            tree.add_option(label, subtitle=sub)
        tree.add_option("All documents", subtitle="6 documents")
        tree.add_option("\u25c8 research", subtitle="collection")
        tree.add_option("+ New folder", subtitle="create a folder")
        for label, sub in (
            ("Quarterly transcript", "youtube \u00b7 2026-11-28"),
            ("Field notes", "file \u00b7 2026-11-20"),
            ("Import legacy history.json\u2026", "one-time migration"),
        ):
            tree.add_option(label, subtitle=sub)
        dl = w.drawer.pane.layout() or QVBoxLayout(w.drawer.pane)
        while dl.count():
            it = dl.takeAt(0)
            wdg = it.widget()
            if wdg is not None:
                wdg.setParent(None); wdg.deleteLater()
        dl.setContentsMargins(8, 8, 8, 8)
        dl.setSpacing(0)
        dl.addWidget(tree, 1)

        # centre: editor-like page — controls row + raw/cleaned mock panes
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)
        row = QHBoxLayout()
        row.addWidget(QLabel("Source:"))
        src = QLineEdit("https://example.com/article")
        row.addWidget(src, 1)
        row.addWidget(SquircleSelect(["auto", "strict", "dedupe"], current=0))
        row.addWidget(SquircleSelect(["apa", "mla", "chicago"], current=0))
        row.addStretch(1)
        lay.addLayout(row)
        panes = QHBoxLayout()
        raw = QPlainTextEdit("Raw transcript text appears here\u2026")
        raw.setPlaceholderText("Paste a transcript here\u2026")
        out = QPlainTextEdit("Cleaned text appears here\u2026")
        out.setPlaceholderText("Cleaned text appears here\u2026")
        install_edge_jump(raw)
        install_edge_jump(out)
        panes.addWidget(raw, 1); panes.addWidget(out, 1)
        lay.addLayout(panes, 1)
        blk = CodeBlock("# cleaned output preview\nwords: 1,204 \u00b7 ~8 min", language="text")
        lay.addWidget(blk)
        ml = w.main.layout() or QVBoxLayout(w.main)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addWidget(page)

        # right panel: notes-style tree
        side = RoundedListView()
        side.setItemDelegate(CardItemDelegate(side))
        side.setFrameShape(QFrame.NoFrame)
        side.setStyleSheet(
            "QListView { border: none; outline: none; background: transparent; }")
        side.viewport().setStyleSheet("background: transparent;")
        side.viewport().setAutoFillBackground(False)
        for t in ("Notes", "Tags", "Collections"):
            side.add_option(t, enabled=False)
        side.add_option("Research questions", subtitle="4 open")
        side.add_option("Key claims", subtitle="12 tracked")
        side.add_option("Follow-ups", subtitle="2 pending")
        pl = w.panel.pane.layout() or QVBoxLayout(w.panel.pane)
        while pl.count():
            it = pl.takeAt(0)
            wdg = it.widget()
            if wdg is not None:
                wdg.setParent(None); wdg.deleteLater()
        pl.setContentsMargins(8, 8, 8, 8)
        pl.addWidget(side, 1)
        w.panel.setOpen(True)
    except Exception:
        pass

    w.show()
    sys.exit(app.exec())
