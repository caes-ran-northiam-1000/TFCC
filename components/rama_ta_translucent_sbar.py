"""Reusable translucent, theme-aware Qt scrollbars for TFCC."""

from __future__ import annotations

from PySide6.QtCore import (
    QEvent,
    QEasingCurve,
    QObject,
    Property,
    QPropertyAnimation,
    QRect,
    Qt,
)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QScrollBar


class RamaTranslucentScrollBar(QScrollBar):
    """Modern translucent scrollbar with native Qt scrolling behavior."""

    def __init__(
        self,
        orientation=Qt.Orientation.Vertical,
        parent=None,
        theme="auto",
        thickness=9,
    ):
        super().__init__(orientation, parent)
        self._theme = theme
        self._thickness = thickness
        self._hover = False
        self._dragging = False
        self._opacity = 0.65
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setRange(0, 0)
        self._animation = QPropertyAnimation(self, b"opacity", self)
        self._animation.setDuration(180)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.valueChanged.connect(self.update)
        self.rangeChanged.connect(self.update)
        self.sliderMoved.connect(self.update)
        self._update_size()

    def set_theme(self, theme):
        """Set the palette mode to ``auto``, ``light``, or ``dark``."""
        if theme not in ("auto", "light", "dark"):
            raise ValueError("Theme must be auto, light, or dark")
        self._theme = theme
        self.update()

    def set_thickness(self, thickness):
        self._thickness = max(4, int(thickness))
        self._update_size()
        self.update()

    def _update_size(self):
        if self.orientation() == Qt.Orientation.Vertical:
            self.setFixedWidth(self._thickness)
        else:
            self.setFixedHeight(self._thickness)

    def get_opacity(self):
        return self._opacity

    def set_opacity(self, value):
        self._opacity = float(value)
        self.update()

    opacity = Property(float, get_opacity, set_opacity)

    def _animate_opacity(self, target):
        self._animation.stop()
        self._animation.setStartValue(self._opacity)
        self._animation.setEndValue(target)
        self._animation.start()

    def _is_dark_theme(self):
        if self._theme == "dark":
            return True
        if self._theme == "light":
            return False
        palette = self.palette()
        return palette.color(palette.ColorRole.Window).lightness() < 128

    def _handle_rect(self):
        groove = self.rect()
        minimum, maximum, page = self.minimum(), self.maximum(), self.pageStep()
        if maximum <= minimum:
            return QRect()
        total = maximum - minimum + page
        if total <= 0:
            return QRect()
        length = (groove.height() if self.orientation() == Qt.Orientation.Vertical
                  else groove.width())
        handle_length = min(length, max(28, int(length * page / total)))
        available = max(0, length - handle_length)
        ratio = (self.value() - minimum) / (maximum - minimum)
        position = int(available * ratio)
        if self.orientation() == Qt.Orientation.Vertical:
            return QRect(1, position, self.width() - 2, handle_length)
        return QRect(position, 1, handle_length, self.height() - 2)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._is_dark_theme():
            handle_color = QColor(210, 220, 235)
            track_color = QColor(255, 255, 255, 12)
        else:
            handle_color = QColor(65, 75, 95)
            track_color = QColor(0, 0, 0, 12)
        handle_color.setAlpha(int(255 * self._opacity))
        if self._hover:
            handle_color.setAlpha(230)
        if self._dragging:
            handle_color.setAlpha(255)
        painter.setPen(Qt.PenStyle.NoPen)
        if self.maximum() > self.minimum():
            painter.setBrush(track_color)
            radius = self._thickness / 2
            painter.drawRoundedRect(self.rect(), radius, radius)
        handle = self._handle_rect()
        if not handle.isNull():
            painter.setBrush(handle_color)
            radius = self._thickness / 2
            painter.drawRoundedRect(handle, radius, radius)
        painter.end()

    def enterEvent(self, event):
        self._hover = True
        self._animate_opacity(1.0)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        if not self._dragging:
            self._animate_opacity(0.65)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._animate_opacity(1.0)
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self._dragging = False
        if not self._hover:
            self._animate_opacity(0.65)
        self.update()
        super().mouseReleaseEvent(event)


def install_translucent_scrollbars(widget, theme="auto", thickness=9):
    """Install both Rama scrollbars on a ``QAbstractScrollArea``."""
    if not isinstance(widget, QAbstractScrollArea):
        raise TypeError("Expected a QAbstractScrollArea widget")
    vertical = RamaTranslucentScrollBar(
        Qt.Orientation.Vertical, widget, theme, thickness)
    horizontal = RamaTranslucentScrollBar(
        Qt.Orientation.Horizontal, widget, theme, thickness)
    widget.setVerticalScrollBar(vertical)
    widget.setHorizontalScrollBar(horizontal)
    return vertical, horizontal


def create_translucent_scrollbar(
    orientation=Qt.Orientation.Vertical,
    parent=None,
    theme="auto",
    thickness=9,
):
    """Create one standalone Rama scrollbar."""
    return RamaTranslucentScrollBar(
        orientation=orientation,
        parent=parent,
        theme=theme,
        thickness=thickness,
    )


def install_translucent_scrollbars_in_tree(root, theme="auto", thickness=9):
    """Install on every scroll area under a widget tree, retaining native bars on refusal."""
    areas = ([root] if isinstance(root, QAbstractScrollArea) else
             root.findChildren(QAbstractScrollArea))
    installed = []
    for area in areas:
        if isinstance(area.verticalScrollBar(), RamaTranslucentScrollBar) and \
                isinstance(area.horizontalScrollBar(), RamaTranslucentScrollBar):
            area.verticalScrollBar().set_theme(theme)
            area.horizontalScrollBar().set_theme(theme)
            area.verticalScrollBar().set_thickness(thickness)
            area.horizontalScrollBar().set_thickness(thickness)
            installed.append(area)
            continue
        try:
            install_translucent_scrollbars(area, theme, thickness)
        except (RuntimeError, TypeError):
            continue
        installed.append(area)
    return installed


class _ShownScrollAreaInstaller(QObject):
    """Apply the theme to scroll areas created after the initial Studio page pass."""

    def __init__(self, app, theme, thickness):
        super().__init__(app)
        self.theme = theme
        self.thickness = thickness

    def eventFilter(self, watched, event):
        if (event.type() == QEvent.Type.Show and
                isinstance(watched, QAbstractScrollArea)):
            try:
                install_translucent_scrollbars_in_tree(
                    watched, self.theme, self.thickness)
            except RuntimeError:
                pass
        return False


def enable_translucent_scrollbars(app=None, theme="auto", thickness=9):
    """Watch a Qt application and skin scroll areas when they first become visible."""
    app = app or QApplication.instance()
    if app is None:
        raise RuntimeError("A QApplication must exist before installing scrollbars")
    installer = getattr(app, "_rama_scrollbar_installer", None)
    if installer is None:
        installer = _ShownScrollAreaInstaller(app, theme, thickness)
        app._rama_scrollbar_installer = installer
        app.installEventFilter(installer)
    else:
        installer.theme = theme
        installer.thickness = thickness
    return installer
