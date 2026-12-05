"""TFCC Studio: fetch, clean, cite and collect text — the desktop app.

Built on rama_shell_v5 (window chrome, rail, settings, command palette) and the
tfcc engine (sources, pipeline, library, citations, corpus batch). The Qt-free
logic lives in tfcc/session.py; this file is only the interface.

    python studio.py
"""

from __future__ import annotations

import math
import importlib.util
import os
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtSvg import QSvgRenderer
from PySide6.QtNetwork import (
    QLocalServer, QLocalSocket, QNetworkAccessManager, QNetworkReply,
    QNetworkRequest,
)
from PySide6.QtCore import (
    QVariantAnimation,
    QEvent, QEasingCurve, QObject, QPropertyAnimation, QRectF, QSize, QThread, QTimer,
    Qt, QUrl, Signal,
)
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen,
    QTextCharFormat, QTextCursor, QTextDocument, QTextOption,
    QKeySequence, QShortcut, QPixmap, QLinearGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QGraphicsEffect,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QFrame,
    QScrollArea,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QDoubleSpinBox,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QStyledItemDelegate,
    QStyle,
    QTabWidget,
    QToolButton,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QCheckBox,
)

# rama_shell_v5 is not part of this project. Set RAMA_SHELL_SRC to the folder
# that contains it, or place it beside this file.
import os
_RAMA_SRC = os.environ.get("RAMA_SHELL_SRC")
if _RAMA_SRC and Path(_RAMA_SRC).is_dir() and _RAMA_SRC not in sys.path:
    sys.path.insert(0, _RAMA_SRC)

from components.squircle import select as squircle_select
from components.rama_ta_translucent_sbar import (
    enable_translucent_scrollbars,
    install_translucent_scrollbars_in_tree,
)
try:
    from components.rounded_list import (RoundedItemDelegate, SUBTITLE_ROLE,
                                         colors_for)
except Exception:  # noqa: BLE001
    RoundedItemDelegate = None
    SUBTITLE_ROLE = Qt.UserRole + 1
    def colors_for(_w):  # noqa: ANN001
        from components.rounded_list import LIGHT
        return LIGHT
from components.shared.code_block import CodeBlock
from rama_shell_v5 import register_icon
from rama_shell_v5.rama_shell_v5 import Shell as _Shell, SettingsWin as _FrameSettingsWin
from rama_shell_v5.core.prefs import Prefs as _FramePrefs
from rama_shell_v5.core import runtime as _frame_runtime
from rama_shell_v5.style.ui_style import UIStyle as _FrameUIStyle
from rama_shell_v5.settings.page import SettingsPage as _FrameSettingsPage
_vrie_canvas_spec = importlib.util.spec_from_file_location(
    "_tfcc_rama_vrie_canvas",
    Path(__file__).with_name("workspaces").joinpath("ai", "vrie_canvas.py"),
)
if _vrie_canvas_spec is None or _vrie_canvas_spec.loader is None:
    raise ImportError("Could not load TFCC's VRIE canvas implementation.")
_vrie_canvas_module = importlib.util.module_from_spec(_vrie_canvas_spec)
sys.modules[_vrie_canvas_spec.name] = _vrie_canvas_module
_vrie_canvas_spec.loader.exec_module(_vrie_canvas_module)
RamaVRIECanvas = _vrie_canvas_module.RamaVRIECanvas
from rama_shell_v5.widgets.nav import SectionedNav as _FrameNav
from rama_shell_v5.widgets.icons import IconButton as _FrameIconButton
from rama_shell_v5.settings.fields import (
    Button, Choice, Info, Number, PathField, Text, Toggle,
)

from tfcc import channels, citations, corpus, registry, session
from tfcc.model import Document

from rama_shell_v5.services.command_palette import CommandPalette
from rama_shell_v5.services.actions import ActionRegistry
from rama_shell_v5.services.notifications import NotificationCenter

PAGE_LIBRARY = "library"
PAGE_DOCUMENT = "document"
PAGE_BATCH = "batch"


def _book_icon() -> QPainterPath:
    p = QPainterPath()
    p.moveTo(12, 6.5)
    p.cubicTo(9.5, 4.8, 6.5, 4.5, 4, 5)
    p.lineTo(4, 18.5)
    p.cubicTo(6.5, 18, 9.5, 18.3, 12, 20)
    p.cubicTo(14.5, 18.3, 17.5, 18, 20, 18.5)
    p.lineTo(20, 5)
    p.cubicTo(17.5, 4.5, 14.5, 4.8, 12, 6.5)
    p.moveTo(12, 6.5)
    p.lineTo(12, 20)
    return p


def _layers_icon() -> QPainterPath:
    p = QPainterPath()
    p.moveTo(4, 8)
    p.lineTo(12, 4)
    p.lineTo(20, 8)
    p.lineTo(12, 12)
    p.closeSubpath()
    p.moveTo(4, 13)
    p.lineTo(12, 17)
    p.lineTo(20, 13)
    p.moveTo(4, 17.5)
    p.lineTo(12, 21.5)
    p.lineTo(20, 17.5)
    return p


def _doc_icon() -> QPainterPath:
    p = QPainterPath()
    p.addRoundedRect(6, 3.5, 12, 17, 2, 2)
    p.moveTo(9, 8)
    p.lineTo(15, 8)
    p.moveTo(9, 12)
    p.lineTo(15, 12)
    p.moveTo(9, 16)
    p.lineTo(13, 16)
    return p


def _eye_icon() -> QPainterPath:
    p = QPainterPath()
    p.moveTo(2.5, 12)
    p.cubicTo(5.5, 7, 9.5, 5, 12, 5)
    p.cubicTo(14.5, 5, 18.5, 7, 21.5, 12)
    p.cubicTo(18.5, 17, 14.5, 19, 12, 19)
    p.cubicTo(9.5, 19, 5.5, 17, 2.5, 12)
    p.closeSubpath()
    p.addEllipse(QRectF(9, 9, 6, 6))
    return p


register_icon("library", _book_icon)
register_icon("doc", _doc_icon)
register_icon("batch", _layers_icon)
register_icon("eye", _eye_icon)


# ---------------------------------------------------------------------------
# Widgets ported from the 1.x app: note cards, squircle card, folder pills
# ---------------------------------------------------------------------------

class _NoteDelegate(QStyledItemDelegate):
    """Rounded note cards: wrapped title (max 2 rows) + muted meta line."""

    MAX_ROWS = 2

    def __init__(self, ui, parent=None):
        super().__init__(parent)
        self.ui = ui
        self._cache: dict = {}

    def _text_width(self, option) -> int:
        view = option.widget
        if view is not None and view.viewport() is not None:
            return max(60, view.viewport().width() - self.ui.s(34))
        return 220

    def _meta_font(self, font):
        meta = QFont(font)
        size = meta.pointSizeF()
        meta.setPointSizeF(size * 0.82 if size > 0 else meta.pixelSize() * 0.82)
        return meta

    def _document(self, text: str, width: int, font, color: str) -> QTextDocument:
        """Wrapped, clipped title document. Cached: sizeHint and paint both ask for it."""
        key = (text, width, font.toString(), color)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        if len(self._cache) > 512:
            self._cache.clear()

        doc = QTextDocument()
        doc.setDefaultFont(font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        option.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        doc.setDefaultTextOption(option)
        doc.setTextWidth(width)
        doc.setPlainText(text)
        # Clip to MAX_ROWS lines by dropping trailing words.
        while doc.lineCount() > self.MAX_ROWS:
            current = doc.toPlainText()
            base = current[:-2] if current.endswith(" …") else current
            if " " not in base:
                break
            cut = base.rsplit(" ", 1)[0].rstrip("…")
            if not cut or cut == base:
                break
            doc.setPlainText(cut + " …")
        # setDefaultStyleSheet only affects HTML, so colour the characters directly.
        cursor = QTextCursor(doc)
        cursor.select(QTextCursor.SelectionType.Document)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        cursor.mergeCharFormat(fmt)

        self._cache[key] = doc
        return doc

    def _metrics(self, option, index):
        """Return (title_doc, meta_text, meta_font, content_height, pill_height, gap)."""
        c = self.ui.colors
        width = self._text_width(option)
        title = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        meta = str(index.data(Qt.ItemDataRole.UserRole + 1) or "")

        title_doc = self._document(title, width, option.font, c["text"])
        title_h = title_doc.size().height()

        meta_h = 0.0
        meta_elided = ""
        meta_font = None
        if meta:
            meta_font = self._meta_font(option.font)
            meta_elided = QFontMetrics(meta_font).elidedText(
                meta, Qt.TextElideMode.ElideRight, width
            )
            meta_h = QFontMetrics(meta_font).height()

        gap = self.ui.s(4) if meta else 0
        content_h = title_h + gap + meta_h
        pill_h = content_h + 2 * self.ui.s(6)
        return title_doc, meta_elided, meta_font, content_h, pill_h, gap

    def sizeHint(self, option, index):
        *_, pill_h, _gap = self._metrics(option, index)
        # pill + 3px top inset + ~30px separation below
        return QSize(self._text_width(option), int(pill_h) + self.ui.s(33))

    def paint(self, painter, option, index) -> None:
        (title_doc, meta_text, meta_font,
         _content_h, pill_h, gap) = self._metrics(option, index)

        painter.save()
        c = self.ui.colors
        inset = 3
        rect = QRectF(
            option.rect.left() + inset,
            option.rect.top() + inset,
            option.rect.width() - 2 * inset,
            pill_h,
        )
        path = QPainterPath()
        path.addRoundedRect(rect, self.ui.s(10), self.ui.s(10))

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected:
            fill = QColor(c["accent"])
            fill.setAlpha(70)
        elif hovered:
            fill = QColor(c["hover"])
        else:
            fill = QColor(c["card"])
        painter.fillPath(path, fill)

        x = option.rect.left() + self.ui.s(14)
        y = option.rect.top() + inset + self.ui.s(6)
        painter.translate(x, y)
        title_doc.drawContents(painter)
        painter.translate(-x, -y)

        if meta_text:
            meta_color = c["accent_text"] if selected else c["muted"]
            painter.setPen(QColor(meta_color))
            painter.setFont(meta_font)
            meta_y = y + title_doc.size().height() + gap
            meta_h = QFontMetrics(meta_font).height()
            painter.drawText(
                QRectF(x, meta_y, self._text_width(option), meta_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                meta_text,
            )
        painter.restore()


class _SquircleCard(QWidget):
    """Theme-aware card painted as a squircle with a chunky border."""

    def __init__(self, ui, parent=None):
        super().__init__(parent)
        self.ui = ui
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        ui.watch(self, self.update)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = self.ui.colors
        rect = self.rect().adjusted(2, 2, -2, -2)
        radius = min(self.ui.s(18), rect.width() / 2, rect.height() / 2)
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        painter.fillPath(path, QColor(c["card"]))
        pen = QPen(QColor(c["border"]), max(3, self.ui.s(3)))
        painter.setPen(pen)
        painter.drawPath(path)


class _EdgeJumpFilter(QObject):
    def __init__(self, widget, btn, place):
        super().__init__(widget)
        self._w, self._btn, self._place = widget, btn, place

    def eventFilter(self, obj, ev):
        if obj is self._w and ev.type() == QEvent.Type.Resize:
            self._place()
        return False


def _install_edge_jump(widget: QWidget) -> None:
    """Tiny floating chevron: scroll away from an edge -> button offers the
    jump back (↑ top / ↓ latest). Auto-hides at the edge. Non-intrusive."""
    try:
        bar = widget.verticalScrollBar()
    except Exception:  # noqa: BLE001
        return
    if bar is None:
        return

    btn = QToolButton(widget)
    btn.setObjectName("edgeJumpFab")
    btn.setFixedSize(26, 26)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.hide()
    state = {"dir": 0, "old": 0}

    def _place() -> None:
        btn.move(widget.width() - btn.width() - 10,
                 widget.height() - btn.height() - 10)
        btn.raise_()

    def _refresh() -> None:
        mx, v = bar.maximum(), bar.value()
        if mx <= 0:
            btn.hide()
            return
        if state["dir"] > 0:                     # scrolled down -> back to top
            if v <= 0:
                btn.hide()
            else:
                btn.setText("\u2191")
                btn.show()
                _place()
        else:                                    # default: jump to latest
            if v >= mx:
                btn.hide()
            else:
                btn.setText("\u2193")
                btn.show()
                _place()

    def _on_value(v: int) -> None:
        state["dir"] = 1 if v > state["old"] else (-1 if v < state["old"] else state["dir"])
        state["old"] = v
        _refresh()

    def _on_range(_a=None, _b=None) -> None:
        _refresh()

    def _jump() -> None:
        bar.setValue(0 if btn.text() == "\u2191" else bar.maximum())

    bar.valueChanged.connect(_on_value)
    bar.rangeChanged.connect(_on_range)
    btn.clicked.connect(_jump)
    _EdgeJumpFilter(widget, btn, _place)
    widget.installEventFilter(_EdgeJumpFilter(widget, btn, _place))
    _refresh()


_CARD_DELEGATE_BASE = RoundedItemDelegate or QStyledItemDelegate


class _VrieCardDelegate(_CARD_DELEGATE_BASE):
    """RoundedItemDelegate + a permanent neutral-gray squircle card behind
    every row, so recents read as cards rather than plain list rows."""

    def __init__(self, parent=None, card_bg: bool = True):
        super().__init__(parent)
        self._card_bg = card_bg

    def _is_card_row(self, index) -> bool:
        role = index.data(Qt.ItemDataRole.UserRole)
        if isinstance(role, tuple) and role and role[0] == "h":
            return False                       # section headers stay plain
        return bool(index.flags() & Qt.ItemFlag.ItemIsEnabled)

    # dark-gray label colours for card rows (both panes share this delegate)
    _TITLE = QColor("#3f3f46")
    _SUB = QColor("#6b6b74")

    def paint(self, painter, option, index):
        if RoundedItemDelegate is not None:
            c = colors_for(option.widget)
            selected = bool(option.state & QStyle.State_Selected)
            enabled = bool(option.state & QStyle.State_Enabled)
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            rect = QRectF(option.rect).adjusted(
                self.INSET_X, self.INSET_Y, -self.INSET_X, -self.INSET_Y)
            card = QPainterPath()
            card.addRoundedRect(rect, self.RADIUS, self.RADIUS)
            if self._card_bg:
                painter.fillPath(card, QColor(140, 140, 140, 30))
            # hover pill
            view = option.widget
            h = view.hover_strength(index.row()) if hasattr(view, "hover_strength") else 0.0
            if h > 0.001 and enabled:
                hc = QColor(c.hover)
                hc.setAlphaF(min(1.0, hc.alphaF() * h))
                painter.fillPath(card, hc)
            if selected and self._card_bg:
                fill = QColor(c.accent); fill.setAlphaF(0.16)
                painter.fillPath(card, fill)
            # labels in dark gray
            x = rect.left() + 14
            title = str(index.data(Qt.DisplayRole) or "")
            sub = index.data(SUBTITLE_ROLE)
            title_col = self._TITLE if enabled else self._SUB
            font = QFont(view.font())
            if selected:
                font.setWeight(QFont.DemiBold)
            painter.setFont(font)
            fm = QFontMetrics(font)
            right = rect.right() - 14
            if sub:
                sfont = QFont(view.font())
                sfont.setPointSizeF(max(7.0, sfont.pointSizeF() - 1.5))
                sfm = QFontMetrics(sfont)
                gap = 2
                block = fm.height() + gap + sfm.height()
                top = rect.center().y() - block / 2
                painter.setPen(title_col)
                painter.drawText(QRectF(x, top, right - x, fm.height()),
                                 Qt.AlignVCenter | Qt.AlignLeft,
                                 fm.elidedText(title, Qt.ElideRight, int(right - x)))
                painter.setFont(sfont)
                painter.setPen(self._SUB)
                painter.drawText(QRectF(x, top + fm.height() + gap, right - x, sfm.height()),
                                 Qt.AlignVCenter | Qt.AlignLeft,
                                 sfm.elidedText(str(sub), Qt.ElideRight, int(right - x)))
            else:
                painter.setPen(title_col)
                painter.drawText(QRectF(x, rect.top(), right - x, rect.height()),
                                 Qt.AlignVCenter | Qt.AlignLeft,
                                 fm.elidedText(title, Qt.ElideRight, int(right - x)))
            painter.restore()
        else:
            super().paint(painter, option, index)


class _RoundedList(QListWidget):
    """QListWidget with the animated hover/press state rounded_list's
    delegate paints. Falls back to a plain list if the component is absent."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.keyboard_nav = False
        self._hover_row = -1
        self._pressed_row = -1
        self._alpha: dict[int, float] = {}
        self._anims: dict = {}
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        _install_edge_jump(self)
        if RoundedItemDelegate is not None:
            self.setItemDelegate(RoundedItemDelegate(self))
            self.setStyleSheet(
                "QListWidget { background: transparent; outline: 0; }")
            self.viewport().setAutoFillBackground(False)

    # -- state for the delegate ----------------------------------------------
    def hover_strength(self, row: int) -> float:
        return self._alpha.get(row, 0.0)

    def is_pressed(self, row: int) -> bool:
        return row == self._pressed_row and row == self._hover_row

    def _fade(self, row: int, to: float) -> None:
        if row < 0:
            return
        anim = self._anims.get(row)
        if anim is None:
            anim = QVariantAnimation(self)
            anim.valueChanged.connect(lambda v, r=row: self._set_alpha(r, float(v)))
            self._anims[row] = anim
        anim.stop()
        anim.setDuration(140 if to > 0 else 220)
        anim.setStartValue(self._alpha.get(row, 0.0))
        anim.setEndValue(float(to))
        anim.start()

    def _set_alpha(self, row: int, v: float) -> None:
        self._alpha[row] = v
        idx = self.model().index(row, 0)
        if idx.isValid():
            self.viewport().update(self.visualRect(idx))

    def _set_hover(self, row: int) -> None:
        if row == self._hover_row:
            return
        self._fade(self._hover_row, 0.0)
        self._hover_row = row
        self._fade(row, 1.0)

    # -- events ---------------------------------------------------------------
    def mouseMoveEvent(self, e) -> None:
        self.keyboard_nav = False
        pos = e.position().toPoint()
        item = self.itemAt(pos)
        enabled = item is not None and bool(item.flags() & Qt.ItemFlag.ItemIsEnabled)
        idx = self.indexAt(pos)
        self._set_hover(idx.row() if enabled and idx.isValid() else -1)
        self.setCursor(Qt.CursorShape.PointingHandCursor if enabled
                       else Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(e)

    def leaveEvent(self, e) -> None:
        self._set_hover(-1)
        super().leaveEvent(e)

    def mousePressEvent(self, e) -> None:
        self.keyboard_nav = False
        idx = self.indexAt(e.position().toPoint())
        self._pressed_row = idx.row() if idx.isValid() else -1
        self.viewport().update()
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e) -> None:
        self._pressed_row = -1
        self.viewport().update()
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e) -> None:
        self.keyboard_nav = True
        super().keyPressEvent(e)
        self.viewport().update()

    def wheelEvent(self, e) -> None:
        super().wheelEvent(e)
        idx = self.indexAt(self.viewport().mapFromGlobal(self.cursor().pos()))
        self._set_hover(idx.row() if idx.isValid() else -1)

    def changeEvent(self, e) -> None:
        if e.type() == QEvent.Type.PaletteChange:
            self.viewport().update()
        super().changeEvent(e)


def pill_scrollbar_qss(handle="#8a8a96", hover="#a9a9b6", pressed="#c4c4d0",
                       size=12, gap=3):
    r = (size - gap * 2) // 2          # half the handle thickness gives a full pill
    return f"""
    QScrollBar:vertical {{
        background: transparent; width: {size}px; margin: 0;
    }}
    QScrollBar:horizontal {{
        background: transparent; height: {size}px; margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background: {handle}; border-radius: {r}px;
        min-height: 40px; margin: {gap}px;
    }}
    QScrollBar::handle:horizontal {{
        background: {handle}; border-radius: {r}px;
        min-width: 40px; margin: {gap}px;
    }}
    QScrollBar::handle:hover   {{ background: {hover}; }}
    QScrollBar::handle:pressed {{ background: {pressed}; }}
    QScrollBar::add-line, QScrollBar::sub-line,
    QScrollBar::add-page, QScrollBar::sub-page {{
        background: none; border: none; width: 0; height: 0;
    }}
    """


class EdgeFadeEffect(QGraphicsEffect):
    """Edge-to-edge fade mask for scrollable viewports — content dissolves
    smoothly at both ends of the scroll axis."""

    def __init__(self, fade=60, orientation=Qt.Orientation.Vertical,
                 parent=None):
        super().__init__(parent)
        self.fade = fade
        self.orientation = orientation

    def draw(self, painter):
        source = self.sourcePixmap(
            Qt.CoordinateSystem.LogicalMode, QPoint(),
            QGraphicsEffect.GraphicsEffectFlag.NoPad)
        if source.isNull():
            return
        dpr = source.devicePixelRatio()
        w, h = source.width() / dpr, source.height() / dpr
        vertical = self.orientation == Qt.Orientation.Vertical
        length = h if vertical else w
        stop = min(self.fade / max(length, 1), 0.5)
        gradient = QLinearGradient(
            0, 0, 0 if vertical else w, h if vertical else 0)
        gradient.setColorAt(0.0, QColor(0, 0, 0, 0))
        gradient.setColorAt(stop, QColor(0, 0, 0, 255))
        gradient.setColorAt(1.0 - stop, QColor(0, 0, 0, 255))
        gradient.setColorAt(1.0, QColor(0, 0, 0, 0))
        result = QPixmap(source.size())
        result.setDevicePixelRatio(dpr)
        result.fill(Qt.GlobalColor.transparent)
        p = QPainter(result)
        p.drawPixmap(0, 0, source)
        p.setCompositionMode(QPainter.CompositionMode.DestinationIn)
        p.fillRect(0, 0, int(w) + 1, int(h) + 1, gradient)
        p.end()
        painter.drawPixmap(0, 0, result)


def _popup_note_menu(items, gpos, parent=None):
    """Unified note context menu — rama-shell ContextPanel with QMenu fallback.

    items: ("h", title) header | ("s",) separator |
           (label, callable) or (label, callable, danger_bool)
    """
    try:
        from rama_shell_v5.context_panel import Action, ContextPanel
        acts = []
        for it in items:
            if it[0] == "h":
                acts.append(Action.header(it[1]))
            elif it[0] == "s":
                acts.append(Action.sep())
            else:
                danger = len(it) > 2 and it[2]
                acts.append(Action(it[0], it[1], danger=danger))
        font = parent.font() if parent is not None else None
        ContextPanel.show_at(acts, gpos, font)
        return
    except Exception:  # noqa: BLE001 — fall back to a plain QMenu
        pass
    from PySide6.QtWidgets import QMenu
    menu = QMenu(parent)
    for it in items:
        if it[0] == "h":
            continue
        if it[0] == "s":
            menu.addSeparator()
            continue
        a = menu.addAction(it[0])
        fn = it[1]
        a.triggered.connect(lambda _=False, f=fn: f())
    menu.exec(gpos)


class _SquircleCombo(QWidget):
    """QComboBox-compatible API over squircle_select.SquircleSelect.

    Keeps addItem/currentData/findData/blockSignals semantics so every
    existing call site works unchanged; the popup is the painted squircle
    panel with shadow, gliding hover and check mark.
    """

    currentIndexChanged = Signal(int)

    def __init__(self, ui, parent=None):
        super().__init__(parent)
        self._ui = ui
        self._items: list[tuple[str, object]] = []
        self._sel = squircle_select.SquircleSelect(parent=self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._sel)
        self._sel.currentIndexChanged.connect(
            lambda i: self.currentIndexChanged.emit(i))
        self.setSizePolicy(self._sel.sizePolicy())
        self.setMinimumHeight(self._sel.minimumHeight())

    # -- QComboBox-compatible API ---------------------------------------------
    def _push(self) -> None:
        opts = [squircle_select.Option(t, v) for t, v in self._items]
        cur = self._sel.currentIndex()
        self._sel.setOptions(opts, current=cur if 0 <= cur < len(opts) else -1)

    def addItem(self, text: str, data: object = None) -> None:
        self._items.append((text, data))
        first = len(self._items) == 1
        self._push()
        if first:
            self.setCurrentIndex(0)

    def insertItem(self, index: int, text: str, data: object = None) -> None:
        self._items.insert(max(0, min(index, len(self._items))), (text, data))
        self._push()

    def removeItem(self, index: int) -> None:
        if 0 <= index < len(self._items):
            self._items.pop(index)
            self._push()

    def clear(self) -> None:
        self._items.clear()
        self._sel.setOptions([], current=-1)

    def count(self) -> int:
        return len(self._items)

    def findData(self, data: object) -> int:
        for i, (_t, v) in enumerate(self._items):
            if v == data:
                return i
        return -1

    def currentIndex(self) -> int:
        return self._sel.currentIndex()

    def currentText(self) -> str:
        return self._sel.currentText()

    def currentData(self):
        return self._sel.currentValue()

    def setCurrentIndex(self, i: int) -> None:
        self._sel.setCurrentIndex(i)

    def setCurrentText(self, text: str) -> None:
        for i, (t, _v) in enumerate(self._items):
            if t == text:
                self.setCurrentIndex(i)
                return

    def sizeHint(self):
        h = self._sel.sizeHint()
        return h

    def minimumSizeHint(self):
        return self._sel.minimumSizeHint()


class _SquircleMenu(QMenu):
    """Popup menu styled as a rounded squircle-ish card via QSS."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("squircleMenu")


class _StudioPalette(CommandPalette):
    """Command palette that also searches library documents.

    `doc_searcher(query) -> [(id, title, snippet), ...]` is supplied by the
    window; `on_open_doc(doc_id)` navigates. Document hits are listed under the
    action hits and are invoked with Enter just like commands.
    """

    def __init__(self, *args, doc_searcher=None, on_open_doc=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._doc_searcher = doc_searcher or (lambda _q: [])
        self._on_open_doc = on_open_doc or (lambda _i: None)
        self.search.setPlaceholderText("Search commands and documents…")

    def _populate(self, query: str) -> None:
        super()._populate(query)
        needle = query.casefold().strip()
        if not needle or self._doc_searcher is None:
            return
        try:
            hits = self._doc_searcher(needle)
        except Exception:  # noqa: BLE001 - search must never break the palette
            return
        if not hits:
            return
        from PySide6.QtWidgets import QListWidgetItem
        header = QListWidgetItem("Documents")
        header.setFlags(Qt.ItemFlag.NoItemFlags)
        f = header.font()
        f.setBold(True)
        header.setFont(f)
        self.results.addItem(header)
        for doc_id, title, snippet in hits[:8]:
            label = f"{title}   {snippet}" if snippet else title
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, ("doc", doc_id))
            item.setToolTip(snippet or title)
            self.results.addItem(item)

    def _invoke_current(self) -> None:
        item = self.results.currentItem()
        if item is None:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, tuple) and data and data[0] == "doc":
            self._on_open_doc(str(data[1]))
            self.accept()
            return
        super()._invoke_current()


# ---------------------------------------------------------------------------
# Workers
# ---------------------------------------------------------------------------

class _FetchWorker(QThread):
    """Fetch a source off the UI thread. Cleaning happens on the UI thread
    afterwards (it is local CPU work and fast for one document)."""

    done = Signal(object)   # raw Document
    failed = Signal(str)

    def __init__(self, source: str):
        super().__init__()
        self.source = source

    def run(self) -> None:
        try:
            self.done.emit(session.fetch_document(self.source))
        except Exception as exc:  # noqa: BLE001 - surface any failure to the UI
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class _PolishWorker(QThread):
    """Run tfcc.polish against a library document with a local Ollama model."""

    done = Signal(object)   # polished Document
    failed = Signal(str)

    def __init__(self, doc: Document, cfg: dict):
        super().__init__()
        self.doc = doc
        self.cfg = cfg

    def run(self) -> None:
        try:
            from tfcc.models import OllamaModel
            from tfcc.polish import polish_document
            model = OllamaModel(self.cfg["ollama_model"], self.cfg["ollama_url"],
                                allow_remote=self.cfg["allow_remote_models"])
            polished = polish_document(self.doc, model,
                                       threshold=self.cfg["polish_threshold"])
            self.done.emit(polished)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class _BatchWorker(QThread):
    """Run corpus.run_batch off the UI thread."""

    started = Signal(int)                    # total items
    progressed = Signal(int, int, str)       # attempted, total, item
    finished = Signal(object)                # RunReport
    failed = Signal(str)

    def __init__(self, shell: "StudioWindow", source: str, out_dir: str,
                 preset: str, fmt: str, style: str, workers: int,
                 interval: float, retries: int, force: bool,
                 library_path: str):
        super().__init__(shell)
        self.shell = shell
        self.library_path = library_path
        self.source = source
        self.out_dir = out_dir
        self.preset = preset
        self.fmt = fmt
        self.style = style
        self.workers = workers
        self.interval = interval
        self.retries = retries
        self.force = force

    def run(self) -> None:
        try:
            inputs = corpus.plan_inputs(self.source)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"could not plan inputs: {exc}")
            return
        if not inputs:
            self.failed.emit("no items found in the input")
            return
        total = len(inputs)
        attempted = [0]
        self.started.emit(total)

        def fetch(item: str) -> Document:
            attempted[0] += 1
            self.progressed.emit(attempted[0], total, item)
            return session.fetch_document(item, cache_dir=Path(self.out_dir) / ".http-cache")

        lib = None
        try:
            lib = session.open_library(self.library_path)
            manifest = corpus.Manifest(Path(self.out_dir) / "manifest.json")
            report = corpus.run_batch(
                inputs, manifest=manifest, out_dir=self.out_dir,
                fetcher=fetch, processor=session.clean_processor(self.preset),
                library=lib, fmt=self.fmt, citation_style=self.style,
                workers=self.workers, interval=self.interval,
                retries=self.retries, force=self.force,
            )
            self.finished.emit(report)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            if lib is not None:
                lib.close()


class _ChannelWorker(QThread):
    """Resolve a channel/playlist/video-list into video URLs, then run the
    corpus batch one item at a time (fetch -> clean -> collect -> batch save)."""

    started = Signal(int)
    resolved = Signal(object)
    progressed = Signal(int, int, str)
    item_saved = Signal(str, str)
    item_failed = Signal(str, str)
    item_stage = Signal(str, str)
    logline = Signal(str)
    finished = Signal(object, object)         # RunReport, list[Document]
    failed = Signal(str)

    def __init__(self, shell: "StudioWindow", source: str, out_dir: str,
                 preset: str, style: str, fmt: str, interval: float,
                 retries: int, collection: str, library_path: str,
                 workers: int = 1, force: bool = False,
                 source_override: list[str] | None = None):
        super().__init__(shell)
        self.shell = shell
        self.source = source
        self.out_dir = out_dir
        self.preset = preset
        self.style = style
        self.fmt = fmt
        self.interval = interval
        self.retries = retries
        self.collection = collection
        self.library_path = library_path
        self.workers = workers
        self.force = force
        self.source_override = list(source_override or [])
        self._cancelled = False

    @staticmethod
    def _current_item_for(doc: Document) -> str:
        return doc.source_url or ""

    def run(self) -> None:
        if self.source_override:
            inputs = list(self.source_override)
            resolved_items = [{"url": item, "title": item, "duration": None,
                               "thumbnail": ""} for item in inputs]
        else:
            try:
                resolved_items, self._resolve_how = channels.resolve_source_details(
                    self.source)
                inputs = [item["url"] for item in resolved_items]
            except Exception as exc:  # noqa: BLE001
                self.failed.emit(f"could not resolve source: {exc}")
                return
        if not inputs:
            # not a channel/video list — treat as a generic batch source
            # (URL, URL-list file, feed, sitemap or folder)
            try:
                inputs = list(corpus.plan_inputs(self.source))
            except Exception as exc:  # noqa: BLE001
                self.failed.emit(f"could not resolve source: {exc}")
                return
        if not inputs:
            self.failed.emit(
                "no inputs found — paste a channel/playlist URL, video "
                "URLs/IDs, a URL list, feed, sitemap or folder")
            return
        if not resolved_items:
            resolved_items = [{"url": item, "title": item, "duration": None,
                           "thumbnail": ""} for item in inputs]
        metadata_by_url = {str(item.get("url") or ""): item
                           for item in resolved_items}
        self.resolved.emit(resolved_items)
        total = len(inputs)
        self.logline.emit(
            f"resolved {total} item(s) via "
            f"{getattr(self, '_resolve_how', 'source')}")
        self.started.emit(total)
        collected: list[Document] = []
        attempted = [0]
        fetch_calls: dict[str, int] = {}
        saved_details: dict[str, str] = {}

        def storer(doc: Document):
            collected.append(doc)
            item = self._current_item_for(doc)
            t0 = doc.extra.pop("tfcc_fetch_t0", None)
            elapsed = f", {time.monotonic() - t0:.1f}s" if t0 else ""
            try:
                fname = corpus.stable_filename(
                    doc, "txt" if self.fmt == "txt" else "md")
            except Exception:  # noqa: BLE001
                fname = ""
            words = len((doc.text or "").split())
            self.item_stage.emit(item, "cleaned — writing file")
            detail = (
                f"{doc.title or doc.id}  ·  {fname}  ·  "
                f"{len(doc.blocks)} blocks, {words} words{elapsed}")
            saved_details[item] = detail
            fetch_input = str(doc.extra.get("tfcc_fetch_input") or "")
            if fetch_input:
                saved_details[fetch_input] = detail
            return doc.id, True

        def on_saved(item: str, _doc: Document) -> None:
            detail = (saved_details.get(item)
                      or saved_details.get(str(_doc.extra.get("tfcc_fetch_input") or ""))
                      or saved_details.get(self._current_item_for(_doc), "")
                      or f"{_doc.title or _doc.id}")
            self.item_saved.emit(item, detail)

        def fetch(item: str) -> Document:
            n = fetch_calls[item] = fetch_calls.get(item, 0) + 1
            attempted[0] += 1
            self.progressed.emit(attempted[0], total, item)
            if n > 1:
                self.item_stage.emit(item, f"retry attempt {n}…")
            else:
                self.item_stage.emit(item, "fetching transcript…")
            try:
                doc = session.fetch_document(
                    item, cache_dir=Path(self.out_dir) / ".http-cache")
            except Exception as exc:  # noqa: BLE001
                self.item_failed.emit(item, f"{type(exc).__name__}: {exc}")
                raise
            doc.extra["tfcc_fetch_input"] = item
            metadata = metadata_by_url.get(item, {})
            if metadata.get("channel"):
                doc.extra["channel"] = metadata["channel"]
            if metadata.get("playlist"):
                doc.extra["playlist"] = metadata["playlist"]
            doc.extra["tfcc_fetch_t0"] = time.monotonic()
            self.item_stage.emit(
                item, f"fetched — {len(doc.blocks)} blocks, "
                      f"{len((doc.text or '').split())} words, "
                      f"{doc.source_type}")
            return doc

        lib = None
        try:
            lib = session.open_library(self.library_path)
            manifest = corpus.Manifest(Path(self.out_dir) / "channel-manifest.json")
            manifest.ensure(inputs)
            already = sum(
                1 for i in inputs
                if not self.force and manifest.entries[i].status == "done")
            if already:
                self.logline.emit(
                    f"{already} item(s) already done in manifest — "
                    "skipping (Re-run done redoes them)")
            report = corpus.run_batch(
                inputs, manifest=manifest, out_dir=self.out_dir,
                fetcher=fetch,
                processor=session.clean_processor(self.preset),
                storer=storer, fmt=self.fmt, citation_style=self.style,
                workers=self.workers, interval=self.interval,
                retries=self.retries, force=self.force,
                cancel=lambda: self._cancelled,
                on_saved=on_saved,
            )
            # batch save: everything lands in the library at the end
            saved = dup = 0
            for doc in collected:
                doc_id, is_new = lib.add(doc)
                if self.collection:
                    lib.add_to_collection(self.collection, doc_id)
                playlist = str(doc.extra.get("playlist") or "")
                lib.tag(doc_id, *channels.automatic_tags(
                    source_name=doc.source_name, playlist=playlist,
                    collection=self.collection))
                saved += 1 if is_new else 0
                dup += 0 if is_new else 1
            # combined citations file
            cite_path = Path(self.out_dir) / f"citations-{self.style}.txt"
            try:
                citation_docs: dict[str, Document] = {}
                for entry in manifest.entries.values():
                    if entry.status != "done" or not entry.doc_id:
                        continue
                    try:
                        citation_docs[entry.doc_id] = lib.get(entry.doc_id)
                    except KeyError:
                        self.logline.emit(
                            f"citation skipped for missing library document {entry.doc_id}")
                lines = [session.citation(doc, self.style)[0]
                         for doc in citation_docs.values()]
                cite_path.write_text(
                    "\n\n".join(lines), encoding="utf-8")
                self.logline.emit(f"citations ({self.style}) → {cite_path}")
            except Exception as exc:  # noqa: BLE001
                self.logline.emit(f"citations file failed: {exc}")
            self.logline.emit(
                f"library ← {saved} new, {dup} duplicate(s) "
                f"({self.library_path})"
                + (f"  ·  collection '{self.collection}'"
                   if self.collection else ""))
            self.logline.emit(f"index → {Path(self.out_dir) / 'index.md'}")
            self.finished.emit(report, collected)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            if lib is not None:
                lib.close()


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

class _SvgLoader(QWidget):
    """Plays assets/loading.svg. QtSvg can't run SMIL, so Qt drives a
    spin + pulse around the artwork — reads as the same loader."""

    def __init__(self, path, size: int = 28, parent=None):
        super().__init__(parent)
        self._renderer = QSvgRenderer(str(path))
        self._angle = 0.0
        self._t = 0.0
        self.setFixedSize(size, size)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    def _tick(self) -> None:
        self._t += 1
        self._angle = (self._angle + 6.0) % 360.0
        self.update()

    def start(self) -> None:
        self.show()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def paintEvent(self, _e) -> None:
        if not self._renderer.isValid():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = float(min(self.width(), self.height()))
        p.translate(self.width() / 2.0, self.height() / 2.0)
        p.rotate(self._angle)
        p.scale(1.0 + 0.06 * math.sin(self._t / 8.0),
                1.0 + 0.06 * math.sin(self._t / 8.0))
        p.translate(-side / 2.0, -side / 2.0)
        self._renderer.render(p, QRectF(0, 0, side, side))


def _auto_scrollbars(widget: QWidget, *, hide_ms: int = 900) -> None:
    """Overlay-style scrollbar: the pill only appears while the area scrolls.
    Sets a `scrolling` dynamic property the QSS keys off, auto-clearing."""
    def _flash(_v=None) -> None:
        widget.setProperty("scrolling", True)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        QTimer.singleShot(hide_ms, _clear)

    def _clear() -> None:
        if widget.property("scrolling"):
            widget.setProperty("scrolling", False)
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    for bar in (widget.verticalScrollBar(), widget.horizontalScrollBar()):
        if bar is not None:
            bar.valueChanged.connect(_flash)
            bar.rangeChanged.connect(_flash)


def _rich_page():
    """RichPage if QtWebEngine is available, else None."""
    try:
        from workspaces.viewer.rich_workspace import RichPage
        return RichPage()
    except Exception:  # noqa: BLE001
        return None


class _OutputViewer(QWidget):
    """VRIE — View/Read/Interact/Edit workspace for cleaned output.

    Permanent workspace tab (view-only): the interactive rich rendering
    (RichPage artifact cards) with a QTextBrowser fallback when WebEngine
    is unavailable. The eye button and the Viewer tab both land here.
    """

    def __init__(self, editor: "_EditorPage", windowed: bool = True):
        super().__init__(None)
        self.editor = editor
        self._windowed = windowed
        self._engine_started = False
        if windowed:
            self.setWindowTitle("Cleaned output — TFCC")
            self.resize(980, 740)
        self._fed_md = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)

        self.stack = QStackedWidget()
        # index 0 = loading card (shown until the WebEngine page is ready);
        # index 1 = rich page or QTextBrowser fallback
        load_card = QWidget()
        ll = QVBoxLayout(load_card)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(10)
        self.loader = _SvgLoader(
            Path(__file__).parent / "assets" / "loading.svg", size=44,
            parent=load_card)
        ll.addStretch(1)
        ll.addWidget(self.loader, 0, Qt.AlignHCenter)
        self.load_label = QLabel("Loading rich viewer…")
        self.load_label.setAlignment(Qt.AlignCenter)
        ll.addWidget(self.load_label)
        ll.addStretch(1)
        self.stack.addWidget(load_card)

        self.rich_page = None
        self._rich_tried = False
        lay.addWidget(self.stack, 1)

        if windowed:
            self.show()
            # Let the blank window paint first, then spin up the engine off the
            # same call stack — creating QWebEngineView synchronously on click
            # was crashing the app.
            QTimer.singleShot(60, self._boot_engine)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._windowed:
            self._boot_engine()

    def _boot_engine(self) -> None:
        if self._engine_started:
            return
        self._engine_started = True
        QTimer.singleShot(60, self._ensure_rich)

    # -- engine bootstrap ----------------------------------------------------
    def _ensure_rich(self) -> None:
        if self._rich_tried:
            return
        self._rich_tried = True
        self.loader.start()
        self.load_label.setText("Loading rich engine…")
        QApplication.processEvents()
        try:
            self.rich_page = _rich_page()
        except Exception:  # noqa: BLE001
            self.rich_page = None
        if self.rich_page is not None:
            self.stack.insertWidget(1, self.rich_page)
            surface = self.rich_page
        else:
            fallback = QTextBrowser()
            fallback.setProperty("_preserve_native_context_menu", True)
            fallback.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)
            fallback.setOpenExternalLinks(True)
            self.stack.insertWidget(1, fallback)
            self._rich_fallback = fallback
            surface = fallback
        self._install_viewer_context(surface)
        self.loader.stop()
        self.load_label.setText("")
        self._feed_rich(self._fed_md)
        self.stack.setCurrentIndex(1)
        QApplication.processEvents()

    # -- context menu ---------------------------------------------------------
    def _install_viewer_context(self, widget: QWidget) -> None:
        """Keep native text selection menus available in the Viewer."""
        widget.setProperty("_viewer_native_text_services", True)
        if isinstance(widget, QTextBrowser):
            widget.setProperty("_preserve_native_context_menu", True)
        widget.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)

    # -- data ---------------------------------------------------------------
    def set_markdown(self, md: str) -> None:
        self._fed_md = md
        self._feed_rich(md)

    def _feed_rich(self, md: str) -> None:
        if self.rich_page is not None:
            try:
                self.rich_page.clear()
                if md.strip():
                    self.rich_page.begin()
                    self.rich_page.stream(md)
                    self.rich_page.end()
            except Exception:  # noqa: BLE001
                pass
        elif hasattr(self, "_rich_fallback"):
            doc = QTextDocument()
            doc.setMarkdown(md)
            self._rich_fallback.setHtml(doc.toHtml())


class _EditorPage(QWidget):
    """The home page: fetch or paste, then clean, cite, save or file away."""

    fetch_requested = Signal(str)
    stop_fetch_requested = Signal()
    open_file_requested = Signal()
    clean_requested = Signal()
    copy_requested = Signal()
    save_requested = Signal()
    add_to_library_requested = Signal()
    diff_requested = Signal()
    quality_requested = Signal()

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        self.setAcceptDrops(True)
        self._doc_language = ""
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        # -- fetch row ---------------------------------------------------------
        row = QHBoxLayout()
        row.setSpacing(shell.ui.s(8))
        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText(
            "YouTube or video URL, web page, file, feed — or paste text below")
        self.source_edit.returnPressed.connect(self._emit_fetch)
        row.addWidget(self.source_edit, 1)
        self.fetch_btn = QPushButton("Fetch")
        self.fetch_btn.clicked.connect(self._emit_fetch)
        row.addWidget(self.fetch_btn)
        self.fetch_loader = _SvgLoader(
            Path(__file__).parent / "assets" / "loading.svg",
            size=shell.ui.s(30))
        row.addWidget(self.fetch_loader)
        self.stop_btn = QPushButton("✕")
        self.stop_btn.setFixedSize(shell.ui.s(26), shell.ui.s(26))
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.setToolTip("Stop the running fetch")
        self.stop_btn.setVisible(False)
        self.stop_btn.clicked.connect(self.stop_fetch_requested.emit)
        row.addWidget(self.stop_btn)
        self.open_btn = QPushButton("Open file…")
        self.open_btn.clicked.connect(self.open_file_requested)
        row.addWidget(self.open_btn)

        self.preset_combo = _SquircleCombo(shell.ui)
        self.preset_combo.addItem("auto", "auto")
        for name in session.preset_names():
            self.preset_combo.addItem(name, name)
        self.preset_combo.setToolTip("Cleaning preset")
        row.addWidget(self.preset_combo)

        self.style_combo = _SquircleCombo(shell.ui)
        for style in citations.STYLES:
            self.style_combo.addItem(style.upper(), style)
        self.style_combo.setToolTip("Citation style")
        row.addWidget(self.style_combo)

        layout.addLayout(row)

        # -- action row (all buttons up top) --------------------------------------
        actions = QHBoxLayout()
        actions.setSpacing(shell.ui.s(8))
        self.notes_btn = QPushButton("Notes")
        self.notes_btn.clicked.connect(lambda: self.set_notes_open(not self._notes_open))
        actions.addWidget(self.notes_btn)
        self.markdown_cb = QPushButton("Markdown")
        self.markdown_cb.setObjectName("mdToggle")
        self.markdown_cb.setCheckable(True)
        self.markdown_cb.setChecked(True)
        self.markdown_cb.setToolTip("Show cleaned text as rich markdown")
        actions.addWidget(self.markdown_cb)
        for text, signal in (
            ("Clean", self.clean_requested),
            ("Copy", self.copy_requested),
            ("Add to library", self.add_to_library_requested),
            ("Diff", self.diff_requested),
            ("Quality", self.quality_requested),
        ):
            btn = QPushButton(text)
            btn.clicked.connect(lambda _=False, s=signal: s.emit())
            actions.addWidget(btn)

        # save-to-folder: once chosen it becomes the default save target
        self.save_folder_edit = QLineEdit()
        self.save_folder_edit.setPlaceholderText("Save folder…")
        self.save_folder_edit.setClearButtonEnabled(True)
        self.save_folder_edit.setMaximumWidth(shell.ui.s(180))
        self.save_folder_edit.setToolTip(
            "Folder that Save writes to — becomes the default once chosen")
        try:
            self.save_folder_edit.setText(
                str(shell.prefs.get("tfcc.save_folder", "") or ""))
        except Exception:  # noqa: BLE001
            pass
        actions.addWidget(self.save_folder_edit)
        folder_btn = QPushButton("…")
        folder_btn.setFixedWidth(shell.ui.s(28))
        folder_btn.setToolTip("Choose save folder")
        folder_btn.clicked.connect(self._choose_save_folder)
        actions.addWidget(folder_btn)
        self.save_btn = QPushButton("Save…")
        self.save_btn.clicked.connect(self.save_requested.emit)
        actions.addWidget(self.save_btn)
        self.save_loader = _SvgLoader(
            Path(__file__).parent / "assets" / "loading.svg",
            size=shell.ui.s(22))
        actions.addWidget(self.save_loader)
        actions.addStretch(1)
        layout.addLayout(actions)

        # -- fetch queue: sources waiting for the current fetch to finish --------
        self.out_raw = ""
        self.queue_list = _RoundedList()
        self.queue_list.setMaximumHeight(shell.ui.s(96))
        self.queue_list.setVisible(False)
        self.queue_list.setToolTip("Fetch queue — items run one at a time")
        layout.addWidget(self.queue_list)


        # -- split editors + retractable notes panel -----------------------------
        mid = QHBoxLayout()
        mid.setSpacing(0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        left.setMinimumHeight(shell.ui.s(360))
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        self.raw_label = QLabel("Raw text")
        self.raw_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.raw_label.setFixedHeight(shell.ui.s(30))
        self.raw_edit = QPlainTextEdit()
        self.raw_edit.setPlaceholderText(
            "Paste a transcript here, or fetch one above…")
        self.raw_edit.textChanged.connect(self._update_counts)
        _auto_scrollbars(self.raw_edit)
        _install_edge_jump(self.raw_edit)
        left_layout.addWidget(self.raw_edit, 1)
        left_layout.addWidget(self.raw_label)
        splitter.addWidget(left)

        right = QWidget()
        right.setMinimumHeight(shell.ui.s(360))
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        self.output = QPlainTextEdit()
        _auto_scrollbars(self.output)
        _install_edge_jump(self.output)
        self.output.setPlaceholderText("Cleaned text appears here — editable")
        self.output.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.output_rich = QTextBrowser()
        _auto_scrollbars(self.output_rich)
        _install_edge_jump(self.output_rich)
        self.output_rich.setOpenExternalLinks(True)
        self.output_stack = QStackedWidget()
        self.output_stack.addWidget(self.output)
        self.output_stack.addWidget(self.output_rich)
        right_layout.addWidget(self.output_stack, 1)
        stats_row = QWidget()
        stats_row.setFixedHeight(shell.ui.s(30))
        srl = QHBoxLayout(stats_row)
        srl.setContentsMargins(0, 0, 0, 0)
        srl.setSpacing(self.shell.ui.s(6))
        self.out_label = QLabel("Cleaned text")
        self.out_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        srl.addWidget(self.out_label, 1)
        self.output_view_btn = _FrameIconButton(
            "eye", self.shell.ui, "Open cleaned output in the Viewer workspace")
        self.output_view_btn.scale = 0.65          # ~26px, same height as edge-jump
        self.output_view_btn.rescale()
        self.output_view_btn.clicked.connect(self._open_output_window)
        srl.addWidget(self.output_view_btn)
        self.output_update_btn = QPushButton("Update")
        self.output_update_btn.setFixedHeight(self.shell.ui.s(26))
        self.output_update_btn.setToolTip(
            "Push edited cleaned text everywhere: library, Viewer, Document")
        self.output_update_btn.clicked.connect(self._request_update)
        srl.addWidget(self.output_update_btn)
        right_layout.addWidget(stats_row)
        self.markdown_cb.toggled.connect(self._sync_output_view)
        self._out_block = False
        self.output.textChanged.connect(self._on_output_edited)
        self.out_raw = ""
        splitter.addWidget(right)
        splitter.setSizes([480, 480])
        mid.addWidget(splitter, 1)
        self.notes_panel = self._build_notes_panel()
        mid.addWidget(self.notes_panel)
        layout.addLayout(mid, 1)

        self._notes_anim: QPropertyAnimation | None = None
        self._notes_open = False

        # -- status line ----------------------------------------------------------
        self.status_label = QLabel("")
        self.status_label.setObjectName("fieldHint")
        layout.addWidget(self.status_label)
        self._update_counts()

    # -- notes panel (1.x style: pill cards, slides in from the right) -----------
    def _build_notes_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("notesPanel")
        panel.setMaximumWidth(0)
        panel.setVisible(False)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(self.shell.ui.s(10), self.shell.ui.s(10),
                                  self.shell.ui.s(10), self.shell.ui.s(10))
        layout.setSpacing(self.shell.ui.s(8))

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        toggle = self.shell._icon_button("sidebar", "Toggle notes panel")
        toggle.clicked.connect(lambda: self.set_notes_open(not self._notes_open))
        header.addWidget(toggle)
        header.addStretch(1)
        layout.addLayout(header)

        self.notes_list = _RoundedList()
        self.notes_list.setObjectName("notesList")
        self.notes_list.setItemDelegate(_NoteDelegate(self.shell.ui, self.notes_list))
        self.notes_list.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.notes_list.setViewportMargins(0, 0, 0, self.shell.ui.s(38))
        self.notes_list.itemClicked.connect(self._on_note_clicked)
        self.notes_list.itemActivated.connect(self._on_note_clicked)
        self.notes_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.notes_list.customContextMenuRequested.connect(self._note_card_menu)
        layout.addWidget(self.notes_list, 1)

        # Floating delete chip overlaid on the list's bottom-right corner.
        self._notes_delete_btn = QPushButton("Delete", self.notes_list)
        self._notes_delete_btn.setObjectName("notesDeleteOverlay")
        self._notes_delete_btn.setFixedSize(self.shell.ui.s(64), self.shell.ui.s(30))
        self._notes_delete_btn.clicked.connect(self._delete_note)
        self.notes_list.viewport().installEventFilter(self)
        self._place_notes_delete()
        self.shell.ui.add_qss("""
            QPushButton#notesDeleteOverlay {
                background: $card; color: $text;
                border: 2px solid $border; border-radius: $radius;
                padding: 4px 10px;
            }
            QPushButton#notesDeleteOverlay:hover { border-color: $accent; }
        """)
        return panel

    def _place_notes_delete(self) -> None:
        btn = getattr(self, "_notes_delete_btn", None)
        lst = getattr(self, "notes_list", None)
        if btn is None or lst is None:
            return
        btn.move(lst.width() - btn.width() - self.shell.ui.s(10),
                 lst.height() - btn.height() - self.shell.ui.s(10))

    def eventFilter(self, obj, event):
        if (event.type() == QEvent.Type.Resize
                and obj is getattr(self, "notes_list", None)):
            self._place_notes_delete()
        elif (event.type() == QEvent.Type.MouseButtonRelease
                and obj is getattr(self, "notes_list", None) and
                getattr(self, "notes_list", None) is not None and
                obj is self.notes_list.viewport()):
            pos = event.position().toPoint()
            if pos.x() > self.notes_list.viewport().width() - 30:
                self._note_card_menu(pos)
                return True
            self.notes_list.updateGeometries()
        return super().eventFilter(obj, event)

    def _open_output_window(self, rich: bool = True) -> None:
        """Switch to the Viewer workspace tab — rich artifacts by default."""
        viewer = getattr(self.shell, "output_viewer", None)
        if viewer is None:
            self.shell._v4_page("viewer")
            viewer = getattr(self.shell, "output_viewer", None)
        if viewer is None:
            return
        viewer.set_markdown(self.out_raw)
        self.shell.show_page("viewer")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        panel = getattr(self, "notes_panel", None)
        if panel is not None and panel.isVisible():
            panel.setMaximumWidth(self._notes_panel_max_width())

    def _notes_panel_max_width(self) -> int:
        """Panel width tracks the page: 340 logical px, shrinking on small windows."""
        return max(self.shell.ui.s(180), min(self.shell.ui.s(340), self.width() // 3))

    def set_notes_open(self, visible: bool) -> None:
        self._notes_open = visible
        panel = getattr(self, "notes_panel", None)
        if panel is None:
            return
        anim = self._notes_anim
        if anim is None:
            anim = QPropertyAnimation(panel, b"maximumWidth", self)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.finished.connect(self._on_notes_anim_finished)
            self._notes_anim = anim
        anim.stop()
        anim.setTargetObject(panel)
        anim.setDuration(self.shell.ui.ms("transition_ms"))
        if visible:
            panel.setVisible(True)
            self.refresh_notes()
            anim.setStartValue(0)
            anim.setEndValue(self._notes_panel_max_width())
        else:
            anim.setStartValue(panel.width())
            anim.setEndValue(0)
        anim.start()

    def _on_notes_anim_finished(self) -> None:
        panel = getattr(self, "notes_panel", None)
        if panel is not None and not self._notes_open:
            panel.hide()

    def refresh_notes(self) -> None:
        """Reload the notes panel from the shared Manas notes store."""
        if not hasattr(self, "notes_list"):
            return
        shell = self.shell
        notes = [n for n in shell._manas_notes_all()
                 if not getattr(n, "trashed", False)]
        notes.sort(key=lambda n: (not getattr(n, "pinned", False),
                                  -getattr(n, "updated_at", 0)))
        self.notes_list.clear()
        first = QListWidgetItem("＋  Create a new note")
        first.setData(Qt.ItemDataRole.UserRole, "newnote")
        first.setData(Qt.ItemDataRole.FontRole,
                      QFont(self.notes_list.font()).bold())
        self.notes_list.addItem(first)
        if not notes:
            empty = QListWidgetItem("No notes yet")
            empty.setFlags(empty.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.notes_list.addItem(empty)
            return
        for n in notes[:50]:
            item = QListWidgetItem(n.title or "Untitled")
            item.setData(Qt.ItemDataRole.UserRole, n.id)
            self.notes_list.addItem(item)
            item.setSizeHint(QSize(-1, shell.ui.s(34)))

    def _note_at_pos(self, pos):
        it = self.notes_list.itemAt(pos)
        if it is None:
            return None
        return it.data(Qt.ItemDataRole.UserRole)

    def _note_card_menu(self, pos) -> None:
        note_id = self._note_at_pos(pos)
        if not note_id or note_id == "newnote":
            return
        note = self._manas_note(note_id)
        title = (note.title if note else "") or "Untitled"
        pinned = getattr(note, "pinned", False)
        nid = str(note_id)
        _popup_note_menu([
            ("h", title),
            ("Open", lambda: self.shell._open_manas_note(nid)),
            ("s",),
            ("Rename…", lambda: self._rename_note(note_id)),
            ("Unpin" if pinned else "Pin", lambda: self._pin_note(note_id)),
            ("Duplicate", lambda: self.shell._duplicate_manas_note(nid)),
            ("s",),
            ("Move to trash", lambda: self._delete_note(note_id), True),
        ], self.notes_list.viewport().mapToGlobal(pos), self)

    def _manas_note(self, note_id: str):
        try:
            return self.shell._ensure_manas_store().get_note(str(note_id))
        except Exception:  # noqa: BLE001
            return None

    def _rename_note(self, note_id: str) -> None:
        note = self._manas_note(note_id)
        if note is None:
            return
        title, ok = QInputDialog.getText(
            self, "Rename note", "Title:", text=note.title)
        if ok and title.strip():
            note.title = title.strip()
            note.updated_at = time.time()
            store = self.shell._ensure_manas_store()
            store.save_note(note)
            store.flush()
            self.shell._sync_manas_views()

    def _pin_note(self, note_id: str) -> None:
        note = self._manas_note(note_id)
        if note is not None:
            note.pinned = not getattr(note, "pinned", False)
            note.updated_at = time.time()
            store = self.shell._ensure_manas_store()
            store.save_note(note)
            store.flush()
            self.shell._sync_manas_views()

    def _new_manas_note(self) -> None:
        self.shell._new_manas_note()

    def _on_note_clicked(self, item: QListWidgetItem) -> None:
        nid = item.data(Qt.ItemDataRole.UserRole)
        if nid == "newnote":
            self.shell._new_manas_note()
        elif nid:
            self.shell._open_manas_note(str(nid))

    def _delete_note(self, note_id: str | None = None) -> None:
        if note_id is None:
            item = self.notes_list.currentItem()
            if item is None:
                return
            note_id = item.data(Qt.ItemDataRole.UserRole)
        if not note_id or note_id == "newnote":
            return
        note = self._manas_note(note_id)
        if note is None:
            return
        answer = QMessageBox.question(
            self, "Move to trash",
            f"Move “{note.title or 'Untitled'}” to trash?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Yes:
            return
        note.trashed = True
        note.trashed_at = time.time()
        note.updated_at = time.time()
        store = self.shell._ensure_manas_store()
        store.save_note(note)
        store.flush()
        ed = getattr(self.shell, "manas_editor", None)
        if ed is not None and getattr(ed, "note", None) is not None \
                and ed.note.id == note.id:
            nxt = next((n for n in store.load_notes() if not n.trashed), None)
            ed.set_note(nxt)
        self.shell._sync_manas_views()
        self.shell._refresh_drawer()
        self.shell.set_status("Note moved to trash", 3000)

    def _emit_fetch(self) -> None:
        src = self.source_edit.text().strip()
        if src:
            self.fetch_requested.emit(src)
        else:
            self.clean_requested.emit()

    def _update_counts(self) -> None:
        raw_words = len(self.raw_edit.toPlainText().split())
        out_words = len(self.out_raw.split())
        minutes = max(1, -(-out_words // 230))
        lang = f" · {self._doc_language}" if self._doc_language else ""
        self.raw_label.setText(f"Raw text — {raw_words:,} words")
        self.out_label.setText(f"Cleaned text — {out_words:,} words · ~{minutes} min{lang}")

    def set_language(self, language: str) -> None:
        self._doc_language = language or ""
        self._update_counts()

    def set_fetching(self, on: bool) -> None:
        if on:
            self.fetch_loader.start()
        else:
            self.fetch_loader.stop()
        self.fetch_btn.setText("Fetching…" if on else "Fetch")
        self.stop_btn.setVisible(on)

    def set_saving(self, on: bool) -> None:
        if on:
            self.save_loader.start()
        else:
            self.save_loader.stop()
        self.save_btn.setEnabled(not on)

    def save_folder(self) -> str:
        return self.save_folder_edit.text().strip()

    def _choose_save_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Save documents to folder",
            self.save_folder_edit.text() or str(Path.home()))
        if path:
            self.save_folder_edit.setText(path)
            try:
                self.shell.prefs.set("tfcc.save_folder", path)
            except Exception:  # noqa: BLE001
                pass

    def set_queue(self, sources: list[str]) -> None:
        """Show the pending fetch queue (empty hides the list)."""
        self.queue_list.clear()
        for src in sources:
            self.queue_list.addItem(f"Queued: {src}")
        self.queue_list.setVisible(bool(sources))

    # -- drag and drop ------------------------------------------------------------
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        for url in event.mimeData().urls():
            local = url.toLocalFile()
            src = local or url.toString()
            if src:
                self.fetch_requested.emit(src)

    # -- used by the window ----------------------------------------------------
    def preset(self) -> str:
        return str(self.preset_combo.currentData() or "auto")

    def style(self) -> str:
        return str(self.style_combo.currentData() or "apa")

    def markdown(self) -> bool:
        return self.markdown_cb.isChecked()

    def _render_rich(self) -> None:
        """Render the current markdown source to HTML for the preview pane."""
        doc = QTextDocument()
        doc.setMarkdown(self.out_raw)
        self.output_rich.setHtml(doc.toHtml())

    def _sync_output_view(self, on: bool | None = None) -> None:
        show_rich = self.markdown_cb.isChecked() if on is None else on
        self.output_stack.setCurrentWidget(
            self.output_rich if show_rich else self.output)
        if show_rich:
            self._render_rich()

    def _on_output_edited(self) -> None:
        """Keep out_raw in sync with manual edits so markdown preview,
        Viewer and Save all see the updated text."""
        if self._out_block:
            return
        self.out_raw = self.output.toPlainText()
        if self.markdown_cb.isChecked():
            self._render_rich()

    def _request_update(self) -> None:
        self.shell._propagate_cleaned_edits(self)

    def output_text(self) -> str:
        return self.output.toPlainText()

    def _sync_output_window(self) -> None:
        win = getattr(self.shell, "output_viewer", None)
        if win is not None:
            win.set_markdown(self.out_raw)

    def set_output(self, text: str, markdown: bool | None = None) -> None:
        # Markdown checked → rich preview; unchecked → editable markdown source.
        self.out_raw = text
        self._out_block = True
        try:
            self.output.setPlainText(text)
        finally:
            self._out_block = False
        if self.markdown_cb.isChecked():
            self._render_rich()
        self._update_counts()
        self._sync_output_window()


class _AssistantPage(QWidget):
    """Research assistant: RichWorkspace chat over the TFCC library.

    The responder searches the SQLite library and streams matching document
    excerpts back as markdown. /commands and code blocks come free from
    RichWorkspace.
    """

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        try:
            from workspaces.viewer.rich_workspace import RichWorkspace
            self.ws = RichWorkspace(self, responder=self._respond)
        except Exception as exc:  # noqa: BLE001
            lay.addWidget(QLabel(
                f"RichWorkspace unavailable: {exc}\n"
                "Install PySide6-WebEngine to enable the assistant."))
            lay.addStretch(1)
            self.ws = None
            return
        self._wire_commands()
        lay.addWidget(self.ws, 1)

    # -- responder: keyword-search the library, stream excerpts ------------
    def _respond(self, page, text: str, atts):
        lib = self.shell.library()
        query = (text or "").strip()
        if not query:
            yield "Ask about your library — e.g. a topic, title, or author."
            return
        try:
            hits = lib.search(query, limit=5)
        except Exception:  # noqa: BLE001
            hits = []
        if not hits:
            yield (f"No library documents matched **{query}**.\n\n"
                   "Try the Library tab to add documents first.")
            return
        yield f"Found {len(hits)} document(s) for **{query}**:\n"
        for h in hits:
            title = getattr(h, "title", None) or str(h)
            snippet = ""
            try:
                doc = lib.get(h.id) if hasattr(lib, "get") else None
                if doc is not None:
                    snippet = (doc.text or "")[:400].replace("\n", " ")
            except Exception:  # noqa: BLE001
                pass
            yield (f"\n### {title}\n\n{snippet}…\n\n"
                   f"*Open it from the Library or Document tab.*\n")

    def _wire_commands(self):
        ws = self.ws

        @ws.command("library", "list library documents")
        def _lib(ws_, page, args):
            lib = self.shell.library()
            try:
                docs = lib.list_documents(limit=20)
            except Exception:  # noqa: BLE001
                docs = []
            page.add_message("\n".join(
                f"- **{getattr(d, 'title', d)}**" for d in docs) or "Library is empty.")

        @ws.command("current", "show the document open in the editor")
        def _cur(ws_, page, args):
            doc = getattr(self.shell, "_current_doc", None)
            if doc is None:
                page.add_message("No document is open.")
            else:
                page.add_message(
                    f"**{doc.title}** — {doc.word_count:,} words, "
                    f"{len(doc.blocks)} blocks.\n\n"
                    f"Source: {doc.source_url or doc.source_name or 'pasted'}")


class _LibraryPage(QWidget):
    """Search and browse the SQLite library."""

    open_requested = Signal(str)

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        row = QHBoxLayout()
        row.setSpacing(shell.ui.s(8))
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search the library…")
        self.search_edit.textChanged.connect(self._schedule_refresh)
        row.addWidget(self.search_edit, 1)
        self.collection_combo = _SquircleCombo(self.shell.ui)
        self.collection_combo.addItem("All documents", "")
        self.collection_combo.currentIndexChanged.connect(lambda _=0: self.refresh())
        row.addWidget(self.collection_combo)
        self.count_label = QLabel("")
        row.addWidget(self.count_label)
        layout.addLayout(row)

        # -- per-document organisation -----------------------------------------
        org = QHBoxLayout()
        org.setSpacing(shell.ui.s(8))
        org.addWidget(QLabel("Selected:"))
        self.tag_btn = QPushButton("Tag…")
        self.tag_btn.clicked.connect(self._tag_selected)
        org.addWidget(self.tag_btn)
        self.folder_btn = QPushButton("Add to folder…")
        self.folder_btn.clicked.connect(self._folder_selected)
        org.addWidget(self.folder_btn)
        self.review_btn = QPushButton("Review queue")
        self.review_btn.setToolTip("Documents not opened recently")
        self.review_btn.clicked.connect(self._show_review_queue)
        org.addWidget(self.review_btn)
        org.addStretch(1)
        layout.addLayout(org)

        self.list = _RoundedList()
        self.list.itemActivated.connect(self._open_item)
        self.list.itemDoubleClicked.connect(self._open_item)
        layout.addWidget(self.list, 1)

        # j/k move the selection like a file manager; Enter opens.
        self.list.viewport().installEventFilter(self)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(250)
        self._debounce.timeout.connect(self.refresh)

    def on_show(self) -> None:
        self._load_collections()
        self.refresh()

    def _schedule_refresh(self) -> None:
        self._debounce.start()

    def _load_collections(self) -> None:
        lib = self.shell.library()
        current = self.collection_combo.currentData()
        self.collection_combo.blockSignals(True)
        self.collection_combo.clear()
        self.collection_combo.addItem("All documents", "")
        for name in lib.collections():
            self.collection_combo.addItem(f"◈ {name}", name)
        idx = self.collection_combo.findData(current or "")
        self.collection_combo.setCurrentIndex(max(0, idx))
        self.collection_combo.blockSignals(False)

    def refresh(self) -> None:
        lib = self.shell.library()
        query = self.search_edit.text().strip()
        collection = self.collection_combo.currentData() or None
        if query:
            rows = lib.search(query, limit=100)
            for r in rows:
                r.setdefault("snippet", "")
        else:
            rows = lib.list(collection=collection)
        self.list.clear()
        if not rows:
            empty = QListWidgetItem("Library is empty — fetch or paste on the Studio page")
            empty.setFlags(empty.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.list.addItem(empty)
        for r in rows:
            title = r.get("title") or "(untitled)"
            meta = " · ".join(x for x in (
                r.get("source_type", ""),
                (r.get("published") or r.get("retrieved") or "")[:10],
            ) if x)
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, r["id"])
            if meta:
                item.setToolTip(meta + (f"\n{r['snippet']}" if r.get("snippet") else ""))
            elif r.get("snippet"):
                item.setToolTip(r["snippet"])
            self.list.addItem(item)
            item.setText("")
            eye = self.shell._doc_eye_widget(str(r["id"]), title)
            self.list.setItemWidget(item, eye)
            item.setSizeHint(QSize(-1, self.shell.ui.s(34)))
        n = self.list.count()
        self.count_label.setText(f"{n} document{'s' if n != 1 else ''}")

    def eventFilter(self, obj, event):
        if obj is self.list.viewport() and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            row = self.list.currentRow()
            count = self.list.count()
            if key == Qt.Key.Key_J and row < count - 1:
                self.list.setCurrentRow(row + 1)
                return True
            if key == Qt.Key.Key_K and row > 0:
                self.list.setCurrentRow(row - 1)
                return True
        return super().eventFilter(obj, event)

    def _selected_doc_id(self) -> str | None:
        item = self.list.currentItem()
        if item is None:
            return None
        doc_id = item.data(Qt.ItemDataRole.UserRole)
        return str(doc_id) if doc_id else None

    def _tag_selected(self) -> None:
        doc_id = self._selected_doc_id()
        if not doc_id:
            self.shell.set_status("Select a document first", 3000)
            return
        lib = self.shell.library()
        current = ", ".join(lib.tags_of(doc_id))
        text, ok = QInputDialog.getText(
            self, "Tags", "Tags (comma separated):", text=current)
        if not ok:
            return
        wanted = {t.strip() for t in text.split(",") if t.strip()}
        for tag in wanted - set(lib.tags_of(doc_id)):
            lib.tag(doc_id, tag)
        for tag in set(lib.tags_of(doc_id)) - wanted:
            lib.untag(doc_id, tag)
        self.shell.set_status(f"Tags: {', '.join(sorted(wanted)) or '(none)'}", 3000)
        self.refresh()

    def _folder_selected(self) -> None:
        doc_id = self._selected_doc_id()
        if not doc_id:
            self.shell.set_status("Select a document first", 3000)
            return
        lib = self.shell.library()
        existing = ", ".join(lib.collections())
        text, ok = QInputDialog.getText(
            self, "Add to folder",
            f"Folder name{f' (existing: {existing})' if existing else ''}:", text="")
        name = (text or "").strip()
        if not ok or not name:
            return
        lib.add_to_collection(name, doc_id)
        self._load_collections()
        self.shell.set_status(f"Added to folder '{name}'", 3000)
        self.shell._refresh_drawer()

    def _show_review_queue(self) -> None:
        lib = self.shell.library()
        rows = lib.review_queue(days=30, limit=50)
        if not rows:
            self.shell.set_status("Nothing due for review", 3000)
            return
        menu = _SquircleMenu(self)
        for r in rows:
            label = f"{r['title'] or r['id']}  ({r['last_read'] or 'never read'})"
            menu.addAction(label[:80], lambda i=str(r["id"]): self.open_requested.emit(i))
        menu.exec(self.review_btn.mapToGlobal(self.review_btn.rect().bottomLeft()))

    def _open_item(self, item: QListWidgetItem) -> None:
        doc_id = item.data(Qt.ItemDataRole.UserRole)
        if doc_id:
            self.open_requested.emit(str(doc_id))


class _SourcesPage(QWidget):
    """Installed fetch sources: built-ins plus third-party tfcc.sources plugins."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        hint = QLabel(
            "Sources are tried in order; the first whose matcher accepts the input wins. "
            "Third-party packages register through the 'tfcc.sources' entry-point group.")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        row = QHBoxLayout()
        row.addWidget(QLabel("Plugins loaded:"))
        self.plugins_label = QLabel("")
        row.addWidget(self.plugins_label, 1)
        refresh = QPushButton("Reload")
        refresh.clicked.connect(self.refresh)
        row.addWidget(refresh)
        layout.addLayout(row)

        self.list = _RoundedList()
        layout.addWidget(self.list, 1)

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        # Probe inputs show what each source claims, without fetching anything.
        probes = {
            "youtube": "https://youtu.be/dQw4w9WgXcQ",
            "web": "https://example.com/article",
            "file": __file__,
            "text": "just some pasted words",
        }
        plugins = registry.load_plugins()
        self.plugins_label.setText(", ".join(plugins) if plugins else "(none)")
        self.list.clear()
        for src in registry._SOURCES:
            claims = [name for name, probe in probes.items() if src.matches(probe)]
            item = QListWidgetItem(f"{src.name}  —  claims: {', '.join(claims) or 'nothing'}")
            item.setToolTip(f"matcher: {getattr(src.matches, '__module__', '?')}")
            self.list.addItem(item)


class _ResearchPage(QWidget):
    """Research Desk: a project (collection) analysed by topic coverage."""

    open_requested = Signal(str)

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        row = QHBoxLayout()
        row.addWidget(QLabel("Project:"))
        self.project_combo = _SquircleCombo(self.shell.ui)
        self.project_combo.currentIndexChanged.connect(lambda _=0: self.refresh())
        row.addWidget(self.project_combo, 1)
        new_btn = QPushButton("New project…")
        new_btn.clicked.connect(self._new_project)
        row.addWidget(new_btn)
        export_btn = QPushButton("Export anthology…")
        export_btn.clicked.connect(self._export_anthology)
        row.addWidget(export_btn)
        layout.addLayout(row)

        self.stats_label = QLabel("")
        self.stats_label.setObjectName("fieldHint")
        layout.addWidget(self.stats_label)

        self.matrix = QTableWidget()
        self.matrix.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.matrix.setMaximumHeight(self.shell.ui.s(220))
        layout.addWidget(QLabel("Topic coverage (rows = terms, cols = documents)"))
        layout.addWidget(self.matrix)

        split = QHBoxLayout()
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("Gaps — terms in fewer than 2 documents"))
        self.gaps_list = _RoundedList()
        ll.addWidget(self.gaps_list, 1)
        split.addWidget(left, 1)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(QLabel("Suggested reading order"))
        self.order_list = _RoundedList()
        self.order_list.itemActivated.connect(self._open_order_item)
        self.order_list.itemDoubleClicked.connect(self._open_order_item)
        rl.addWidget(self.order_list, 1)
        split.addWidget(right, 1)
        layout.addLayout(split, 1)

    def on_show(self) -> None:
        self._load_projects()
        self.refresh()

    def _load_projects(self) -> None:
        from tfcc import projects
        lib = self.shell.library()
        current = self.project_combo.currentData()
        self.project_combo.blockSignals(True)
        self.project_combo.clear()
        for name in lib.collections():
            if name.startswith(projects.PROJECT_PREFIX):
                self.project_combo.addItem(projects.project_name(name), name)
        if self.project_combo.count() == 0:
            # Offer any collection as a starting project.
            for name in lib.collections():
                self.project_combo.addItem(name, name)
        idx = self.project_combo.findData(current or "")
        self.project_combo.setCurrentIndex(max(0, idx))
        self.project_combo.blockSignals(False)

    def _new_project(self) -> None:
        name, ok = QInputDialog.getText(self, "New project", "Project name:")
        name = (name or "").strip()
        if not ok or not name:
            return
        from tfcc import projects
        self.shell.library().create_collection(projects.PROJECT_PREFIX + name)
        self._load_projects()
        idx = self.project_combo.findData(projects.PROJECT_PREFIX + name)
        if idx >= 0:
            self.project_combo.setCurrentIndex(idx)

    def refresh(self) -> None:
        collection = self.project_combo.currentData()
        if not collection:
            return
        from tfcc import projects
        lib = self.shell.library()
        docs = projects.project_docs(lib, collection)
        summary = projects.project_summary(lib, collection)
        self.stats_label.setText(
            f"{summary['documents']} documents · {summary['words']:,} words · "
            f"{summary['terms']} tracked terms · {summary['gaps']} gap terms")
        matrix = projects.coverage_matrix(docs)
        titles = {d.id: (d.title or d.id)[:28] for d in docs}
        self.matrix.setRowCount(len(matrix["terms"]))
        self.matrix.setColumnCount(len(docs) + 1)
        self.matrix.setHorizontalHeaderLabels(["term"] + [titles[d.id] for d in docs])
        for i, term in enumerate(matrix["terms"]):
            self.matrix.setItem(i, 0, QTableWidgetItem(term))
            for j, d in enumerate(docs, start=1):
                hit = "●" if d.id in matrix["matrix"].get(term, {}) else ""
                self.matrix.setItem(i, j, QTableWidgetItem(hit))
        self.matrix.resizeColumnsToContents()

        self.gaps_list.clear()
        for g in projects.gaps(docs)[:30]:
            self.gaps_list.addItem(f"{g['term']}  ({len(g['docs'])} doc)")
        self.order_list.clear()
        for d in projects.reading_order(docs)[:50]:
            item = QListWidgetItem(f"{d.word_count:>6,}w  {d.title or d.id}")
            item.setData(Qt.ItemDataRole.UserRole, d.id)
            self.order_list.addItem(item)

    def _open_order_item(self, item: QListWidgetItem) -> None:
        doc_id = item.data(Qt.ItemDataRole.UserRole)
        if doc_id:
            self.open_requested.emit(str(doc_id))

    def _export_anthology(self) -> None:
        collection = self.project_combo.currentData()
        if not collection:
            return
        from tfcc import exporters, projects
        docs = projects.project_docs(self.shell.library(), collection)
        if not docs:
            self.shell.set_status("Project is empty", 3000)
            return
        folder = QFileDialog.getExistingDirectory(self, "Export folder")
        if not folder:
            return
        try:
            exporters.to_epub_anthology(docs, Path(folder) / f"{projects.project_name(collection)}.epub",
                                        title=projects.project_name(collection))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        self.shell.set_status("Anthology exported", 4000)


class _TranscriptPage(QWidget):
    """Transcript Studio: media-first view of one fetched document."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        self._doc: Document | None = None
        self._worker: _FetchWorker | None = None
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        row = QHBoxLayout()
        row.addWidget(QLabel("Video/page URL:"))
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("YouTube or video URL…")
        self.url_edit.returnPressed.connect(self._fetch)
        row.addWidget(self.url_edit, 1)
        self.fetch_btn = QPushButton("Fetch")
        self.fetch_btn.clicked.connect(self._fetch)
        row.addWidget(self.fetch_btn)
        layout.addLayout(row)

        self.meta_label = QLabel("")
        self.meta_label.setObjectName("fieldHint")
        self.meta_label.setWordWrap(True)
        layout.addWidget(self.meta_label)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("Chapters / sections"))
        self.chapters = _RoundedList()
        self.chapters.itemActivated.connect(self._open_chapter)
        self.chapters.itemDoubleClicked.connect(self._open_chapter)
        ll.addWidget(self.chapters, 1)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(QLabel("Speakers"))
        self.speakers = _RoundedList()
        rl.addWidget(self.speakers)
        rl.addWidget(QLabel("Timestamps"))
        self.timestamps = _RoundedList()
        self.timestamps.setMaximumHeight(self.shell.ui.s(140))
        rl.addWidget(self.timestamps, 1)
        acts = QHBoxLayout()
        for text, slot in (("Save to library", self._save), ("Polish…", self._polish),
                           ("Open document", self._open_doc)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            acts.addWidget(b)
        acts.addStretch(1)
        rl.addLayout(acts)
        split.addWidget(right)
        split.setSizes([300, 500])
        layout.addWidget(split, 1)

    def _fetch(self) -> None:
        src = self.url_edit.text().strip()
        if not src or (self._worker and self._worker.isRunning()):
            return
        self._worker = _FetchWorker(src)
        self._worker.done.connect(self._on_doc)
        self._worker.failed.connect(lambda m: self.shell.set_status(f"Fetch failed: {m}", 8000))
        self._worker.finished.connect(lambda: setattr(self, "_worker", None))
        self._worker.start()
        self.shell.set_status(f"Fetching {src}…")

    def _on_doc(self, doc: Document) -> None:
        from tfcc.pipeline import clean_document
        preset = "youtube-auto" if doc.source_type == "youtube" else "default"
        session.clean_in_place(doc, preset=preset)
        self._doc = doc
        self.meta_label.setText(
            f"{doc.title or '(untitled)'} · {doc.source_type} · "
            f"{doc.word_count:,} words · transcript: {doc.transcript_type or 'n/a'}")
        self.chapters.clear()
        for b in doc.blocks:
            if b.kind == "heading":
                self.chapters.addItem(b.text)
        if self.chapters.count() == 0:
            item = QListWidgetItem("(no chapters)")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.chapters.addItem(item)
        # Speaker stats
        from collections import Counter
        counts = Counter(b.speaker for b in doc.blocks if b.speaker)
        self.speakers.clear()
        for name, n in counts.most_common():
            self.speakers.addItem(f"{name}  ({n} blocks)")
        if self.speakers.count() == 0:
            item = QListWidgetItem("(single voice)")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.speakers.addItem(item)
        # Timestamps
        self.timestamps.clear()
        timed = [b for b in doc.blocks if b.start is not None]
        for b in timed[:200]:
            s = int(b.start)
            label = f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}  {b.text[:60]}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, float(b.start))
            self.timestamps.addItem(item)
        self.shell.set_status("Fetched — review, then save or polish", 5000)

    def _open_chapter(self, item: QListWidgetItem) -> None:
        if self._doc is None or not item.text() or item.text() == "(no chapters)":
            return
        url = self._doc.source_url or ""
        if url:
            QDesktopServices.openUrl(QUrl(url))

    def _save(self) -> None:
        if self._doc is None:
            return
        doc_id, is_new, flags = session.store_document(self._doc, self.shell.library())
        self.shell.set_status(f"{'Saved' if is_new else 'Already in library'}: {doc_id}", 5000)
        if flags:
            self.shell.set_status("Quality flags: " + "; ".join(flags[:2]), 8000)
        self.shell._refresh_all_pages()

    def _polish(self) -> None:
        if self._doc is None:
            return
        doc_page = self.shell.findChild(_DocumentPage)
        if doc_page is not None:
            self.shell.library().add(self._doc)
            doc_page.show_document(self._doc.id)
            self.shell.show_page("document")
            doc_page._polish()

    def _open_doc(self) -> None:
        if self._doc is None:
            return
        self.shell.library().add(self._doc)
        self.shell._open_document(self._doc.id)


class _CitationPage(QWidget):
    """Citation Manager: pick documents, export citations in bulk."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        row = QHBoxLayout()
        row.addWidget(QLabel("Format:"))
        self.format_combo = _SquircleCombo(self.shell.ui)
        for fmt in list(citations.EXPORTS) + ["apa", "mla", "chicago"]:
            self.format_combo.addItem(fmt.upper(), fmt)
        row.addWidget(self.format_combo)
        self.select_all_btn = QPushButton("Select all")
        self.select_all_btn.clicked.connect(lambda: self._set_all(True))
        row.addWidget(self.select_all_btn)
        self.none_btn = QPushButton("None")
        self.none_btn.clicked.connect(lambda: self._set_all(False))
        row.addWidget(self.none_btn)
        row.addStretch(1)
        for text, slot in (("Copy", self._copy), ("Export…", self._export)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        layout.addLayout(row)

        self.list = _RoundedList()
        layout.addWidget(QLabel("Documents (check to include)"))
        layout.addWidget(self.list, 1)

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        lib = self.shell.library()
        self.list.clear()
        for r in lib.list():
            item = QListWidgetItem(f"{r['title'] or '(untitled)'}  —  {r['source_type']}")
            item.setData(Qt.ItemDataRole.UserRole, r["id"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.list.addItem(item)

    def _set_all(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def _selected(self) -> list[str]:
        return [str(self.list.item(i).data(Qt.ItemDataRole.UserRole))
                for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.CheckState.Checked]

    def _render(self) -> str:
        fmt = str(self.format_combo.currentData() or "apa")
        lib = self.shell.library()
        parts = []
        missing_total = 0
        for doc_id in self._selected():
            try:
                doc = lib.get(doc_id)
            except KeyError:
                continue
            if fmt in citations.EXPORTS:
                out = citations.export(doc, fmt)
                parts.append(out if isinstance(out, str) else json.dumps(out, ensure_ascii=False))
            else:
                text, missing = citations.format_citation(doc, fmt)
                missing_total += len(missing)
                parts.append(text + (f"  [missing: {', '.join(missing)}]" if missing else ""))
        return ("\n\n".join(parts) + "\n") if parts else ""

    def _copy(self) -> None:
        text = self._render()
        if not text:
            self.shell.set_status("Check at least one document", 3000)
            return
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setText(text)
        self.shell.set_status("Citations copied", 3000)

    def _export(self) -> None:
        text = self._render()
        if not text:
            self.shell.set_status("Check at least one document", 3000)
            return
        fmt = str(self.format_combo.currentData() or "apa")
        path, _ = QFileDialog.getSaveFileName(
            self, "Export citations", f"citations.{fmt}",
            "BibTeX (*.bib);;RIS (*.ris);;CSL-JSON (*.json);;Text (*.txt)")
        if not path:
            return
        Path(path).write_text(text, encoding="utf-8")
        self.shell.set_status(f"Exported {Path(path).name}", 4000)


class _CorpusPage(QWidget):
    """Corpus Lab: statistics, terms, KWIC and duplicates across the library."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        row = QHBoxLayout()
        row.addWidget(QLabel("KWIC term:"))
        self.kwic_edit = QLineEdit()
        self.kwic_edit.setPlaceholderText("keyword…")
        self.kwic_edit.returnPressed.connect(self._kwic)
        row.addWidget(self.kwic_edit, 1)
        for text, slot in (("Refresh", self.refresh), ("KWIC", self._kwic), ("Duplicates…", self._dupes)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        layout.addLayout(row)

        self.stats_label = QLabel("")
        self.stats_label.setObjectName("fieldHint")
        self.stats_label.setWordWrap(True)
        layout.addWidget(self.stats_label)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("Top terms"))
        self.terms_list = _RoundedList()
        ll.addWidget(self.terms_list, 1)
        split.addWidget(left)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(QLabel("KWIC results"))
        self.kwic_list = _RoundedList()
        rl.addWidget(self.kwic_list, 1)
        split.addWidget(right)
        split.setSizes([280, 560])
        layout.addWidget(split, 1)

    def on_show(self) -> None:
        self.refresh()

    def _docs(self):
        from tfcc.corpus_tools import tokens  # noqa: F401
        lib = self.shell.library()
        return [lib.get(r["id"]) for r in lib.list()]

    def refresh(self) -> None:
        from tfcc import corpus_tools
        docs = self._docs()
        stats = corpus_tools.corpus_stats(docs)
        self.stats_label.setText(
            f"{stats['documents']} docs · {stats['words']:,} words · "
            f"median {stats['median_words']} · {stats['unique_words']:,} unique words "
            f"(TTR {stats['type_token_ratio']}) · by type: "
            + ", ".join(f"{k} {v}" for k, v in stats["by_source_type"].items()))
        self.terms_list.clear()
        for term, count in corpus_tools.term_frequencies(docs, top=40):
            self.terms_list.addItem(f"{count:6d}  {term}")

    def _kwic(self) -> None:
        from tfcc import corpus_tools
        term = self.kwic_edit.text().strip()
        if not term:
            return
        rows = corpus_tools.kwic(self._docs(), term, width=50)
        self.kwic_list.clear()
        for r in rows[:100]:
            self.kwic_list.addItem(f"{r['title'][:24]}  …{r['left']} [{r['match']}] {r['right']}…")
        self.shell.set_status(f"{len(rows)} occurrence(s) of '{term}'", 4000)

    def _dupes(self) -> None:
        from tfcc import similarity
        docs = self._docs()
        pairs = similarity.near_duplicates(docs, threshold=0.6)
        dialog = QDialog(self)
        dialog.setWindowTitle("Near-duplicates")
        dialog.resize(640, 480)
        lay = QVBoxLayout(dialog)
        view = QPlainTextEdit(dialog)
        view.setReadOnly(True)
        titles = {d.id: d.title or d.id for d in docs}
        view.setPlainText("\n".join(
            f"{s:.2f}  {titles[a][:40]}  <->  {titles[b][:40]}" for a, b, s in pairs)
            or "No near-duplicates found")
        lay.addWidget(view)
        dialog.exec()


class _AutomationPage(QWidget):
    """Automation Hub: watched folders, batch templates and serve hooks."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        # -- watched folders -----------------------------------------------------
        layout.addWidget(QLabel("Watched folders (scanned on demand or via CLI `tfcc watch`):"))
        self.watches_list = _RoundedList()
        layout.addWidget(self.watches_list, 1)
        wrow = QHBoxLayout()
        add_w = QPushButton("Add folder…")
        add_w.clicked.connect(self._add_watch)
        wrow.addWidget(add_w)
        run_w = QPushButton("Scan now")
        run_w.clicked.connect(self._run_watch)
        wrow.addWidget(run_w)
        del_w = QPushButton("Remove")
        del_w.clicked.connect(self._remove_watch)
        wrow.addWidget(del_w)
        wrow.addStretch(1)
        layout.addLayout(wrow)

        # -- batch templates ------------------------------------------------------
        layout.addWidget(QLabel("Batch templates:"))
        self.templates_list = _RoundedList()
        self.templates_list.setMaximumHeight(self.shell.ui.s(140))
        layout.addWidget(self.templates_list)
        trow = QHBoxLayout()
        save_t = QPushButton("Save current batch settings…")
        save_t.clicked.connect(self._save_template)
        trow.addWidget(save_t)
        load_t = QPushButton("Load into Batch page")
        load_t.clicked.connect(self._load_template)
        trow.addWidget(load_t)
        del_t = QPushButton("Delete")
        del_t.clicked.connect(self._delete_template)
        trow.addWidget(del_t)
        trow.addStretch(1)
        layout.addLayout(trow)

        # -- hooks -----------------------------------------------------------------
        layout.addWidget(QLabel("Serve hooks (~/.tfcc/config.toml):"))
        self.hooks_view = CodeBlock(language="text",
                                    max_height=int(self.shell.ui.s(140)))
        layout.addWidget(self.hooks_view)

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        from tfcc import automation
        lib = self.shell.library()
        self.watches_list.clear()
        for w in automation.list_watches(lib):
            self.watches_list.addItem(
                f"{w['folder']}  —  preset {w.get('preset', 'default')}"
                + (f", tag {w['tag']}" if w.get("tag") else ""))
        if self.watches_list.count() == 0:
            item = QListWidgetItem("(none — add a folder to auto-clean new files)")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.watches_list.addItem(item)
        self.templates_list.clear()
        for t in automation.list_templates(lib):
            self.templates_list.addItem(
                f"{t['name']}  —  {t.get('preset', '?')}, {t.get('workers', '?')} workers")
        hooks = automation.list_hooks()
        self.hooks_view.set_code(
            "\n".join(f"tag={h.get('tag')}  →  {h.get('command')}" for h in hooks)
            or "(none configured)")

    def _selected_watch(self) -> str | None:
        item = self.watches_list.currentItem()
        if item is None:
            return None
        text = item.text()
        return text.split("  —")[0].strip() if "  —" in text else None

    def _add_watch(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Folder to watch")
        if not folder:
            return
        from tfcc import automation
        automation.add_watch(self.shell.library(), folder)
        self.refresh()
        self.shell.set_status(f"Watching {folder}", 4000)

    def _run_watch(self) -> None:
        folder = self._selected_watch()
        if not folder:
            self.shell.set_status("Select a watched folder", 3000)
            return
        from tfcc import automation
        report = automation.run_watch(self.shell.library(), folder)
        self.shell.notifications.send(
            "Watch scan", f"+{report['added']} new, {report['failed']} failed.",
            "error" if report["failed"] else "success")
        self.shell._refresh_all_pages()

    def _remove_watch(self) -> None:
        folder = self._selected_watch()
        if not folder:
            return
        from tfcc import automation
        automation.remove_watch(self.shell.library(), folder)
        self.refresh()

    def _save_template(self) -> None:
        batch = self.shell.findChild(_BatchPage)
        if batch is None:
            return
        name, ok = QInputDialog.getText(self, "Save template", "Template name:")
        name = (name or "").strip()
        if not ok or not name:
            return
        from tfcc import automation
        automation.save_template(self.shell.library(), name, {
            "preset": str(batch.preset_combo.currentData() or "default"),
            "fmt": str(batch.format_combo.currentData() or "md"),
            "style": str(batch.style_combo.currentData() or "apa"),
            "workers": batch.workers_spin.value(),
            "interval": batch.interval_spin.value(),
            "retries": batch.retries_spin.value(),
        })
        self.refresh()

    def _selected_template(self) -> str | None:
        item = self.templates_list.currentItem()
        if item is None:
            return None
        return item.text().split("  —")[0].strip()

    def _load_template(self) -> None:
        name = self._selected_template()
        if not name:
            return
        from tfcc import automation
        params = automation.get_template(self.shell.library(), name)
        batch = self.shell.findChild(_BatchPage)
        if params is None or batch is None:
            return
        idx = batch.preset_combo.findData(params.get("preset", "default"))
        if idx >= 0:
            batch.preset_combo.setCurrentIndex(idx)
        idx = batch.format_combo.findData(params.get("fmt", "md"))
        if idx >= 0:
            batch.format_combo.setCurrentIndex(idx)
        idx = batch.style_combo.findData(params.get("style", "apa"))
        if idx >= 0:
            batch.style_combo.setCurrentIndex(idx)
        batch.workers_spin.setValue(int(params.get("workers", 4)))
        batch.interval_spin.setValue(float(params.get("interval", 1.0)))
        batch.retries_spin.setValue(int(params.get("retries", 3)))
        self.shell.show_page("batch")
        self.shell.set_status(f"Template '{name}' loaded into Batch page", 4000)

    def _delete_template(self) -> None:
        name = self._selected_template()
        if not name:
            return
        from tfcc import automation
        automation.delete_template(self.shell.library(), name)
        self.refresh()


class _DocumentPage(QWidget):
    """One library document: rendered preview, diff, citation, quality, history."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        self._doc: Document | None = None
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        # -- toolbar ------------------------------------------------------------
        row = QHBoxLayout()
        row.setSpacing(shell.ui.s(8))
        self.title_label = QLabel("No document open")
        self.title_label.setStyleSheet("font-weight: 600;")
        row.addWidget(self.title_label, 1)
        self.style_combo = _SquircleCombo(self.shell.ui)
        for style in citations.STYLES:
            self.style_combo.addItem(style.upper(), style)
        self.style_combo.currentIndexChanged.connect(lambda _=0: self._refresh_text_tabs())
        row.addWidget(QLabel("Citation:"))
        row.addWidget(self.style_combo)
        row.addWidget(QLabel("Text:"))
        self.size_combo = _SquircleCombo(self.shell.ui)
        for label, pt in (("S", 10), ("M", 13), ("L", 16), ("XL", 20)):
            self.size_combo.addItem(label, pt)
        self.size_combo.setCurrentIndex(1)
        self.size_combo.currentIndexChanged.connect(lambda _=0: self._apply_reading_style())
        row.addWidget(self.size_combo)
        self.font_combo = _SquircleCombo(self.shell.ui)
        for label, fam in (("Serif", "serif"), ("Sans", "sans-serif"), ("Mono", "monospace")):
            self.font_combo.addItem(label, fam)
        self.font_combo.currentIndexChanged.connect(lambda _=0: self._apply_reading_style())
        row.addWidget(self.font_combo)
        for text, slot in (
            ("Copy Markdown", self._copy_markdown),
            ("Save…", self._save),
            ("Export…", self._export_menu),
            ("Polish…", self._polish),
            ("Tag…", self._tag),
            ("Delete", self._delete),
        ):
            btn = QPushButton(text)
            btn.clicked.connect(slot)
            row.addWidget(btn)
        layout.addLayout(row)

        self.meta_label = QLabel("")
        self.meta_label.setObjectName("fieldHint")
        self.meta_label.setWordWrap(True)
        layout.addWidget(self.meta_label)

        # -- tabs ----------------------------------------------------------------
        self.tabs = QTabWidget()
        self.preview = QTextBrowser()
        _auto_scrollbars(self.preview)
        _install_edge_jump(self.preview)
        self.preview.setOpenExternalLinks(True)
        self.diff = QTextBrowser()
        _auto_scrollbars(self.diff)
        _install_edge_jump(self.diff)
        self.diff.setOpenExternalLinks(False)
        self.citation_view = CodeBlock(language="text")
        self.quality_view = CodeBlock(language="text")
        self.history_view = CodeBlock(language="text")
        self.timestamps = _RoundedList()
        self.timestamps.itemActivated.connect(self._open_timestamp)
        self.timestamps.itemDoubleClicked.connect(self._open_timestamp)
        self._diff_rich = None           # lazy RichPage
        self.tabs.addTab(self.preview, "Preview")
        self.tabs.addTab(self.diff, "Diff")
        self._diff_rich_idx = self.tabs.addTab(
            QWidget(), "Diff Rich")       # placeholder swapped on first use
        self.tabs.addTab(self.timestamps, "Timestamps")
        self.tabs.addTab(self.citation_view, "Citation")
        self.tabs.addTab(self.quality_view, "Quality")
        self.tabs.addTab(self.history_view, "History")
        layout.addWidget(self.tabs, 1)

    # -- loading ---------------------------------------------------------------
    def show_document(self, doc_id: str) -> bool:
        lib = self.shell.library()
        try:
            doc = lib.get(doc_id)
            lib.record_read(doc_id)
        except KeyError:
            self.shell.set_status(f"No document with id {doc_id}", 5000)
            return False
        self._doc = doc
        self.title_label.setText(doc.title or doc.id)
        self.shell.set_page_title(PAGE_DOCUMENT, doc.title or "Document")
        self._refresh_text_tabs()
        return True

    def _style(self) -> str:
        return str(self.style_combo.currentData() or "apa")

    def _apply_reading_style(self) -> None:
        pt = self.size_combo.currentData() or 13
        fam = self.font_combo.currentData() or "sans-serif"
        self.preview.setStyleSheet(
            f"QTextBrowser {{ font-size: {pt}pt; font-family: {fam}; }}")

    def _refresh_text_tabs(self) -> None:
        doc = self._doc
        if doc is None:
            return
        self._apply_reading_style()
        self.preview.setMarkdown(session.render(doc, style=self._style(), markdown=True))
        html = session.diff_html(doc)
        if html:
            self.diff.setHtml(html)
        else:
            self.diff.setPlainText(
                "No raw text was kept for this document, so there is nothing to diff.\n\n"
                "Documents fetched or cleaned in the Studio keep their raw text; "
                "older library entries do not.")
        self._refresh_diff_rich(doc)
        self._refresh_meta(doc)
        self._refresh_timestamps(doc)
        text, missing = session.citation(doc, self._style())
        if missing:
            text += f"\n\n[missing: {', '.join(missing)}]"
        self.citation_view.set_code(text)
        self.quality_view.set_code(session.quality_text(doc))
        self.history_view.set_code(session.history_text(doc))

    def _refresh_diff_rich(self, doc: Document) -> None:
        """Lazy RichPage tab: unified diff rendered as an interactive card."""
        raw = (doc.extra or {}).get("raw_text") or ""
        cleaned = doc.text or ""
        if not raw or raw == cleaned:
            return
        if self._diff_rich is None:
            page = _rich_page()
            if page is None:
                self.tabs.removeTab(self._diff_rich_idx)
                return
            self._diff_rich = page
            self.tabs.removeTab(self._diff_rich_idx)
            self._diff_rich_idx = self.tabs.addTab(page, "Diff Rich")
        import difflib
        diff = "\n".join(difflib.unified_diff(
            raw.splitlines(), cleaned.splitlines(),
            fromfile="raw", tofile="cleaned", lineterm=""))
        md = f"## Cleaning diff\n\n```diff\n{diff[:200000]}\n```\n"
        self._diff_rich.clear()
        self._diff_rich.begin()
        self._diff_rich.stream(md)
        self._diff_rich.end()

    def _refresh_meta(self, doc: Document) -> None:
        """One-line summary under the toolbar: stats, tags, topics, diff counts."""
        parts = [f"{doc.word_count:,} words", f"~{doc.reading_time} min"]
        lib = self.shell.library()
        tags = lib.tags_of(doc.id)
        if tags:
            parts.append("tags: " + ", ".join(tags))
        topics_found = doc.extra.get("topics") or []
        if topics_found:
            parts.append("topics: " + ", ".join(topics_found[:5]))
        raw = doc.extra.get("raw_text")
        if raw:
            from tfcc import diffview
            stats = diffview.summary(raw, doc.text)
            if stats["removed_words"] or stats["added_words"]:
                parts.append(
                    f"diff: -{stats['removed_words']} +{stats['added_words']} words")
        self.meta_label.setText("  ·  ".join(parts))

    @staticmethod
    def _fmt_time(seconds: float) -> str:
        s = int(seconds)
        h, rem = divmod(s, 3600)
        m, s = divmod(rem, 60)
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"

    def _refresh_timestamps(self, doc: Document) -> None:
        self.timestamps.clear()
        timed = [b for b in doc.blocks if b.start is not None]
        if not timed:
            item = QListWidgetItem("No timestamps — this source has no timing info")
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.timestamps.addItem(item)
            return
        for b in timed:
            label = f"{self._fmt_time(b.start)}  {b.text[:90]}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, float(b.start))
            self.timestamps.addItem(item)

    def _open_timestamp(self, item: QListWidgetItem) -> None:
        doc = self._doc
        if doc is None:
            return
        seconds = item.data(Qt.ItemDataRole.UserRole)
        if seconds is None:
            return
        url = doc.source_url or ""
        if not url:
            self.shell.set_status(f"Timestamp {self._fmt_time(seconds)} (no source URL to open)", 4000)
            return
        sep = "&" if "?" in url else "?"
        QDesktopServices.openUrl(QUrl(f"{url}{sep}t={int(seconds)}"))

    # -- actions -----------------------------------------------------------------
    def _copy_markdown(self) -> None:
        if self._doc is None:
            return
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setText(
            session.render(self._doc, style=self._style(), markdown=True))
        self.shell.set_status("Copied Markdown to clipboard", 3000)

    def _save(self) -> None:
        doc = self._doc
        if doc is None:
            return
        fmt = self.shell.prefs.get("tfcc.output_format", "md")
        default = f"{doc.title or doc.id}.{fmt}"
        path, _ = QFileDialog.getSaveFileName(
            self, "Export document", default,
            "Markdown (*.md);;Text (*.txt);;JSONL (*.jsonl);;EPUB (*.epub);;DOCX (*.docx)")
        if not path:
            return
        suffix = Path(path).suffix.lstrip(".").lower()
        fmt = suffix if suffix in ("md", "txt", "jsonl", "epub", "docx") else "md"
        try:
            session.export_document(doc, path, fmt=fmt, style=self._style())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        self.shell.set_status(f"Exported {Path(path).name}", 4000)

    def _export_menu(self) -> None:
        doc = self._doc
        if doc is None:
            return
        menu = _SquircleMenu(self)
        for fmt, label in (("md", "Markdown (.md)"), ("txt", "Text (.txt)"),
                           ("jsonl", "JSONL (.jsonl)"), ("epub", "EPUB (.epub)"),
                           ("docx", "DOCX (.docx)")):
            menu.addAction(label, lambda f=fmt: self._export_as(f))
        menu.addSeparator()
        for fmt in citations.EXPORTS:
            menu.addAction(f"Copy citation — {fmt}", lambda f=fmt: self._copy_citation_export(f))
        menu.exec(self.mapToGlobal(self.rect().center()))

    def _export_as(self, fmt: str) -> None:
        doc = self._doc
        if doc is None:
            return
        default = f"{doc.title or doc.id}.{fmt}"
        filters = {"md": "Markdown (*.md)", "txt": "Text (*.txt)",
                   "jsonl": "JSONL (*.jsonl)", "epub": "EPUB (*.epub)",
                   "docx": "DOCX (*.docx)"}[fmt]
        path, _ = QFileDialog.getSaveFileName(self, f"Export as {fmt}", default, filters)
        if not path:
            return
        try:
            session.export_document(doc, path, fmt=fmt, style=self._style())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        self.shell.set_status(f"Exported {Path(path).name}", 4000)

    def _polish(self) -> None:
        doc = self._doc
        if doc is None:
            return
        if getattr(self, "_polish_worker", None) is not None and self._polish_worker.isRunning():
            self.shell.set_status("Polish already running", 3000)
            return
        cfg = dict(self.shell._cfg)
        cfg.update({k: self.shell.prefs.get(f"tfcc.{k}", cfg.get(k))
                    for k in ("ollama_url", "ollama_model", "allow_remote_models", "polish_threshold")})
        self._polish_worker = _PolishWorker(doc, cfg)
        self._polish_worker.done.connect(self._on_polished)
        self._polish_worker.failed.connect(self._on_polish_failed)
        self._polish_worker.start()
        self.shell.set_status("Polishing with local model…", 5000)

    def _on_polish_failed(self, message: str) -> None:
        self.shell.set_status(f"Polish failed: {message}", 8000)
        self.shell.notifications.send("Polish failed", message, "error")

    def _on_polished(self, doc: Document) -> None:
        self.shell.library().update(doc)
        self._doc = doc
        self._refresh_text_tabs()
        self.shell.set_status("Polished and saved to library", 5000)
        self.shell.notifications.send(
            "Polish complete", f"{doc.title or doc.id} was polished.", "success")

    def _copy_citation_export(self, fmt: str) -> None:
        doc = self._doc
        if doc is None:
            return
        from PySide6.QtGui import QGuiApplication
        QGuiApplication.clipboard().setText(session.citation_export(doc, fmt))
        self.shell.set_status(f"Copied {fmt} citation", 3000)

    def _tag(self) -> None:
        doc = self._doc
        if doc is None:
            return
        lib = self.shell.library()
        current = ", ".join(lib.tags_of(doc.id))
        text, ok = QInputDialog.getText(
            self, "Tags", "Tags (comma separated):", text=current)
        if not ok:
            return
        wanted = {t.strip() for t in text.split(",") if t.strip()}
        for tag in wanted - set(lib.tags_of(doc.id)):
            lib.tag(doc.id, tag)
        for tag in set(lib.tags_of(doc.id)) - wanted:
            lib.untag(doc.id, tag)
        self.shell.set_status(f"Tags: {', '.join(sorted(wanted)) or '(none)'}", 3000)

    def _delete(self) -> None:
        doc = self._doc
        if doc is None:
            return
        answer = QMessageBox.question(
            self, "Delete document",
            f"Delete “{doc.title or doc.id}” from the library? This cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.shell.library().delete(doc.id)
        self._doc = None
        self.title_label.setText("No document open")
        self.shell.set_page_title(PAGE_DOCUMENT, "Document")
        self.shell.show_page(PAGE_LIBRARY)
        lib_page = self.shell.findChild(_LibraryPage)
        if lib_page is not None:
            lib_page.refresh()
        self.shell.set_status("Document deleted", 3000)


class _BatchPage(QWidget):
    """Batch fetch: URL lists, feeds, sitemaps and folders via tfcc.corpus."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        self._worker: _BatchWorker | None = None
        layout = QVBoxLayout(self)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))

        hint = QLabel(
            "A single URL, a .txt list of URLs, an RSS/Atom feed, a sitemap, "
            "or a folder of files. Output goes to the folder below and into the library.")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        row = QHBoxLayout()
        row.setSpacing(shell.ui.s(8))
        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText("URL, feed, sitemap, URL list (.txt), or folder…")
        row.addWidget(self.source_edit, 1)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_source)
        row.addWidget(browse)
        layout.addLayout(row)

        row2 = QHBoxLayout()
        row2.setSpacing(shell.ui.s(8))
        row2.addWidget(QLabel("Output folder:"))
        self.out_edit = QLineEdit()
        self.out_edit.setText(str(Path.home() / "tfcc-corpus"))
        row2.addWidget(self.out_edit, 1)
        out_browse = QPushButton("Browse…")
        out_browse.clicked.connect(self._browse_out)
        row2.addWidget(out_browse)
        layout.addLayout(row2)

        opts = QHBoxLayout()
        opts.setSpacing(shell.ui.s(8))
        opts.addWidget(QLabel("Preset:"))
        self.preset_combo = _SquircleCombo(shell.ui)
        for name in session.preset_names():
            self.preset_combo.addItem(name, name)
        try:
            _saved_p = str(shell.prefs.get("tfcc.channel_preset", "") or "")
            if _saved_p:
                self.preset_combo.setCurrentText(_saved_p)
        except Exception:  # noqa: BLE001
            pass
        opts.addWidget(self.preset_combo)
        opts.addWidget(QLabel("Format:"))
        self.format_combo = _SquircleCombo(shell.ui)
        for fmt in ("md", "txt", "wiki"):
            self.format_combo.addItem(fmt.upper(), fmt)
        opts.addWidget(self.format_combo)
        opts.addWidget(QLabel("Style:"))
        self.style_combo = _SquircleCombo(shell.ui)
        for style in citations.STYLES:
            self.style_combo.addItem(style.upper(), style)
        try:
            _saved_st = str(shell.prefs.get("tfcc.channel_style", "") or "")
            if _saved_st:
                self.style_combo.setCurrentText(_saved_st.upper())
        except Exception:  # noqa: BLE001
            pass
        opts.addWidget(self.style_combo)
        opts.addWidget(QLabel("Workers:"))
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(1, 16)
        self.workers_spin.setValue(int(shell.prefs.get("tfcc.workers", 4)))
        opts.addWidget(self.workers_spin)
        opts.addWidget(QLabel("Interval (s):"))
        self.interval_spin = QDoubleSpinBox()
        self.interval_spin.setRange(0, 60)
        self.interval_spin.setSingleStep(0.5)
        self.interval_spin.setValue(float(shell.prefs.get("tfcc.interval", 1.0)))
        opts.addWidget(self.interval_spin)
        opts.addWidget(QLabel("Retries:"))
        self.retries_spin = QSpinBox()
        self.retries_spin.setRange(0, 10)
        self.retries_spin.setValue(int(shell.prefs.get("tfcc.retries", 3)))
        opts.addWidget(self.retries_spin)
        self.force_cb = QPushButton("Re-run done items")
        self.force_cb.setCheckable(True)
        opts.addWidget(self.force_cb)
        opts.addStretch(1)
        self.run_btn = QPushButton("Run batch")
        self.run_btn.clicked.connect(self._run)
        opts.addWidget(self.run_btn)
        layout.addLayout(opts)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setMaximumHeight(shell.ui.s(8))
        layout.addWidget(self.progress)
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setMaximumHeight(shell.ui.s(20))
        layout.addWidget(self.status_label)

        self.results = CodeBlock(language="log", max_height=0)
        layout.addWidget(self.results, 1)

    def _browse_source(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Input folder")
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Input file", "", "All files (*)")
        if path:
            self.source_edit.setText(path)

    def _browse_out(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Output folder")
        if path:
            self.out_edit.setText(path)

    def _run(self) -> None:
        source = self.source_edit.text().strip()
        out_dir = self.out_edit.text().strip()
        if not source or not out_dir:
            self.shell.set_status("Batch needs an input and an output folder", 4000)
            return
        if self._worker is not None and self._worker.isRunning():
            return
        self.results.set_code("")
        self.progress.setRange(0, 0)
        self.run_btn.setEnabled(False)
        self.status_label.setText("Planning inputs…")
        self._worker = _BatchWorker(
            self.shell, source, out_dir,
            preset=str(self.preset_combo.currentData() or "default"),
            fmt=str(self.format_combo.currentData() or "md"),
            style=str(self.style_combo.currentData() or "apa"),
            workers=self.workers_spin.value(),
            interval=self.interval_spin.value(),
            retries=self.retries_spin.value(),
            force=self.force_cb.isChecked(),
            library_path=self.shell.library_path(),
        )
        self._worker.started.connect(self._on_started)
        self._worker.progressed.connect(self._on_progress)
        self._worker.item_saved.connect(self._on_item_saved)
        self._worker.item_failed.connect(self._on_item_failed)
        self._worker.item_stage.connect(self._on_item_stage)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self.shell._batch_workers.append(self._worker)
        self._worker.start()

    def _on_started(self, total: int) -> None:
        self.progress.setRange(0, total)
        self.status_label.setText(f"{total} item(s)")

    def _on_progress(self, attempted: int, total: int, item: str) -> None:
        self.progress.setValue(min(attempted, total))
        self.status_label.setText(f"{attempted}/{total}: {item}")
        self._item_attempts[item] = self._item_attempts.get(item, 0) + 1
        self._current_item = item

    def _on_item_stage(self, item: str, stage: str) -> None:
        self.results.appendPlainText(f"    · {stage}")

    def _on_item_saved(self, title: str) -> None:
        item = self._current_item
        n = self._item_attempts.get(item, 1)
        retry = f"  (retry {n})" if n > 1 else ""
        self.results.appendPlainText(f"→ {item}  ✓ saved — {title}{retry}")

    def _on_item_failed(self, item: str, reason: str) -> None:
        n = self._item_attempts.get(item, 1)
        retry = f"  (attempt {n})" if n > 1 else ""
        short = reason.splitlines()[0][:160] if reason else "failed"
        self.results.appendPlainText(f"→ {item}  ✗ {short}{retry}")

    def _on_finished(self, report) -> None:
        self._forget_worker()
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        lines = [
            f"Done: {report.done}   Failed: {report.failed}   "
            f"Skipped: {report.skipped}   Already in library: {report.duplicates}",
        ]
        for item, reason in report.failures:
            lines.append(f"FAILED {item}: {reason}")
        self.results.append_code("\n" + "\n".join(lines) + "\n")
        self.results.finish_stream()
        self.status_label.setText(lines[0])
        self.run_btn.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self._worker = None
        lib_page = self.shell.findChild(_LibraryPage)
        if lib_page is not None:
            lib_page.refresh()
        self.shell.notifications.send(
            "Batch finished",
            f"{report.done} done, {report.failed} failed, {report.duplicates} duplicates.",
            "error" if report.failed else "success")

    def _forget_worker(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None and worker in self.shell._batch_workers:
            self.shell._batch_workers.remove(worker)

    def _on_failed(self, message: str) -> None:
        self._forget_worker()
        self.progress.setRange(0, 1)
        self.status_label.setText(message)
        self.results.append_code(f"ERROR: {message}\n")
        self.results.finish_stream()
        self.run_btn.setEnabled(True)


class _FontsPage(QWidget):
    """Font browser workspace: search/preview every OS font and apply it
    app-wide. The chosen family persists via tfcc.font_family."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        from components.shared.font_browser import FontBrowser
        self.browser = FontBrowser()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.browser)

        orig_use = self.browser._use_app_font
        orig_reset = self.browser._reset_app_font

        def _use(fam: str) -> None:
            orig_use(fam)
            try:
                shell.prefs.set("tfcc.font_family", fam)
            except Exception:  # noqa: BLE001
                pass

        def _reset() -> None:
            orig_reset()
            try:
                shell.prefs.set("tfcc.font_family", "")
            except Exception:  # noqa: BLE001
                pass

        self.browser._use_app_font = _use
        self.browser._reset_app_font = _reset

        # apply the persisted family once per launch
        if not getattr(shell, "_app_font_applied", False):
            shell._app_font_applied = True
            fam = str(shell.prefs.get("tfcc.font_family", "") or "")
            if fam:
                from PySide6.QtGui import QFont
                QApplication.setFont(
                    QFont(fam, QApplication.font().pointSize()))


class _ChannelPage(QWidget):
    """Channel workspace: resolve a YouTube channel/playlist (or a pasted
    list of videos), fetch each transcript one by one, clean + cite in
    batch, render files, then save everything to the library at the end."""

    def __init__(self, shell: "StudioWindow"):
        super().__init__()
        self.shell = shell
        self._worker: _ChannelWorker | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }")
        scroll.viewport().setStyleSheet("background: transparent")

        content = QWidget()
        content.setSizePolicy(
            content.sizePolicy().horizontalPolicy(),
            content.sizePolicy().verticalPolicy())
        layout = QVBoxLayout(content)
        m = shell.ui.s(14)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(shell.ui.s(8))
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        row = QHBoxLayout()
        row.setSpacing(shell.ui.s(8))
        self.source_edit = QPlainTextEdit()
        self.source_edit.setPlaceholderText(
            "Channel/playlist URL, video URLs/IDs, URL list, feed, "
            "sitemap or folder…")
        self.source_edit.setMaximumHeight(shell.ui.s(90))
        row.addWidget(self.source_edit, 1)
        layout.addLayout(row)

        overview_label = QLabel("Channel and playlist overview")
        overview_label.setStyleSheet("font-weight: 600")
        layout.addWidget(overview_label)
        self.overview = QTableWidget(0, 5)
        self.overview.setHorizontalHeaderLabels(
            ["Source", "Videos", "Done", "Failed", "Last run"])
        self.overview.setMaximumHeight(shell.ui.s(112))
        self.overview.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.overview.cellDoubleClicked.connect(self._select_subscription)
        layout.addWidget(self.overview)

        source_actions = QHBoxLayout()
        source_actions.addWidget(QLabel("Refresh subscriptions every"))
        self.schedule_hours = QSpinBox()
        self.schedule_hours.setRange(1, 24 * 30)
        self.schedule_hours.setValue(int(shell.prefs.get(
            "tfcc.channel_schedule_hours", 24)))
        self.schedule_hours.valueChanged.connect(self._schedule_hours_changed)
        source_actions.addWidget(self.schedule_hours)
        source_actions.addWidget(QLabel("hours"))
        self.schedule_cb = QCheckBox("Schedule new-video checks")
        self.schedule_cb.setChecked(bool(shell.prefs.get(
            "tfcc.channel_schedule_enabled", False)))
        self.schedule_cb.toggled.connect(self._schedule_toggled)
        self.schedule_cb.setToolTip(
            "Resolve saved subscriptions periodically; the run manifest skips old videos.")
        source_actions.addWidget(self.schedule_cb)
        self.subscribe_btn = QPushButton("Save subscription")
        self.subscribe_btn.clicked.connect(self._save_subscription)
        source_actions.addWidget(self.subscribe_btn)
        self.remove_subscription_btn = QPushButton("Remove selected")
        self.remove_subscription_btn.clicked.connect(self._remove_subscription)
        source_actions.addWidget(self.remove_subscription_btn)
        source_actions.addStretch(1)
        layout.addLayout(source_actions)

        row2 = QHBoxLayout()
        row2.setSpacing(shell.ui.s(8))
        row2.addWidget(QLabel("Output folder:"))
        self.out_edit = QLineEdit()
        try:
            default_out = (str(shell.prefs.get("tfcc.channel_out", "") or "")
                           or str(shell.prefs.get("tfcc.save_folder", "") or ""))
        except Exception:  # noqa: BLE001
            default_out = ""
        self.out_edit.setText(default_out or str(Path.home() / "tfcc-channel"))
        row2.addWidget(self.out_edit, 1)
        out_browse = QPushButton("Browse…")
        out_browse.clicked.connect(self._browse_out)
        row2.addWidget(out_browse)
        layout.addLayout(row2)

        # row 1: cleaning + citation options
        opts = QHBoxLayout()
        opts.setSpacing(shell.ui.s(8))
        opts.addWidget(QLabel("Preset:"))
        self.preset_combo = _SquircleCombo(shell.ui)
        for name in session.preset_names():
            self.preset_combo.addItem(name, name)
        opts.addWidget(self.preset_combo)
        opts.addWidget(QLabel("Style:"))
        self.style_combo = _SquircleCombo(shell.ui)
        for style in citations.STYLES:
            self.style_combo.addItem(style.upper(), style)
        opts.addWidget(self.style_combo)
        opts.addWidget(QLabel("Format:"))
        self.fmt_combo = _SquircleCombo(shell.ui)
        for fmt in ("md", "txt", "wiki"):
            self.fmt_combo.addItem(fmt.upper(), fmt)
        try:
            _saved_f = str(shell.prefs.get("tfcc.channel_fmt", "") or "")
            if _saved_f:
                _idx = self.fmt_combo.findData(_saved_f)
                if _idx >= 0:
                    self.fmt_combo.setCurrentIndex(_idx)
        except Exception:  # noqa: BLE001
            pass
        opts.addWidget(self.fmt_combo)
        opts.addWidget(QLabel("Collection:"))
        self.collection_edit = QLineEdit()
        self.collection_edit.setPlaceholderText("optional")
        self.collection_edit.setMaximumWidth(shell.ui.s(160))
        try:
            self.collection_edit.setText(
                str(shell.prefs.get("tfcc.channel_collection", "") or ""))
        except Exception:  # noqa: BLE001
            pass
        opts.addWidget(self.collection_edit)
        opts.addStretch(1)
        layout.addLayout(opts)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Saved preset:"))
        self.saved_preset_combo = _SquircleCombo(shell.ui)
        self.saved_preset_combo.currentIndexChanged.connect(self._apply_preset)
        preset_row.addWidget(self.saved_preset_combo)
        self.preset_name_edit = QLineEdit()
        self.preset_name_edit.setPlaceholderText("Name this preset")
        self.preset_name_edit.setMaximumWidth(shell.ui.s(190))
        preset_row.addWidget(self.preset_name_edit)
        self.save_preset_btn = QPushButton("Save preset")
        self.save_preset_btn.clicked.connect(self._save_preset)
        preset_row.addWidget(self.save_preset_btn)
        preset_row.addStretch(1)
        layout.addLayout(preset_row)

        # row 2: pacing + actions
        pace = QHBoxLayout()
        pace.setSpacing(shell.ui.s(8))
        pace.addWidget(QLabel("Interval (s):"))
        self.interval_spin = QDoubleSpinBox()
        self.interval_spin.setRange(0, 60)
        self.interval_spin.setSingleStep(0.5)
        self.interval_spin.setValue(float(shell.prefs.get("tfcc.interval", 1.0)))
        pace.addWidget(self.interval_spin)
        pace.addWidget(QLabel("Retries:"))
        self.retries_spin = QSpinBox()
        self.retries_spin.setRange(0, 10)
        self.retries_spin.setValue(int(shell.prefs.get("tfcc.retries", 3)))
        pace.addWidget(self.retries_spin)
        pace.addWidget(QLabel("Workers:"))
        self.workers_spin = QSpinBox()
        self.workers_spin.setRange(1, 8)
        self.workers_spin.setValue(int(shell.prefs.get("tfcc.workers", 1)))
        pace.addWidget(self.workers_spin)
        self.force_cb = QCheckBox("Re-run done")
        self.force_cb.setToolTip("Ignore manifest 'done' entries and redo them")
        pace.addWidget(self.force_cb)
        pace.addStretch(1)
        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.setToolTip("Resolve the channel and count videos")
        self.refresh_btn.clicked.connect(self._refresh_count)
        pace.addWidget(self.refresh_btn)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setToolTip("Stop the running channel fetch")
        self.cancel_btn.clicked.connect(self._cancel_run)
        pace.addWidget(self.cancel_btn)
        self.run_btn = QPushButton("Fetch channel")
        self.run_btn.clicked.connect(self._run)
        pace.addWidget(self.run_btn)
        self.run_loader = _SvgLoader(
            Path(__file__).parent / "assets" / "loading.svg",
            size=shell.ui.s(24))
        pace.addWidget(self.run_loader)
        layout.addLayout(pace)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setMaximumHeight(shell.ui.s(8))
        layout.addWidget(self.progress)
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setMaximumHeight(shell.ui.s(20))
        layout.addWidget(self.status_label)

        self.run_tabs = QTabWidget()
        dashboard_page = QWidget()
        dashboard_layout = QVBoxLayout(dashboard_page)
        dashboard_layout.setContentsMargins(0, 0, 0, 0)
        recover = QHBoxLayout()
        self.retry_selected_btn = QPushButton("Retry selected")
        self.retry_selected_btn.clicked.connect(self._retry_selected)
        recover.addWidget(self.retry_selected_btn)
        self.retry_failed_btn = QPushButton("Retry failed")
        self.retry_failed_btn.clicked.connect(self._retry_failed)
        recover.addWidget(self.retry_failed_btn)
        self.resume_btn = QPushButton("Resume run")
        self.resume_btn.clicked.connect(self._resume_run)
        recover.addWidget(self.resume_btn)
        self.view_error_btn = QPushButton("View error")
        self.view_error_btn.clicked.connect(self._view_error)
        recover.addWidget(self.view_error_btn)
        recover.addStretch(1)
        dashboard_layout.addLayout(recover)
        self.dashboard = QTableWidget(0, 7)
        self.dashboard.setHorizontalHeaderLabels(
            ["Use", "Thumbnail", "Title", "Duration", "Status", "Error", "URL"])
        self.dashboard.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.dashboard.itemChanged.connect(self._queue_item_changed)
        dashboard_layout.addWidget(self.dashboard, 1)
        self.results = QPlainTextEdit()
        self.results.setReadOnly(True)
        self.results.setMinimumHeight(shell.ui.s(120))
        self.results.setPlaceholderText("Run details and export messages…")
        dashboard_layout.addWidget(self.results)
        self.run_tabs.addTab(dashboard_page, "Video queue and run dashboard")

        saved_page = QWidget()
        saved_layout = QVBoxLayout(saved_page)
        saved_layout.setContentsMargins(0, 0, 0, 0)
        filter_row = QHBoxLayout()
        self.filter_source = QLineEdit()
        self.filter_source.setPlaceholderText("Source")
        filter_row.addWidget(self.filter_source)
        self.filter_after = QLineEdit()
        self.filter_after.setPlaceholderText("From date (YYYY-MM-DD)")
        filter_row.addWidget(self.filter_after)
        self.filter_before = QLineEdit()
        self.filter_before.setPlaceholderText("To date (YYYY-MM-DD)")
        filter_row.addWidget(self.filter_before)
        self.filter_status = _SquircleCombo(shell.ui)
        for value in ("", "saved", "failed", "skipped", "fetching", "cleaning"):
            self.filter_status.addItem(value.title() or "Any status", value)
        filter_row.addWidget(self.filter_status)
        self.filter_playlist = QLineEdit()
        self.filter_playlist.setPlaceholderText("Playlist")
        filter_row.addWidget(self.filter_playlist)
        self.filter_collection = QLineEdit()
        self.filter_collection.setPlaceholderText("Collection")
        filter_row.addWidget(self.filter_collection)
        self.filter_keywords = QLineEdit()
        self.filter_keywords.setPlaceholderText("Keywords")
        filter_row.addWidget(self.filter_keywords)
        filter_btn = QPushButton("Filter")
        filter_btn.clicked.connect(self._apply_filters)
        filter_row.addWidget(filter_btn)
        saved_layout.addLayout(filter_row)
        self.saved_documents = QTableWidget(0, 4)
        self.saved_documents.setHorizontalHeaderLabels(
            ["Title", "Source", "Date", "Status"])
        self.saved_documents.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.saved_documents.cellDoubleClicked.connect(self._open_saved_document)
        saved_layout.addWidget(self.saved_documents, 1)
        output_tools = QHBoxLayout()
        self.markdown_preview_btn = QPushButton("Markdown preview")
        self.markdown_preview_btn.clicked.connect(self._preview_saved_markdown)
        output_tools.addWidget(self.markdown_preview_btn)
        self.open_output_btn = QPushButton("Open output folder")
        self.open_output_btn.clicked.connect(self._open_output_folder)
        output_tools.addWidget(self.open_output_btn)
        self.stats_btn = QPushButton("Corpus stats")
        self.stats_btn.clicked.connect(self._show_corpus_stats)
        output_tools.addWidget(self.stats_btn)
        self.manifest_btn = QPushButton("Export manifest…")
        self.manifest_btn.clicked.connect(self._export_manifest)
        output_tools.addWidget(self.manifest_btn)
        self.citations_btn = QPushButton("Export citations…")
        self.citations_btn.clicked.connect(self._export_citations)
        output_tools.addWidget(self.citations_btn)
        output_tools.addStretch(1)
        saved_layout.addLayout(output_tools)
        self.run_tabs.addTab(saved_page, "Filters and output")
        layout.addWidget(self.run_tabs, 1)

        self._item_attempts: dict[str, int] = {}
        self._current_item = ""
        self._queue: list[dict] = []
        self._thumbnail_manager = QNetworkAccessManager(self)
        self.clear_btn = QToolButton(self.results)
        self.clear_btn.setObjectName("edgeJumpFab")
        self.clear_btn.setText("Clear")
        self.clear_btn.setFixedSize(52, 24)
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self.results.clear)

        def _place_clear() -> None:
            self.clear_btn.move(
                self.results.width() - self.clear_btn.width() - 8,
                self.results.height() - self.clear_btn.height() - 8)
            self.clear_btn.raise_()
        self.results.installEventFilter(
            _EdgeJumpFilter(self.results, self.clear_btn, _place_clear))
        _place_clear()
        self._schedule_timer = QTimer(self)
        self._schedule_timer.setInterval(60_000)
        self._schedule_timer.timeout.connect(self._schedule_tick)
        self._schedule_timer.start()
        self._load_presets()
        self._refresh_overview()

    def _queue_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != 0:
            return
        url = str(item.data(Qt.ItemDataRole.UserRole) or "")
        for entry in self._queue:
            if entry["url"] == url:
                entry["selected"] = item.checkState() == Qt.CheckState.Checked
                break

    def _populate_queue(self, entries: list[dict], source: str | None = None) -> None:
        if source is not None:
            self._queue_source = source
        self._queue = [dict(entry, selected=True, status="queued", error="")
                       for entry in entries]
        self.dashboard.blockSignals(True)
        self.dashboard.setRowCount(len(self._queue))
        for row, entry in enumerate(self._queue):
            use = QTableWidgetItem()
            use.setFlags(use.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            use.setCheckState(Qt.CheckState.Checked)
            use.setData(Qt.ItemDataRole.UserRole, entry["url"])
            title = QTableWidgetItem(str(entry.get("title") or entry["url"]))
            duration = entry.get("duration")
            duration_text = (f"{int(duration) // 60}:{int(duration) % 60:02d}"
                             if isinstance(duration, (int, float)) else "")
            duration_item = QTableWidgetItem(duration_text)
            thumbnail_url = str(entry.get("thumbnail") or "")
            thumbnail = QTableWidgetItem("Loading…" if thumbnail_url else "—")
            thumbnail.setToolTip(thumbnail_url)
            status = QTableWidgetItem("queued")
            error = QTableWidgetItem("")
            url = QTableWidgetItem(entry["url"])
            for cell in (title, duration_item, status, error, url):
                if thumbnail_url:
                    cell.setToolTip(f"Thumbnail: {thumbnail_url}")
            self.dashboard.setItem(row, 0, use)
            self.dashboard.setItem(row, 1, thumbnail)
            self.dashboard.setItem(row, 2, title)
            self.dashboard.setItem(row, 3, duration_item)
            self.dashboard.setItem(row, 4, status)
            self.dashboard.setItem(row, 5, error)
            self.dashboard.setItem(row, 6, url)
            self.dashboard.setRowHeight(row, 58)
            if thumbnail_url:
                reply = self._thumbnail_manager.get(
                    QNetworkRequest(QUrl(thumbnail_url)))
                reply.finished.connect(
                    lambda r=reply, row_index=row, url=thumbnail_url:
                    self._set_thumbnail(r, row_index, url))
        self.dashboard.resizeColumnsToContents()
        self.dashboard.blockSignals(False)

    def _set_thumbnail(self, reply, row: int, thumbnail_url: str) -> None:
        try:
            item = (self.dashboard.item(row, 1)
                    if row < self.dashboard.rowCount() else None)
            if item is None or item.toolTip() != thumbnail_url:
                return
            if reply.error() != QNetworkReply.NetworkError.NoError:
                item.setText("Unavailable")
                return
            data = bytes(reply.readAll())
            pixmap = QPixmap()
            if pixmap.loadFromData(data):
                item.setText("")
                item.setIcon(QIcon(pixmap.scaled(
                    96, 54, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation)))
            else:
                item.setText("Unavailable")
        finally:
            reply.deleteLater()

    def _queue_row(self, url: str) -> int:
        for row in range(self.dashboard.rowCount()):
            item = self.dashboard.item(row, 0)
            if item and item.data(Qt.ItemDataRole.UserRole) == url:
                return row
        return -1

    def _set_queue_status(self, url: str, status: str, error: str = "") -> None:
        row = self._queue_row(url)
        if row < 0:
            return
        self.dashboard.item(row, 4).setText(status)
        self.dashboard.item(row, 5).setText(error)
        for entry in self._queue:
            if entry["url"] == url:
                entry["status"] = status
                entry["error"] = error
                break

    def _refresh_overview(self) -> None:
        subscriptions = channels.list_subscriptions(self.shell.library())
        self.overview.setRowCount(len(subscriptions))
        for row, subscription in enumerate(subscriptions):
            stats = channels.manifest_overview(
                subscription.get("manifest") or
                (Path(subscription.get("out_dir") or self.out_edit.text())
                 / "channel-manifest.json"))
            values = (
                subscription.get("name") or subscription["source"],
                str(stats["videos"]), str(stats["done"]), str(stats["failed"]),
                stats["last_run"] or "—",
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setToolTip(subscription["source"])
                self.overview.setItem(row, column, cell)
            self.overview.item(row, 0).setData(
                Qt.ItemDataRole.UserRole, subscription["source"])
        self.overview.resizeColumnsToContents()

    def _select_subscription(self, row: int, _column: int) -> None:
        item = self.overview.item(row, 0)
        if item:
            self.source_edit.setPlainText(
                str(item.data(Qt.ItemDataRole.UserRole) or item.text()))

    def _save_subscription(self) -> None:
        source = self.source_edit.toPlainText().strip()
        out_dir = self.out_edit.text().strip()
        if not source or not out_dir:
            self.shell.set_status("Enter a source and output folder first", 4000)
            return
        manifest_path = str(Path(out_dir) / "channel-manifest.json")
        metadata = self._queue[0] if self._queue and \
            getattr(self, "_queue_source", "") == source else {}
        channels.save_subscription(
            self.shell.library(), source,
            name=(metadata.get("playlist") or metadata.get("channel") or source),
            interval_hours=self.schedule_hours.value(),
            manifest=manifest_path, out_dir=out_dir)
        self.schedule_cb.setChecked(True)
        self._refresh_overview()
        self.shell.set_status("Channel subscription saved", 3000)

    def _remove_subscription(self) -> None:
        row = self.overview.currentRow()
        item = self.overview.item(row, 0) if row >= 0 else None
        source = str(item.data(Qt.ItemDataRole.UserRole) or "") if item else ""
        if not source:
            self.shell.set_status("Select a subscription first", 3000)
            return
        channels.delete_subscription(self.shell.library(), source)
        self._refresh_overview()
        self.shell.set_status("Channel subscription removed", 3000)

    def _schedule_toggled(self, enabled: bool) -> None:
        self.shell.prefs.set("tfcc.channel_schedule_enabled", enabled)
        self.shell.prefs.set(
            "tfcc.channel_schedule_hours", self.schedule_hours.value())

    def _schedule_hours_changed(self, hours: int) -> None:
        self.shell.prefs.set("tfcc.channel_schedule_hours", hours)

    def _load_presets(self) -> None:
        presets = channels.list_presets(self.shell.library())
        self.saved_preset_combo.blockSignals(True)
        self.saved_preset_combo.clear()
        self.saved_preset_combo.addItem("Select saved preset", "")
        for preset in presets:
            self.saved_preset_combo.addItem(preset["name"], preset["name"])
        self.saved_preset_combo.blockSignals(False)

    def _save_preset(self) -> None:
        name = self.preset_name_edit.text().strip()
        params = {
            "preset": str(self.preset_combo.currentData() or "default"),
            "style": str(self.style_combo.currentData() or "apa"),
            "fmt": str(self.fmt_combo.currentData() or "md"),
            "interval": self.interval_spin.value(),
            "retries": self.retries_spin.value(),
            "workers": self.workers_spin.value(),
            "collection": self.collection_edit.text().strip(),
            "out_dir": self.out_edit.text().strip(),
        }
        try:
            channels.save_preset(self.shell.library(), name, params)
        except ValueError as exc:
            self.shell.set_status(str(exc), 4000)
            return
        self._load_presets()
        index = self.saved_preset_combo.findData(name)
        self.saved_preset_combo.setCurrentIndex(index)
        self.shell.set_status(f"Saved preset '{name}'", 3000)

    def _apply_preset(self, _index: int) -> None:
        name = self.saved_preset_combo.currentData()
        if not name:
            return
        params = self.shell.library().kv_get(channels.PRESET_PREFIX + str(name))
        if not params:
            return
        import json
        settings = json.loads(params)
        for combo, key in ((self.preset_combo, "preset"),
                           (self.style_combo, "style"), (self.fmt_combo, "fmt")):
            index = combo.findData(settings[key])
            if index >= 0:
                combo.setCurrentIndex(index)
        self.interval_spin.setValue(float(settings["interval"]))
        self.retries_spin.setValue(int(settings["retries"]))
        self.workers_spin.setValue(int(settings["workers"]))
        self.collection_edit.setText(settings["collection"])
        self.out_edit.setText(settings["out_dir"])

    def _apply_filters(self) -> None:
        manifest_path = Path(self.out_edit.text().strip()) / "channel-manifest.json"
        statuses: dict[str, str] = {}
        manifest = corpus.Manifest(manifest_path)
        for url, entry in manifest.entries.items():
            statuses[url] = {"done": "saved", "failed": "failed"}.get(
                entry.status, entry.status)
        try:
            rows = channels.filter_documents(
                self.shell.library(), source=self.filter_source.text().strip(),
                after=self.filter_after.text().strip(),
                before=self.filter_before.text().strip(),
                status=str(self.filter_status.currentData() or ""),
                playlist=self.filter_playlist.text().strip(),
                collection=self.filter_collection.text().strip(),
                keywords=self.filter_keywords.text().strip(), statuses=statuses)
        except ValueError as exc:
            self.shell.set_status(f"Could not filter documents: {exc}", 5000)
            return
        self.saved_documents.setRowCount(len(rows))
        for row, doc in enumerate(rows):
            values = (doc.get("title") or "(untitled)",
                      doc.get("source_name") or doc.get("source_type") or "",
                      doc.get("published") or doc.get("retrieved") or "",
                      doc.get("status") or "saved")
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if column == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, doc["id"])
                self.saved_documents.setItem(row, column, cell)
        self.saved_documents.resizeColumnsToContents()

    def _selected_saved_id(self) -> str | None:
        row = self.saved_documents.currentRow()
        if row < 0 or self.saved_documents.item(row, 0) is None:
            return None
        doc_id = self.saved_documents.item(row, 0).data(Qt.ItemDataRole.UserRole)
        return str(doc_id) if doc_id else None

    def _open_saved_document(self, row: int, _column: int) -> None:
        doc_id = self.saved_documents.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if doc_id:
            self.shell._load_note(str(doc_id))

    def _preview_saved_markdown(self) -> None:
        doc_id = self._selected_saved_id()
        if not doc_id:
            self.shell.set_status("Select a saved document first", 3000)
            return
        doc = self.shell.library().get(doc_id)
        preview = QTextBrowser()
        preview.setMarkdown(session.render(doc, style=self.style_combo.currentData()))
        dialog = QDialog(self)
        dialog.setWindowTitle("Generated Markdown preview")
        dialog.resize(self.shell.ui.s(820), self.shell.ui.s(620))
        dialog_layout = QVBoxLayout(dialog)
        dialog_layout.addWidget(preview)
        dialog.exec()

    def _open_output_folder(self) -> None:
        path = Path(self.out_edit.text().strip()).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _show_corpus_stats(self) -> None:
        stats = channels.manifest_overview(
            Path(self.out_edit.text().strip()) / "channel-manifest.json")
        count = len(self.shell.library().list())
        QMessageBox.information(
            self, "Corpus statistics",
            f"Library documents: {count}\nVideos in manifest: {stats['videos']}\n"
            f"Completed: {stats['done']}\nFailed: {stats['failed']}\n"
            f"Completion: {stats['completion']:.0%}\n"
            f"Last run: {stats['last_run'] or '—'}")

    def _open_manifest(self) -> None:
        path = Path(self.out_edit.text().strip()) / "channel-manifest.json"
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            self.shell.set_status("No manifest exists for this output folder", 3000)

    def _open_citations(self) -> None:
        path = Path(self.out_edit.text().strip()) / (
            f"citations-{self.style_combo.currentData() or 'apa'}.txt")
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            self.shell.set_status("No citations export exists for this output folder", 3000)

    def _export_file(self, source: Path, title: str) -> None:
        if not source.exists():
            self.shell.set_status(f"No {title.lower()} exists for this output folder", 3000)
            return
        destination, _ = QFileDialog.getSaveFileName(
            self, f"Export {title}", str(source), "All files (*)")
        if destination:
            Path(destination).write_bytes(source.read_bytes())

    def _export_manifest(self) -> None:
        self._export_file(Path(self.out_edit.text().strip()) /
                          "channel-manifest.json", "Manifest")

    def _export_citations(self) -> None:
        self._export_file(
            Path(self.out_edit.text().strip()) /
            f"citations-{self.style_combo.currentData() or 'apa'}.txt",
            "Citations")

    def _selected_queue_urls(self, status: str | None = None) -> list[str]:
        return [entry["url"] for entry in self._queue
                if entry.get("selected") and
                (status is None or entry.get("status") == status)]

    def _retry_selected(self) -> None:
        urls = self._selected_queue_urls()
        if urls:
            self._run(source_override=urls)
        else:
            self.shell.set_status("Select one or more videos first", 3000)

    def _retry_failed(self) -> None:
        failed = [entry["url"] for entry in self._queue
                  if entry.get("status") == "failed"]
        if failed:
            self._run(source_override=failed)
        else:
            self.shell.set_status("There are no failed videos to retry", 3000)

    def _resume_run(self) -> None:
        self._run(selected_only=False)

    def _view_error(self) -> None:
        row = self.dashboard.currentRow()
        error = self.dashboard.item(row, 5).text() if row >= 0 and self.dashboard.item(row, 5) else ""
        if error:
            QMessageBox.information(self, "Video error", error)
        else:
            self.shell.set_status("Select a failed video to view its error", 3000)

    def _schedule_tick(self) -> None:
        if not self.schedule_cb.isChecked() or (self._worker and self._worker.isRunning()):
            return
        now = datetime.now()
        for subscription in channels.list_subscriptions(self.shell.library()):
            source = subscription["source"]
            last = self.shell.library().kv_get("channel-last-run:" + source, "")
            try:
                last_time = datetime.fromisoformat(last) if last else None
            except ValueError:
                last_time = None
            due = (last_time is None or
                   now - last_time >= timedelta(hours=int(subscription["interval_hours"])))
            if not due:
                continue
            self._scheduled_source = source
            self._run(source_text=source,
                      out_dir=subscription.get("out_dir") or self.out_edit.text().strip(),
                      selected_only=False)
            break

    def _browse_out(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Output folder")
        if path:
            self.out_edit.setText(path)

    def _refresh_count(self) -> None:
        source = self.source_edit.toPlainText().strip()
        if not source:
            self.shell.set_status("Paste a channel or video list first", 4000)
            return
        self.status_label.setText("Resolving…")
        QApplication.processEvents()
        try:
            items, method = channels.resolve_source_details(source)
        except Exception as exc:  # noqa: BLE001
            self.status_label.setText(f"Resolve failed: {exc}")
            return
        self._populate_queue(items, source)
        self.status_label.setText(
            f"{len(items)} video(s) found via {method}" if items else "No videos found")
        self.progress.setRange(0, max(len(items), 1))
        self.progress.setValue(0)

    def _on_resolved(self, entries: list[dict]) -> None:
        urls = [entry["url"] for entry in entries]
        current = [entry["url"] for entry in self._queue]
        if not urls or all(url in current for url in urls):
            return
        self._populate_queue(entries, getattr(self, "_active_source", ""))

    def _run(self, source_override: list[str] | None = None, *,
             source_text: str | None = None, out_dir: str | None = None,
             selected_only: bool = True) -> None:
        source = (source_text if source_text is not None
                  else self.source_edit.toPlainText().strip())
        out_dir = out_dir if out_dir is not None else self.out_edit.text().strip()
        if not source or not out_dir:
            self.shell.set_status("Channel needs a source and an output folder", 4000)
            return
        if self._worker is not None and self._worker.isRunning():
            return
        if (source_override is None and selected_only and self._queue and
                source == getattr(self, "_queue_source", "")):
            source_override = self._selected_queue_urls()
            if not source_override:
                self.shell.set_status("Select one or more videos first", 3000)
                return
        if source_override is not None:
            for url in source_override:
                self._set_queue_status(url, "queued")
        self._active_manifest_path = Path(out_dir) / "channel-manifest.json"
        self._active_source = source
        self._active_out_dir = out_dir
        self._active_collection = self.collection_edit.text().strip()
        self._active_style = str(self.style_combo.currentData() or "apa")
        self._active_format = str(self.fmt_combo.currentData() or "md")
        # persist every setting so the next run/instance restores them
        for _k, _v in (
            ("tfcc.channel_out", self.out_edit.text().strip()),
            ("tfcc.channel_preset", str(self.preset_combo.currentData() or "")),
            ("tfcc.channel_style", str(self.style_combo.currentData() or "")),
            ("tfcc.channel_collection", self.collection_edit.text().strip()),
            ("tfcc.channel_fmt", str(self.fmt_combo.currentData() or "md")),
            ("tfcc.interval", self.interval_spin.value()),
            ("tfcc.retries", self.retries_spin.value()),
            ("tfcc.channel_schedule_enabled", self.schedule_cb.isChecked()),
            ("tfcc.channel_schedule_hours", self.schedule_hours.value()),
        ):
            try:
                self.shell.prefs.set(_k, _v)
            except Exception:  # noqa: BLE001
                pass
        self.results.clear()
        self._item_attempts.clear()
        self._current_item = ""
        self._run_t0 = time.monotonic()
        self.progress.setRange(0, 0)
        self.run_btn.setEnabled(False)
        self.cancel_btn.setVisible(True)
        self.status_label.setText("Resolving channel…")
        self._worker = _ChannelWorker(
            self.shell, source, out_dir,
            preset=str(self.preset_combo.currentData() or "default"),
            style=str(self.style_combo.currentData() or "apa"),
            fmt=str(self.fmt_combo.currentData() or "md"),
            interval=self.interval_spin.value(),
            retries=self.retries_spin.value(),
            collection=self.collection_edit.text().strip(),
            library_path=self.shell.library_path(),
            workers=self.workers_spin.value(),
            force=self.force_cb.isChecked(),
            source_override=source_override,
        )
        self._worker.started.connect(self._on_started)
        self._worker.resolved.connect(self._on_resolved)
        self._worker.progressed.connect(self._on_progress)
        self._worker.item_stage.connect(self._on_item_stage)
        self._worker.item_saved.connect(self._on_item_saved)
        self._worker.item_failed.connect(self._on_item_failed)
        self._worker.logline.connect(self._on_logline)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self.shell._batch_workers.append(self._worker)
        self._worker.start()

    def _on_started(self, total: int) -> None:
        self.progress.setRange(0, total)
        self.status_label.setText(f"{total} video(s)")
        self.run_loader.start()
        self.results.appendPlainText(
            f"── channel run ──\n"
            f"source: {getattr(self, '_active_source', self.source_edit.toPlainText().strip())}\n"
            f"preset: {self.preset_combo.currentData()}   "
            f"style: {getattr(self, '_active_style', self.style_combo.currentData())}   "
            f"format: {getattr(self, '_active_format', self.fmt_combo.currentData())}   "
            f"collection: {getattr(self, '_active_collection', self.collection_edit.text().strip()) or '-'}\n"
            f"interval: {self.interval_spin.value()}s   "
            f"retries: {self.retries_spin.value()}   "
            f"workers: {self.workers_spin.value()}   "
            f"re-run done: {'yes' if self.force_cb.isChecked() else 'no'}\n"
            f"output: {getattr(self, '_active_out_dir', self.out_edit.text().strip())}\n"
            f"videos: {total}\n")

    def _on_logline(self, text: str) -> None:
        self.results.appendPlainText(f"» {text}")

    def _on_progress(self, attempted: int, total: int, item: str) -> None:
        self.progress.setValue(min(attempted, total))
        self.status_label.setText(f"{attempted}/{total}: {item}")
        self._current_item = item
        self._set_queue_status(item, "fetching")
        self.results.appendPlainText(f"→ [{attempted}/{total}] {item}")

    def _on_item_stage(self, item: str, stage: str) -> None:
        self.status_label.setText(stage)
        if stage.startswith("retry"):
            status = "fetching"
        elif stage.startswith("fetched") or stage.startswith("fetching"):
            status = "fetching"
        elif stage.startswith("clean"):
            status = "cleaning"
        else:
            status = stage
        self._set_queue_status(item, status)
        self.results.appendPlainText(f"     {stage}")

    def _on_item_saved(self, item: str, detail: str) -> None:
        self._set_queue_status(item, "saved")
        self.results.appendPlainText(f"     ✓ {detail}")

    def _on_item_failed(self, item: str, reason: str) -> None:
        self._set_queue_status(item, "failed", reason)
        self.results.appendPlainText(f"     ✗ {item}\n       {reason}")

    def _on_finished(self, report, docs) -> None:
        self._forget_worker()
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        n = len(docs or [])
        self.run_loader.stop()
        elapsed = time.monotonic() - getattr(self, "_run_t0", time.monotonic())
        lines = [
            f"Done: {report.done}   Failed: {report.failed}   "
            f"Skipped: {report.skipped}   Duplicates: {report.duplicates}   "
            f"({elapsed / 60:.1f} min)",
            f"Saved {n} document(s) to the library"
            + (f" (collection: {self._active_collection})"
               if getattr(self, "_active_collection", "") else ""),
            f"Files + citations-{getattr(self, '_active_style', 'apa')}.txt "
            f"→ {getattr(self, '_active_out_dir', self.out_edit.text().strip())}",
        ]
        for item, reason in report.failures:
            self._set_queue_status(item, "failed", reason)
            lines.append(f"FAILED {item}: {reason}")
        manifest = corpus.Manifest(
            getattr(self, "_active_manifest_path",
                    Path(self.out_edit.text().strip()) / "channel-manifest.json"))
        for entry in self._queue:
            if (entry["status"] == "queued" and
                    manifest.entries.get(entry["url"]) and
                    manifest.entries[entry["url"]].status == "done"):
                self._set_queue_status(entry["url"], "skipped")
        self.results.appendPlainText("\n" + "\n".join(lines))
        self.status_label.setText(lines[0])
        self.run_btn.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self._worker = None
        self._finish_scheduled_run()
        self._refresh_overview()
        lib_page = self.shell.findChild(_LibraryPage)
        if lib_page is not None:
            lib_page.refresh()
        self.shell._refresh_drawer()
        self.shell.notifications.send(
            "Channel fetch finished",
            f"{report.done} done, {report.failed} failed — {n} saved.",
            "error" if report.failed else "success")

    def _cancel_run(self) -> None:
        # cooperative: the batch checks this flag between items — terminating
        # a Python QThread mid-request segfaults (see crash report)
        if self._worker is not None:
            self._worker._cancelled = True
            self.status_label.setText("Cancelling after current item…")
            self.results.appendPlainText("── cancel requested ──")

    def _forget_worker(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None and worker in self.shell._batch_workers:
            self.shell._batch_workers.remove(worker)

    def _on_failed(self, message: str) -> None:
        self._forget_worker()
        self.run_loader.stop()
        self.progress.setRange(0, 1)
        self.status_label.setText(message)
        self.results.appendPlainText(f"ERROR: {message}")
        self.run_btn.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self._finish_scheduled_run()
        self._refresh_overview()

    def _finish_scheduled_run(self) -> None:
        source = getattr(self, "_scheduled_source", None)
        if source:
            self.shell.library().kv_set(
                "channel-last-run:" + source,
                datetime.now().isoformat(timespec="seconds"))
            self._scheduled_source = None


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class StudioWindow(_Shell):
    """TFCC Studio on the rama_shell_v5 original frame: top railing tabs,
    retractable left drawer (folders/recents), centre page stack, right panel."""

    TABS = ["Home", "Library", "Document", "Batch", "Viewer", "Editor", "AI", "AI Settings", "All Channels", "Sources",
            "Research Desk", "Transcript Studio", "Citation Manager", "Corpus Lab",
            "Automation", "Fonts", "Settings"]
    _TAB_KEYS = {
        "Home": "editor", "Library": "library", "Document": "document", "Batch": "batch",
        "Viewer": "viewer", "Editor": "notes", "AI": "ai", "AI Settings": "ai_settings",
        "All Channels": "channel", "Sources": "sources",
        "Research Desk": "research",
        "Transcript Studio": "transcript", "Citation Manager": "citations",
        "Corpus Lab": "corpus", "Automation": "automation", "Fonts": "fonts",
        "Assistant": "assistant",
        "Settings": "settings",
    }
    _KEY_TABS = {v: k for k, v in _TAB_KEYS.items()}

    def __init__(self, memory: bool = False):
        self._memory = memory
        self._page_widgets: dict[str, QWidget] = {}
        self._pages: dict[str, tuple[QWidget, str]] = {}
        self.current_page = "main"
        super().__init__()
        # The frame Shell has no on_ready hook (that was AppShell); run ours now.
        self.on_ready()
        install_translucent_scrollbars_in_tree(self)
        enable_translucent_scrollbars(QApplication.instance())

    # -- frame hooks ---------------------------------------------------------
    def _setup_v4(self) -> None:
        """Frame hook: prefs/UI, TFCC services, drawer nav, page stack, settings."""
        try:
            self.v4_prefs = _FramePrefs("TFCC", "TFCC Studio", memory=self._memory)
        except TypeError:
            self.v4_prefs = _FramePrefs("TFCC", "TFCC Studio")
        self.v4_ui = _FrameUIStyle(self.v4_prefs)
        _frame_runtime.set_current(prefs=self.v4_prefs, ui=self.v4_ui)
        self.v4_ui.set_scope(None)
        self.v4_ui.apply()
        try:
            _frame_runtime.bind_window(self, prefs=self.v4_prefs, ui=self.v4_ui, primary=True)
        except Exception:  # noqa: BLE001
            pass
        self.prefs, self.ui = self.v4_prefs, self.v4_ui
        self.setup()

        # Settings page registers every tfcc.* pref (with bounds) up front,
        # so library_path() etc. resolve correctly during drawer build.
        try:
            self.settings_page = _FrameSettingsPage(self.v4_prefs, self.v4_ui)
            self.build_settings_sections(self.settings_page)
        except Exception:  # noqa: BLE001
            self.settings_page = None
        self._settings_win = None

        # left drawer: single tree monolist + status line
        body = self.build_drawer_body()
        self._status_label = QLabel("")
        self._status_label.setObjectName("fieldHint")
        self._status_label.setWordWrap(True)
        lay = QVBoxLayout(self.drawer.pane)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)
        lay.addWidget(body, 1)
        lay.addWidget(self._status_label)

        # centre stack: one TFCC page per railing tab
        self.v4_stack = QStackedWidget()
        self.v4_stack.setStyleSheet("background: transparent;")
        for tab in self.TABS:
            page = self._v4_page(tab)
            page.setStyleSheet("background: transparent;")
            self.v4_stack.addWidget(page)
        lay = QVBoxLayout(self.main)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.addWidget(self.v4_stack)
        self.main.setLayout(lay)

        # -- macOS-style shortcuts: StandardKey maps to Cmd on macOS,
        #    Ctrl elsewhere; text-edit keys (undo/cut/paste/select-all)
        #    are already native to QPlainTextEdit -------------------------
        std_shortcuts = (
            (QKeySequence.StandardKey.New, self._new_document),
            (QKeySequence.StandardKey.Open, self._on_open_file),
            (QKeySequence.StandardKey.Save, self._on_save),
            (QKeySequence.StandardKey.SaveAs, self._on_save),
            (QKeySequence.StandardKey.Print, self._on_print),
            (QKeySequence.StandardKey.Close, self.close),
            (QKeySequence.StandardKey.Quit, QApplication.instance().quit),
            (QKeySequence.StandardKey.Preferences, self._open_settings),
            (QKeySequence.StandardKey.FullScreen, self._toggle_fullscreen),
            (QKeySequence.StandardKey.FindNext, lambda: self._find_step(1)),
            (QKeySequence.StandardKey.FindPrevious, lambda: self._find_step(-1)),
        )
        for sk, fn in std_shortcuts:
            try:
                sc = QShortcut(QKeySequence(sk), self)
                sc.setContext(Qt.ShortcutContext.WindowShortcut)
                sc.activated.connect(fn)
            except Exception:  # noqa: BLE001
                pass
        # non-standard keys need explicit sequences (Ctrl + Meta=Cmd on mac)
        for key, fn in (
            ("Ctrl+F", self._find_prompt), ("Meta+F", self._find_prompt),
            ("Ctrl+G", lambda: self._find_step(1)),
            ("Meta+G", lambda: self._find_step(1)),
            ("Ctrl+Shift+G", lambda: self._find_step(-1)),
            ("Meta+Shift+G", lambda: self._find_step(-1)),
            ("Ctrl+M", self.showMinimized), ("Meta+M", self.showMinimized),
            ("Ctrl+H", self.hide), ("Meta+H", self.hide),
            ("Ctrl+W", self.close), ("Meta+W", self.close),
            ("Ctrl+Q", QApplication.instance().quit),
            ("Meta+Q", QApplication.instance().quit),
            ("Ctrl+,", self._open_settings), ("Meta+,", self._open_settings),
            ("Alt+Shift+Meta+V", self._paste_match_style),
        ):
            try:
                sc = QShortcut(QKeySequence(key), self)
                sc.setContext(Qt.ShortcutContext.WindowShortcut)
                sc.activated.connect(fn)
            except Exception:  # noqa: BLE001
                pass

    _TIP_DESC = {
        QPushButton: "Click to run this action.",
        QToolButton: "Click to run this action.",
        QCheckBox: "Toggle this option.",
        QComboBox: "Choose an option from the list.",
        QLineEdit: "Type or paste text here.",
        QPlainTextEdit: "Edit the text here.",
        QTextEdit: "Edit the text here.",
    }

    def _install_text_menus(self, root: QWidget) -> None:
        """Universal widget pass: context_panel menus on text edits and a
        structured hover tip (title + description + shortcut) on every
        interactive component that lacks one."""
        try:
            from components.shared.context_panel import install_text_context
        except Exception:  # noqa: BLE001
            install_text_context = None
        try:
            from components.shared.hover_tips import tip as _tip
        except Exception:  # noqa: BLE001
            _tip = None
        for cls in (QPlainTextEdit, QLineEdit, QTextEdit):
            for w in root.findChildren(cls):
                # Viewers (QTextBrowser is a QTextEdit subclass) keep the
                # native OS context menu — Copy/Select All/etc.
                if isinstance(w, QTextBrowser):
                    continue
                if install_text_context is not None:
                    try:
                        install_text_context(w)
                    except Exception:  # noqa: BLE001
                        pass
                if _tip is not None and not w.toolTip():
                    ph = w.placeholderText() if hasattr(w, "placeholderText") else ""
                    label = ph or w.objectName() or cls.__name__
                    try:
                        _tip(w, label, "Edit text here.")
                    except Exception:  # noqa: BLE001
                        pass
        if _tip is not None:
            for w in root.findChildren(QWidget):
                if w.toolTip():
                    continue
                for cls, desc in self._TIP_DESC.items():
                    if isinstance(w, cls):
                        label = (w.text() if hasattr(w, "text") else "")                             or w.objectName() or cls.__name__
                        try:
                            _tip(w, label.strip() or cls.__name__, desc)
                        except Exception:  # noqa: BLE001
                            pass
                        break

    def _v4_page(self, tab: str) -> QWidget:
        key = self._TAB_KEYS.get(tab, tab.lower())
        if key in self._page_widgets:
            return self._page_widgets[key]
        widget = self._make_page(key)
        self._install_text_menus(widget)
        self._page_widgets[key] = widget
        self._pages[key] = (widget, tab)
        if key == "editor":
            self._pages["main"] = (widget, "Home")
        return widget

    def _make_page(self, key: str) -> QWidget:
        if key == "editor":
            return self.build_main_page()
        if key == "library":
            return _LibraryPage(self)
        if key == "document":
            return _DocumentPage(self)
        if key == "notes":
            wrap = QWidget()
            lay = QVBoxLayout(wrap)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(0)
            try:
                from manas_notes import ManasEditor, Note
                self._ensure_manas_store()
                self.manas_editor = ManasEditor(store=self._manas_store,
                                                parent=wrap)
                self.manas_editor.status.connect(
                    lambda m: self.set_status(str(m), 3000))
                notes = self._manas_store.load_notes()
                if not notes:
                    from manas_notes.core import _WELCOME
                    notes = [Note(id="welcome", title="Welcome",
                                  content_html=_WELCOME)]
                    self._manas_store.save_note(notes[0])
                self._manas_notes = notes
                self.manas_editor.set_all_notes(notes)
                first = next((n for n in notes if not n.trashed), None)
                if first is not None:
                    self.manas_editor.set_note(first)
                self._build_notes_panel()
                self._populate_notes_panel()
                # keep every notes surface in sync with the shared store
                self.manas_editor.contentChanged.connect(self._on_manas_changed)
                self.manas_editor.titleChanged.connect(self._on_manas_changed)
                self.manas_editor.noteSelected.connect(self._on_manas_note_selected)
                lay.addWidget(self.manas_editor, 1)
                # edge-to-edge fade on the note list and the editor viewport
                try:
                    self.notes_list.viewport().setGraphicsEffect(
                        EdgeFadeEffect(fade=28, parent=self.notes_list))
                    self.manas_editor.editor.viewport().setGraphicsEffect(
                        EdgeFadeEffect(fade=28,
                                       parent=self.manas_editor.editor))
                except Exception:  # noqa: BLE001
                    pass
                # AI composer — same engine as the AI workspace; floats over
                # the editor as a translucent overlay (prompts + replies are
                # injected into the active note).
                try:
                    self._notes_ai_panel = self._aikit().editor_panel(
                        self.manas_editor.editor,
                        title_getter=lambda: self.manas_editor.current_title(),
                        document_id_getter=lambda: getattr(
                            getattr(self.manas_editor, "note", None), "id", "") or "",
                        parent=wrap)
                    self._float_notes_panel(wrap, self._notes_ai_panel)
                except Exception:  # noqa: BLE001
                    self._notes_ai_panel = None
            except Exception as exc:  # noqa: BLE001
                lay.addWidget(QLabel(f"Notes editor unavailable: {exc}"))
            return wrap
        if key == "ai":
            wrap = QWidget()
            lay = QVBoxLayout(wrap)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(0)
            try:
                chat = self._aikit().chat_page(wrap)
                self._ai_chat_page = chat
                lay.addWidget(chat, 1)
                # full VRIE engine as the chat canvas
                canvas = RamaVRIECanvas(wrap)
                old = getattr(chat, "transcript", None)
                if old is not None:
                    host = old.parentWidget()
                    host_lay = host.layout() if host is not None else None
                    idx = host_lay.indexOf(old) if host_lay is not None else -1
                    if idx >= 0:
                        host_lay.takeAt(idx)
                        old.setParent(None)
                        old.deleteLater()
                        host_lay.insertWidget(idx, canvas)
                    else:
                        chat.layout().addWidget(canvas, 1)
                    chat.transcript = canvas
                    chat._load_conversation(chat._conversation_id)
            except Exception as exc:  # noqa: BLE001
                lay.addWidget(QLabel(f"Assistant unavailable: {exc}"))
            return wrap
        if key == "ai_settings":
            from PySide6.QtWidgets import QScrollArea
            wrap = QWidget()
            lay = QVBoxLayout(wrap)
            lay.setContentsMargins(0, 0, 0, 0)
            try:
                inner = self._aikit().settings_widget(wrap)
                scroll = QScrollArea()
                scroll.setWidgetResizable(True)
                scroll.setWidget(inner)
                scroll.setFrameShape(QFrame.Shape.NoFrame)
                lay.addWidget(scroll, 1)
            except Exception as exc:  # noqa: BLE001
                lay.addWidget(QLabel(f"Assistant settings unavailable: {exc}"))
            return wrap
        if key == "viewer":
            wrap = QWidget()
            vlay = QVBoxLayout(wrap)
            vlay.setContentsMargins(0, 0, 0, 0)
            vlay.setSpacing(0)
            # recents bar: jump between recently opened notes/transcripts
            bar = QWidget()
            bl = QHBoxLayout(bar)
            bl.setContentsMargins(10, 6, 10, 6)
            bl.setSpacing(8)
            bl.addWidget(QLabel("Recent:"))
            self.viewer_doc_combo = QComboBox()
            self.viewer_doc_combo.setMinimumWidth(self.ui.s(280))
            self.viewer_doc_combo.activated.connect(self._viewer_pick_doc)
            bl.addWidget(self.viewer_doc_combo, 1)
            vlay.addWidget(bar)
            editor_page = self._page_widgets.get("editor")
            self.output_viewer = _OutputViewer(editor_page, windowed=False)
            vlay.addWidget(self.output_viewer, 1)
            self._build_vrie_recents_panel()
            self._refresh_viewer_recents()
            return wrap
        if key == "batch":
            return _BatchPage(self)
        if key == "channel":
            return _ChannelPage(self)
        if key == "sources":
            return _SourcesPage(self)
        if key == "research":
            self.research_page = _ResearchPage(self)
            self.research_page.open_requested.connect(self._open_document)
            return self.research_page
        if key == "transcript":
            return _TranscriptPage(self)
        if key == "citations":
            return _CitationPage(self)
        if key == "corpus":
            return _CorpusPage(self)
        if key == "fonts":
            return _FontsPage(self)
        if key == "assistant":
            return _AssistantPage(self)
        if key == "automation":
            return _AutomationPage(self)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel(f"{key} — settings open in their own window (Settings tab)."))
        lay.addStretch(1)
        return w

    def _aikit(self):
        """Lazy AIKit instance — shared engine for chat, editor, settings."""
        kit = getattr(self, "_ai_kit", None)
        if kit is None:
            from aikit import AIKit
            kit = AIKit(app_name="TFCC", portable=True)
            self._ai_kit = kit
        return kit

    def _build_notes_panel(self) -> None:
        """Right side-panel body for Editor: 'Notes' label + search + cards."""
        panel = QWidget()
        panel.setStyleSheet("background: transparent;")
        panel.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)
        title = QLabel("Notes")
        title.setObjectName("fieldHint")
        lay.addWidget(title)
        self.notes_search = QLineEdit()
        self.notes_search.setPlaceholderText("Search notes…")
        self.notes_search.textChanged.connect(self._populate_notes_panel)
        lay.addWidget(self.notes_search)
        self.notes_list = _RoundedList()
        self.notes_list.setStyleSheet(
            "QListWidget { background: transparent; outline: 0; }")
        self.notes_list.setSpacing(self.ui.s(6))
        if RoundedItemDelegate is not None:
            self.notes_list.setItemDelegate(
                _VrieCardDelegate(self.notes_list))
        self._bind_list_font(self.notes_list)
        self.notes_list.itemClicked.connect(self._on_notes_pick)
        self.notes_list.itemActivated.connect(self._on_notes_pick)
        self.notes_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.notes_list.customContextMenuRequested.connect(self._notes_panel_menu)
        lay.addWidget(self.notes_list, 1)
        self.notes_panel = panel

    def _populate_notes_panel(self, *_args) -> None:
        """Fill the notes panel from the Manas store (search-filtered)."""
        lst = getattr(self, "notes_list", None)
        if lst is None:
            return
        lst.clear()
        first = QListWidgetItem("＋  Create a new note")
        first.setData(Qt.ItemDataRole.UserRole, "newnote")
        first.setData(Qt.ItemDataRole.FontRole, QFont(lst.font()).bold())
        lst.addItem(first)
        q = (self.notes_search.text() if hasattr(self, "notes_search")
             else "").strip().lower()
        notes = [n for n in getattr(self, "_manas_notes", [])
                 if not getattr(n, "trashed", False)]
        notes.sort(key=lambda n: (not getattr(n, "pinned", False),
                                  -getattr(n, "updated_at", 0)))
        shown = 0
        for n in notes:
            text = f"{n.title}\n{getattr(n, 'updated_at', '')}"
            if q and q not in n.title.lower() and q not in text.lower():
                continue
            it = QListWidgetItem(n.title)
            it.setData(Qt.ItemDataRole.UserRole, n.id)
            try:
                from rama_shell_v5.rounded_list import SUBTITLE_ROLE
                it.setData(SUBTITLE_ROLE, "Note")
            except Exception:  # noqa: BLE001
                pass
            lst.addItem(it)
            shown += 1
        if shown == 0:
            empty = QListWidgetItem("No matches" if q else "No notes yet")
            empty.setFlags(empty.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            lst.addItem(empty)

    def _on_notes_pick(self, item: QListWidgetItem) -> None:
        nid = item.data(Qt.ItemDataRole.UserRole)
        if nid == "newnote":
            self._new_manas_note()
            return
        if nid:
            self._open_manas_note(str(nid))

    # -- shared Manas notes store --------------------------------------------
    def _ensure_manas_store(self):
        """The one notes store every surface reads/writes."""
        store = getattr(self, "_manas_store", None)
        if store is None:
            from manas_notes import LocalStore
            store = LocalStore()
            self._manas_store = store
        return store

    def _manas_notes_all(self) -> list:
        store = getattr(self, "_manas_store", None)
        if store is None:
            return []
        try:
            return store.load_notes()
        except Exception:  # noqa: BLE001
            return []

    def _on_manas_changed(self, *_args) -> None:
        """Editor content/title changed — debounce a full notes resync."""
        timer = getattr(self, "_manas_sync_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(400)
            timer.timeout.connect(self._sync_manas_views)
            self._manas_sync_timer = timer
        timer.start()

    def _sync_manas_views(self) -> None:
        """Reload notes from the store and refresh every surface that lists them."""
        store = getattr(self, "_manas_store", None)
        if store is None:
            return
        try:
            self._manas_notes = store.load_notes()
        except Exception:  # noqa: BLE001
            return
        ed = getattr(self, "manas_editor", None)
        if ed is not None:
            try:
                ed.set_all_notes(self._manas_notes)
            except Exception:  # noqa: BLE001
                pass
        self._populate_notes_panel()
        home = self._page_widgets.get("editor")
        refresh = getattr(home, "refresh_notes", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:  # noqa: BLE001
                pass

    def _float_notes_panel(self, host: QWidget, panel: QWidget) -> None:
        """Float the AI composer over the bottom of the editor as a
        translucent overlay — it takes no layout space and the note stays
        visible behind it."""
        from PySide6.QtCore import QEvent, QObject
        from PySide6.QtGui import QPalette
        from PySide6.QtWidgets import QApplication as _QApp

        win = _QApp.palette().color(QPalette.ColorRole.Window)
        r, g, b = win.red(), win.green(), win.blue()
        panel.setStyleSheet(
            "QWidget#AIKitEditorPanel{background:transparent;border:none;}"
            "QLabel#AIKitStatus{color:palette(mid);}"
            f"QFrame#ComposerShell{{background:rgba({r},{g},{b},180);}}"
            f"QFrame#ComposerCard{{background:rgba({r},{g},{b},180);}}")

        def place() -> None:
            mh = max(140, min(240, panel.sizeHint().height()))
            w = max(320, host.width() - 48)
            panel.setGeometry(host.width() - w - 24,
                              host.height() - mh - 14, w, mh)
            panel.raise_()

        place()
        host.installEventFilter(self._panel_resize_filter(panel, place))

    def _panel_resize_filter(self, panel, place):
        from PySide6.QtCore import QEvent, QObject

        class _F(QObject):
            def __init__(self, host):
                super().__init__(host)
                self._host = host

            def eventFilter(self, obj, ev):  # noqa: N802
                if obj is self._host and ev.type() == QEvent.Type.Resize:
                    place()
                return False
        return _F(panel.parentWidget())

    def _notes_panel_menu(self, pos) -> None:
        """Right-click menu for notes in the Editor workspace side panel."""
        item = self.notes_list.itemAt(pos)
        if item is None:
            return
        nid = item.data(Qt.ItemDataRole.UserRole)
        if not nid or nid == ("newnote",):
            return
        note = self._manas_note(nid)
        title = (note.title if note else "") or "Untitled"
        pinned = getattr(note, "pinned", False)
        _popup_note_menu([
            ("h", title),
            ("Open", lambda: self._on_notes_pick(item)),
            ("s",),
            ("Rename…", lambda: self._rename_manas_note(nid)),
            ("Unpin" if pinned else "Pin", lambda: self._pin_manas_note(nid)),
            ("Duplicate", lambda: self._duplicate_manas_note(nid)),
            ("s",),
            ("Move to trash", lambda: self._trash_manas_note(nid), True),
        ], self.notes_list.viewport().mapToGlobal(pos), self)

    def _manas_note(self, nid: str):
        return next((n for n in getattr(self, "_manas_notes", [])
                     if n.id == nid), None)

    def _reload_manas_notes(self) -> None:
        store = getattr(self, "_manas_store", None)
        ed = getattr(self, "manas_editor", None)
        if store is not None:
            self._manas_notes = store.load_notes()
        if ed is not None:
            ed.set_all_notes(getattr(self, "_manas_notes", []))
        self._populate_notes_panel()

    def _rename_manas_note(self, nid: str) -> None:
        store = getattr(self, "_manas_store", None)
        note = self._manas_note(nid)
        if store is None or note is None:
            return
        title, ok = QInputDialog.getText(
            self, "Rename note", "Title:", text=note.title)
        if not (ok and title.strip()):
            return
        note.title = title.strip()
        store.save_note(note)
        store.flush()
        ed = getattr(self, "manas_editor", None)
        if ed is not None and getattr(ed, "note", None) is not None \
                and ed.note.id == nid:
            ed.title_edit.setText(note.title)
        self._reload_manas_notes()

    def _pin_manas_note(self, nid: str) -> None:
        store = getattr(self, "_manas_store", None)
        note = self._manas_note(nid)
        if store is None or note is None:
            return
        note.pinned = not getattr(note, "pinned", False)
        store.save_note(note)
        store.flush()
        self._reload_manas_notes()

    def _duplicate_manas_note(self, nid: str) -> None:
        store = getattr(self, "_manas_store", None)
        note = self._manas_note(nid)
        if store is None or note is None:
            return
        try:
            d = note.to_dict()
            d.pop("id", None)
            d["title"] = (note.title or "Untitled") + " copy"
            d["pinned"] = False
            d["trashed"] = False
            d["trashed_at"] = 0.0
            d["updated_at"] = time.time()
            n2 = type(note).from_dict(d)
        except Exception:  # noqa: BLE001
            return
        store.save_note(n2)
        store.flush()
        self._manas_notes = store.load_notes()
        ed = getattr(self, "manas_editor", None)
        if ed is not None:
            ed.set_all_notes(self._manas_notes)
            ed.set_note(n2)
        self._populate_notes_panel()
        self._sync_manas_views()

    def _trash_manas_note(self, nid: str) -> None:
        import time as _time
        store = getattr(self, "_manas_store", None)
        note = self._manas_note(nid)
        if store is None or note is None:
            return
        note.trashed = True
        note.trashed_at = _time.time()
        store.save_note(note)
        store.flush()
        ed = getattr(self, "manas_editor", None)
        if ed is not None and getattr(ed, "note", None) is not None \
                and ed.note.id == nid:
            nxt = next((n for n in store.load_notes() if not n.trashed), None)
            ed.set_note(nxt)
        self._reload_manas_notes()

    def _manas_persist_notes(self) -> None:
        """Flush the editor's current note to the store, then resync all notes UIs."""
        ed = getattr(self, "manas_editor", None)
        store = getattr(self, "_manas_store", None)
        if ed is None or store is None:
            return
        try:
            note = getattr(ed, "note", None)
            if note is not None:
                note.title = ed.current_title()
                note.content_html = ed.current_html()
                note.updated_at = time.time()
                store.save_note(note)
                store.flush()
            self._sync_manas_views()
        except Exception:  # noqa: BLE001
            pass

    def _open_manas_note(self, note_id: str) -> None:
        """Persist the current note, then open note_id in the Editor tab."""
        ed = getattr(self, "manas_editor", None)
        if ed is None:
            return
        self._manas_persist_notes()
        try:
            note = self._ensure_manas_store().get_note(str(note_id))
        except Exception:  # noqa: BLE001
            note = None
        if note is None:
            return
        ed.set_all_notes(self._manas_notes_all())
        ed.set_note(note)
        self.show_page("notes")

    def _on_manas_note_selected(self, note_id) -> None:
        """[[wiki]] link navigation inside the editor."""
        if note_id:
            self._open_manas_note(str(note_id))

    def _new_manas_note(self) -> None:
        """Create a note in the shared store and open it in the Editor tab."""
        ed = getattr(self, "manas_editor", None)
        if ed is None:
            return
        self._manas_persist_notes()
        if hasattr(ed, "_new_note"):
            ed._new_note()
        self._sync_manas_views()
        self.show_page("notes")

    def _build_vrie_recents_panel(self) -> None:
        """Right side-panel body for VRIE: 'Recents' label + note cards."""
        panel = QWidget()
        panel.setStyleSheet("background: transparent;")
        panel.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)
        title = QLabel("Recents")
        title.setObjectName("fieldHint")
        lay.addWidget(title)
        self.vrie_search = QLineEdit()
        self.vrie_search.setPlaceholderText("Search recents…")
        self.vrie_search.textChanged.connect(self._populate_vrie_cards)
        lay.addWidget(self.vrie_search)
        # same rounded select/hover rows as the left drawer
        self.vrie_recents_list = _RoundedList()
        self.vrie_recents_list.setStyleSheet(
            "QListWidget { background: transparent; outline: 0; }")
        self.vrie_recents_list.setSpacing(self.ui.s(6))
        if RoundedItemDelegate is not None:
            self.vrie_recents_list.setItemDelegate(
                _VrieCardDelegate(self.vrie_recents_list))
        self._bind_list_font(self.vrie_recents_list)
        self.vrie_recents_list.itemClicked.connect(self._on_vrie_recent)
        self.vrie_recents_list.itemActivated.connect(self._on_vrie_recent)
        lay.addWidget(self.vrie_recents_list, 1)
        self.vrie_recents_panel = panel

    def _on_vrie_recent(self, item: QListWidgetItem) -> None:
        doc_id = item.data(Qt.ItemDataRole.UserRole)
        if doc_id:
            self._open_doc_in_viewer(str(doc_id))

    def _refresh_viewer_recents(self) -> None:
        """Populate the VRIE 'Recent' picker and side-panel cards (14 days)."""
        combo = getattr(self, "viewer_doc_combo", None)
        viewer = getattr(self, "output_viewer", None)
        if combo is None or viewer is None:
            return
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("Current cleaned output", None)
        try:
            docs = self.library().recently_read(200)
        except Exception:  # noqa: BLE001
            docs = []
        for d in docs:
            combo.addItem(
                f"{d.get('title') or '(untitled)'}  ·  {(d.get('last_read') or '')[:10]}",
                d["id"])
        self._vrie_docs = docs
        self._populate_vrie_cards(self.vrie_search.text())
        combo.blockSignals(False)

    def _populate_vrie_cards(self, query: str = "") -> None:
        """Rebuild the Recents side-panel rows (14-day window, searchable)."""
        lst = getattr(self, "vrie_recents_list", None)
        if lst is None:
            return
        lst.clear()
        q = (query or "").strip().lower()
        cutoff = datetime.now().astimezone() - timedelta(days=14)
        shown = 0
        for d in getattr(self, "_vrie_docs", []):
            when = (d.get("last_read") or "")[:10]
            title = d.get("title") or "(untitled)"
            if q and q not in title.lower():
                continue
            try:
                ts = datetime.fromisoformat(d.get("last_read") or "")
                if ts < cutoff:
                    continue
            except Exception:  # noqa: BLE001
                pass
            if shown >= 30:
                break
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, str(d["id"]))
            if SUBTITLE_ROLE is not None:
                item.setData(SUBTITLE_ROLE, f"Opened {when}")
            else:
                item.setToolTip(f"Opened {when}")
            lst.addItem(item)
            shown += 1
        if shown == 0:
            empty = QListWidgetItem(
                "No matches" if q else "Nothing opened in the last 14 days")
            empty.setFlags(empty.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            lst.addItem(empty)

    def _swap_vrie_panel(self, show: bool) -> None:
        """Put the Recents panel into the shell's right pane (or restore it)."""
        self._swap_side_panel(
            getattr(self, "vrie_recents_panel", None) if show else None)

    def _swap_side_panel(self, want) -> None:
        """Swap the right pane content: VRIE Recents, Editor Notes, or restore."""
        pane = getattr(self, "panel", None)
        pane = getattr(pane, "pane", pane)
        if pane is None:
            return
        lay = pane.layout()
        if lay is None:
            lay = QVBoxLayout(pane)
            lay.setContentsMargins(8, 8, 8, 8)
            lay.setSpacing(0)
        current = lay.itemAt(0).widget() if lay.count() else None
        if want is None and getattr(self, "_vrie_side_active", False):
            want = getattr(self, "_panel_stash", None)
        if getattr(self, "_vrie_side_active", False) and current is want:
            return
        if want is not None and current is not None and current is not want:
            self._panel_stash = current
        while lay.count():
            it = lay.takeAt(0)
            if it.widget() is not None:
                it.widget().setParent(None)
        if want is not None:
            lay.addWidget(want)
        self._vrie_side_active = want is not None
        try:
            if want is not None and hasattr(self, "_toggle_panel"):
                self._toggle_panel(True)
        except Exception:  # noqa: BLE001
            pass

    def _open_doc_in_viewer(self, doc_id: str) -> None:
        """Render a library document into the VRIE Viewer workspace."""
        try:
            doc = self.library().get(str(doc_id))
            self.library().record_read(str(doc_id))
        except Exception:  # noqa: BLE001
            return
        editor = self._page_widgets.get("editor")
        style = editor.style() if editor is not None and hasattr(editor, "style") else "default"
        markdown = bool(getattr(editor, "markdown", lambda: True)())
        try:
            md = session.render(doc, style=style, markdown=markdown)
        except Exception:  # noqa: BLE001
            md = getattr(doc, "text", "") or ""
        viewer = getattr(self, "output_viewer", None)
        if viewer is None:
            self._v4_page("viewer")
            viewer = getattr(self, "output_viewer", None)
        if viewer is not None:
            viewer.set_markdown(md)
        self._refresh_viewer_recents()
        self.show_page("viewer")

    def _viewer_pick_doc(self, index: int) -> None:
        """Load a recently viewed document's cleaned text into VRIE."""
        combo = self.viewer_doc_combo
        doc_id = combo.itemData(index)
        if not doc_id:
            viewer = getattr(self, "output_viewer", None)
            editor = self._page_widgets.get("editor")
            if viewer is not None:
                viewer.set_markdown(getattr(editor, "out_raw", "") or "")
            return
        self._open_doc_in_viewer(str(doc_id))

    def _doc_eye_widget(self, doc_id: str, row_text: str = "") -> QWidget:
        """Row overlay: title label (click-through) + trailing eye button."""
        box = QWidget()
        box.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        box.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(box)
        lay.setContentsMargins(10, 0, 4, 0)
        lay.setSpacing(6)
        if row_text:
            lbl = QLabel(row_text)
            lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            lbl.setStyleSheet("background: transparent;")
            lay.addWidget(lbl, 1)
        else:
            lay.addStretch(1)
        eye = _FrameIconButton("eye", self.ui, "Open in Viewer")
        eye.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        eye.scale = 0.55
        eye.rescale()
        eye.clicked.connect(lambda *_: self._open_doc_in_viewer(str(doc_id)))
        lay.addWidget(eye)
        return box

    def _v4_nav(self, key: str) -> None:
        if key == "settings":
            self._open_settings()
            return
        label = key if key in self.TABS else self._KEY_TABS.get(key, key)
        try:
            self.top.rail.setCurrent(self.TABS.index(label))
        except ValueError:
            pass

    def _open_settings(self) -> None:
        if getattr(self, "settings_page", None) is None:
            return
        if self._settings_win is None:
            self._settings_win = _FrameSettingsWin(self, self.settings_page)
            try:
                _frame_runtime.bind_window(
                    self._settings_win, prefs=self.v4_prefs, ui=self.v4_ui)
            except Exception:  # noqa: BLE001
                pass
        self._settings_win.show()
        self._settings_win.raise_()
        self._settings_win.activateWindow()

    def _tab_changed(self, i: int) -> None:
        super()._tab_changed(i)
        if 0 <= i < len(self.TABS):
            key = self._TAB_KEYS[self.TABS[i]]
            self._current_tab_key = key
            self.current_page = "main" if key == "editor" else key
            self._refresh_drawer()
            # VRIE owns the right side panel while it's the active workspace
            if key == "viewer":
                self._swap_vrie_panel(True)
            elif key == "notes":
                self._swap_side_panel(getattr(self, "notes_panel", None))
            else:
                self._swap_vrie_panel(False)

    def show_page(self, key: str, *, _record: bool = True) -> None:
        label = self._KEY_TABS.get(key, key)
        try:
            self.top.rail.setCurrent(self.TABS.index(label))
        except ValueError:
            pass
        key = self._TAB_KEYS.get(label, label)
        self.current_page = "main" if key == "editor" else key

    app_name = "TFCC Studio"
    org = "TFCC"

    def setup(self) -> None:
        self._cfg = session.settings()
        self.prefs.register("tfcc.onboarded", False)
        for _k, _d in (
            ("tfcc.save_folder", ""), ("tfcc.library_path", self._cfg["library_path"]),
            ("tfcc.default_preset", self._cfg["default_preset"]),
            ("tfcc.citation_style", self._cfg["citation_style"]),
            ("tfcc.output_format", "md"), ("tfcc.workers", 4),
            ("tfcc.interval", 1.0), ("tfcc.retries", 3),
            ("tfcc.ollama_url", ""), ("tfcc.ollama_model", ""),
            ("tfcc.allow_remote_models", False), ("tfcc.polish_threshold", 0.0),
            ("tfcc.channel_out", ""), ("tfcc.channel_preset", ""),
            ("tfcc.channel_style", ""), ("tfcc.channel_collection", ""),
            ("tfcc.channel_fmt", "md"), ("tfcc.channel_schedule_enabled", False),
            ("tfcc.channel_schedule_hours", 24), ("tfcc.font_family", ""),
        ):
            try:
                self.prefs.register(_k, _d)
            except Exception:  # noqa: BLE001
                pass
        # Services the v4 shell created for us; v5 leaves wiring to the app.
        self.actions = ActionRegistry(self)
        self.notifications = NotificationCenter(self)
        try:
            self.notifications.enabled = bool(self.prefs["toasts_enabled"])
        except Exception:  # noqa: BLE001
            pass
        self._library: object | None = None
        self._current_doc: Document | None = None
        self._workers: list[QThread] = []
        self._fetch_orphans: list[QThread] = []
        self._batch_workers: list[_BatchWorker] = []
        self._fetch_pending: list[str] = []
        # Squircle dropdowns use squircle_select's Theme — bridge it to UIStyle
        def _sq_theme():
            c = self.ui.colors
            def col(key, fallback):
                v = c.get(key, fallback) if hasattr(c, "get") else c[key]
                return QColor(v) if isinstance(v, str) else v
            return squircle_select.Theme(
                "app",
                window=col("window", "#1e1e22"),
                surface=col("card", "#26262c"),
                field=col("input", col("card", "#26262c")),
                border=col("border", "#3a3a44"),
                text=col("text", "#ececf2"),
                muted=col("muted", "#9a9aa7"),
                accent=col("accent", "#8097ff"),
                hover=col("hover", "#33333d"),
                shadow=30,
            )
        squircle_select.theme = _sq_theme
        try:
            self.ui.changed.connect(
                lambda *_a: squircle_select.ThemeManager.instance().changed.emit())
        except Exception:  # noqa: BLE001
            pass

        # Squircle dropdowns + menus (shared by every _SquircleCombo/_SquircleMenu)
        self.ui.add_qss("""
            QComboBox#squircleCombo QAbstractItemView {
                background: $card; color: $text;
                border: 2px solid $input; border-radius: 18px;
                padding: 8px; outline: none;
                selection-background-color: $accent; selection-color: $accent_text;
            }
            QComboBox#squircleCombo QAbstractItemView::item {
                padding: 7px 14px; border-radius: $radius;
            }
            QMenu#squircleMenu {
                background: $card; color: $text;
                border: 2px solid $border; border-radius: $radius_l;
                padding: 6px;
            }
            QMenu#squircleMenu::item {
                padding: 7px 24px 7px 14px; border-radius: $radius;
            }
            QMenu#squircleMenu::item:selected {
                background: $accent; color: $accent_text;
            }
            QMenu#squircleMenu::separator {
                height: 1px; background: $border; margin: 4px 10px;
            }
            QPushButton#mdToggle:checked {
                background: $accent; color: $accent_text;
                border-color: $accent;
            }
            QToolButton#edgeJumpFab {
                border-radius: 13px; background: $card; color: $muted;
                border: 1px solid $border; font-size: 13px;
            }
            QToolButton#edgeJumpFab:hover {
                background: $hover; color: $text;
            }
            QPushButton#mdToggle:checked:hover {
                background: $accent; color: $accent_text;
            }
        """)

        # Always-visible pill scrollbars, themed to the active palette
        _c = self.ui.colors
        def _hex(key, fallback):
            v = _c.get(key, fallback) if hasattr(_c, "get") else _c[key]
            return v.name() if hasattr(v, "name") else str(v)
        self.ui.add_qss(pill_scrollbar_qss(
            handle=_hex("muted", "#8a8a96"),
            hover=_hex("text", "#a9a9b6"),
            pressed=_hex("accent", "#c4c4d0"),
        ))

    # -- library ---------------------------------------------------------------
    def library_path(self) -> str:
        return str(self.prefs.get("tfcc.library_path", self._cfg["library_path"]))

    def library(self):
        path = self.library_path()
        if self._library is None or getattr(self._library, "path", None) != Path(path):
            if self._library is not None:
                try:
                    self._library.close()
                except Exception:  # noqa: BLE001
                    pass
            self._library = session.open_library(path)
        return self._library

    def _preset(self, doc: Document | None = None) -> str:
        choice = self.editor.preset() if hasattr(self, "editor") else "auto"
        if choice != "auto":
            return choice
        default = str(self.prefs.get("tfcc.default_preset", self._cfg["default_preset"]))
        if doc is not None and doc.source_type == "youtube":
            return "youtube-auto"
        return default

    def _style(self) -> str:
        if hasattr(self, "editor"):
            return self.editor.style()
        return str(self.prefs.get("tfcc.citation_style", self._cfg["citation_style"]))

    # -- shell pages -------------------------------------------------------------
    def build_main_page(self) -> QWidget:
        self.editor = _EditorPage(self)
        self.editor.fetch_requested.connect(self._on_fetch)
        self.editor.stop_fetch_requested.connect(self._on_stop_fetch)
        self.editor.open_file_requested.connect(self._on_open_file)
        self.editor.clean_requested.connect(self._on_clean_editor)
        self.editor.copy_requested.connect(self._on_copy)
        self.editor.save_requested.connect(self._on_save)
        self.editor.add_to_library_requested.connect(self._on_add_to_library)
        self.editor.diff_requested.connect(self._on_diff)
        self.editor.quality_requested.connect(self._on_quality)
        return self.editor

    def build_drawer_body(self) -> QWidget:
        body = QWidget()
        layout = QVBoxLayout(body)
        m = self.ui.s(10)
        layout.setContentsMargins(m, m, m, m)
        layout.setSpacing(self.ui.s(4))

        self.ui.add_qss("""
            QListWidget#drawerList { background: transparent; border: none;
                outline: none; }
            QListWidget#drawerList::item { padding: 5px 10px; }
            QListWidget#drawerList::item:selected {
                background: $hover; color: $text;
            }
            QListWidget#drawerList::item:disabled {
                color: $muted; font-weight: 600;
                background: transparent;
            }
        """)

        self.drawer_list = _RoundedList()
        self.drawer_list.setObjectName("drawerList")
        self.drawer_list.setSpacing(self.ui.s(4))
        if RoundedItemDelegate is not None:
            self.drawer_list.setItemDelegate(
                _VrieCardDelegate(self.drawer_list))
        self._bind_list_font(self.drawer_list)
        self.drawer_list.currentItemChanged.connect(self._on_drawer_row)
        layout.addWidget(self.drawer_list, 1)

        self._active_collection = ""
        self._refresh_drawer()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        scroll.setWidget(body)
        return scroll

    def _bind_list_font(self, lst: QWidget) -> None:
        """Make a list follow the shell UI font (Settings → interface font)."""
        try:
            from rama_shell_v5.core.fonts import make_font
            from rama_shell_v5.core.constants import BASE_POINT_SIZE
            def _apply(*_a):
                lst.setFont(make_font(self.ui.font_choice,
                                      BASE_POINT_SIZE * self.ui.zoom))
            _apply()
            self.ui.changed.connect(_apply)
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _drawer_row(text: str, role, tip: str = "",
                   subtitle: str = "") -> QListWidgetItem:
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, role)
        if subtitle:
            item.setData(SUBTITLE_ROLE, subtitle)
        if tip:
            item.setToolTip(tip)
        return item

    @staticmethod
    def _drawer_header(text: str) -> QListWidgetItem:
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, ("h",))
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled
                      & ~Qt.ItemFlag.ItemIsSelectable)
        return item

    _WORKSPACE_SUBTITLES = {
        "editor": "Fetch, clean & cite",
        "library": "Search & browse",
        "document": "Preview, diff & export",
        "viewer": "Rich reading & editing",
        "notes": "Notes editor",
        "ai": "AI conversations",
        "ai_settings": "AI providers & models",
        "batch": "Bulk fetch & clean",
        "channel": "Channel transcripts",
        "sources": "Manage sources",
        "research": "Notes & synthesis",
        "transcript": "Speakers & chapters",
        "citations": "Bibliography & styles",
        "corpus": "Themes & gaps",
        "automation": "Watchers & hooks",
        "settings": "Preferences",
    }

    def _refresh_drawer(self) -> None:
        if not hasattr(self, "drawer_list"):
            return
        lib = self.library()
        self.drawer_list.blockSignals(True)
        self.drawer_list.clear()

        self.drawer_list.addItem(self._drawer_header("Workspaces"))
        for tab in self.TABS:
            key = self._TAB_KEYS[tab]
            self.drawer_list.addItem(self._drawer_row(
                tab, ("ws", key),
                subtitle=self._WORKSPACE_SUBTITLES.get(key, "")))

        self.drawer_list.addItem(self._drawer_header("Folders"))
        docs = lib.list()
        self.drawer_list.addItem(self._drawer_row(
            "All documents", ("c", ""),
            subtitle=f"{len(docs)} document{'s' if len(docs) != 1 else ''}"))
        for name in lib.collections():
            self.drawer_list.addItem(
                self._drawer_row(f"\u25c8 {name}", ("c", name),
                                 subtitle="collection"))
        self.drawer_list.addItem(
            self._drawer_row("+ New folder", ("new",),
                             subtitle="create a folder"))

        self.drawer_list.addItem(self._drawer_header("Recent"))
        for row in docs[:12]:
            meta = " \u00b7 ".join(x for x in (
                row.get("source_type", ""),
                (row.get("published") or row.get("retrieved") or "")[:10]) if x)
            it = self._drawer_row(
                row.get("title") or "(untitled)", ("doc", row["id"]),
                subtitle=meta)
            self.drawer_list.addItem(self._drawer_row(
                row.get("title") or "(untitled)", ("doc", row["id"]),
                subtitle=meta))

        self.drawer_list.addItem(self._drawer_header("Actions"))
        self.drawer_list.addItem(self._drawer_row(
            "Import legacy history.json\u2026", ("imp",),
            subtitle="one-time migration"))

        current = self._active_collection
        for i in range(self.drawer_list.count()):
            it = self.drawer_list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == ("c", current):
                self.drawer_list.setCurrentItem(it)
                break
        self.drawer_list.blockSignals(False)

    def _on_drawer_row(self, current: QListWidgetItem | None, _previous=None) -> None:
        if current is None:
            return
        role = current.data(Qt.ItemDataRole.UserRole)
        if not isinstance(role, tuple):
            return
        kind = role[0]
        if kind == "ws":
            self.show_page(str(role[1]))

        elif kind == "new":
            self._new_folder()
        elif kind == "imp":
            self._import_legacy()
        elif kind == "doc":
            self._load_note(str(role[1]))
        elif kind == "c":
            self._active_collection = str(role[1] or "")
            lib_page = self.findChild(_LibraryPage)
            if lib_page is not None:
                idx = lib_page.collection_combo.findData(self._active_collection)
                if idx >= 0:
                    lib_page.collection_combo.blockSignals(True)
                    lib_page.collection_combo.setCurrentIndex(idx)
                    lib_page.collection_combo.blockSignals(False)
                    lib_page.refresh()

    def _new_folder(self) -> None:
        name, ok = QInputDialog.getText(self, "New folder", "Folder name:", text="")
        name = (name or "").strip()
        if not ok or not name:
            return
        self.library().create_collection(name)
        self._active_collection = name
        self._refresh_drawer()
        for i in range(self.drawer_list.count()):
            it = self.drawer_list.item(i)
            if it.data(Qt.ItemDataRole.UserRole) == ("c", name):
                self.drawer_list.setCurrentItem(it)
                break

    def _open_recent(self, item: QListWidgetItem) -> None:
        doc_id = item.data(Qt.ItemDataRole.UserRole)
        if doc_id:
            self._load_note(str(doc_id))

    def _load_note(self, doc_id: str) -> None:
        """Load a library document into the editor panes — stays on the home page."""
        try:
            doc = self.library().get(doc_id)
            self.library().record_read(doc_id)
        except KeyError:
            self.set_status(f"No document with id {doc_id}", 5000)
            return
        self._current_doc = doc
        editor = getattr(self, "editor", None)
        if editor is not None:
            editor.set_language(getattr(doc, "language", ""))
            editor.raw_edit.setPlainText(doc.extra.get("raw_text") or doc.text)
            editor.set_output(session.render(doc, style=editor.style(),
                                             markdown=editor.markdown()))
            editor.source_edit.clear()
        self.set_status(f"Loaded {doc.title or doc_id} — edit and re-clean", 5000)

    def _propagate_cleaned_edits(self, editor) -> None:
        """Push hand-edited cleaned text everywhere: library doc, Viewer,
        Document page and notes list. Button shows a loading animation."""
        btn = getattr(editor, "output_update_btn", None)
        text = editor.output_text()
        if btn is not None:
            btn.setEnabled(False)
            btn.setText("Updating…")
        # brief loading beat so the animation is perceptible
        QTimer.singleShot(400, lambda: self._apply_cleaned_edits(editor, text, btn))

    def _apply_cleaned_edits(self, editor, text: str, btn) -> None:
        try:
            doc = getattr(self, "_current_doc", None)
            if doc is not None and text.strip():
                from .model import Block as _B
                doc.blocks = [_B(kind="paragraph", text=text)]
                doc.history.append({"stage": "manual_edit"})
                try:
                    self.library().update(doc)
                except Exception:  # noqa: BLE001
                    pass
            # Viewer workspace shows the same text
            viewer = getattr(self, "output_viewer", None)
            if viewer is not None:
                viewer.set_markdown(text)
            # Document page + notes panel reflect the edit
            for page in self._page_widgets.values():
                refresh = getattr(page, "refresh", None)
                if callable(refresh):
                    try:
                        refresh()
                    except Exception:  # noqa: BLE001
                        pass
            editor.refresh_notes()
            self.set_status("Cleaned text updated everywhere", 3000)
        finally:
            if btn is not None:
                btn.setEnabled(True)
                btn.setText("Update")

    # -- on_ready: rail pages + actions ------------------------------------------
    def on_ready(self) -> None:
        # Frame builds pages via TABS/_v4_page during _setup_v4; here we only
        # attach services that need a visible window and register actions.
        try:
            self.notifications.attach(self)
        except Exception:  # noqa: BLE001
            pass
        self._install_document_palette()
        self._register_actions()
        self._maybe_onboard()
        self._refresh_all_pages()

    def _register_actions(self) -> None:
        reg = self.actions.register
        reg("studio.library", "Open Library", lambda: self.show_page(PAGE_LIBRARY),
            category="Studio", description="Search and browse documents", shortcut="Ctrl+L")
        reg("studio.batch", "Open Batch", lambda: self.show_page(PAGE_BATCH),
            category="Studio", description="Fetch many sources at once")
        reg("studio.fetch", "Fetch Source", self._on_fetch_from_field,
            category="Studio", description="Fetch the URL or file in the source field", shortcut="Ctrl+Enter")
        reg("studio.clean", "Clean Text", self._on_clean_editor,
            category="Studio", description="Clean the pasted text", shortcut="Ctrl+Shift+Return")
        reg("studio.copy", "Copy Output", self._on_copy,
            category="Studio", description="Copy the cleaned text")
        reg("studio.save", "Save Output", self._on_save,
            category="Studio", description="Save the cleaned text to a file")
        reg("studio.add_to_library", "Add to Library", self._on_add_to_library,
            category="Studio", description="Store the current document")
        reg("studio.diff", "Show Diff", self._on_diff,
            category="Studio", description="What cleaning removed")
        reg("studio.quality", "Show Quality", self._on_quality,
            category="Studio", description="Quality report for the current document")
        reg("studio.import_legacy", "Import Legacy History", self._import_legacy,
            category="Studio", description="Import notes from the 1.x history.json")
        reg("studio.refresh_library", "Refresh Library", self._refresh_all_pages,
            category="Studio", description="Reload library lists")
        reg("studio.sources", "Open Sources", lambda: self.show_page("sources"),
            category="Studio", description="Installed fetch sources and plugins")
        reg("studio.next_doc", "Next Document", self._step_library_selection,
            category="Studio", description="Move to the next library result", shortcut="Ctrl+]")
        reg("studio.prev_doc", "Previous Document", lambda: self._step_library_selection(-1),
            category="Studio", description="Move to the previous library result", shortcut="Ctrl+[")
        reg("studio.watch_folder", "Watch Folder…", self._watch_folder,
            category="Studio", description="Clean and file new files from a folder")
        reg("studio.sync_export", "Export Library Bundle…", self._sync_export,
            category="Studio", description="Backup the library to a folder")
        reg("studio.sync_import", "Import Library Bundle…", self._sync_import,
            category="Studio", description="Merge a library bundle into this one")
        reg("studio.review", "Review Queue", self._open_review_queue,
            category="Studio", description="Documents not opened recently")
        reg("studio.topics", "Topic Index", self._show_topics,
            category="Studio", description="Terms and the documents that mention them")

    # -- settings ------------------------------------------------------------------
    def build_settings_sections(self, settings) -> None:
        cfg = self._cfg
        # AI controls live in Settings — provider keys, models, engine
        try:
            settings.add_section(
                "Assistant",
                "Provider credentials, models and engine used by the assistant workspace and editor panel.",
                lambda lay: lay.addWidget(self._aikit().settings_widget(lay.parentWidget()), 1))
        except Exception:  # noqa: BLE001
            pass
        settings.add_section(
            "TFCC Studio",
            "Engine settings used by this app. The CLI reads ~/.tfcc/config.toml instead.",
            None,
            fields=[
                Choice("tfcc.default_preset", "Cleaning preset",
                       options=[(n, n) for n in session.preset_names()],
                       default=cfg["default_preset"],
                       hint="Preset used when the editor is set to auto."),
                Choice("tfcc.citation_style", "Citation style",
                       options=[(s.upper(), s) for s in citations.STYLES],
                       default=cfg["citation_style"]),
                Choice("tfcc.output_format", "Default export format",
                       options=[("Markdown", "md"), ("Text", "txt")],
                       default=cfg["output_format"]),
                Number("tfcc.workers", "Batch workers",
                       default=cfg["workers"], lo=1, hi=16, step=1),
                Number("tfcc.interval", "Seconds between requests to one site",
                       default=cfg["interval"], lo=0, hi=60, step=0.5),
                Number("tfcc.retries", "Batch retries",
                       default=cfg["retries"], lo=0, hi=10, step=1),
                Number("tfcc.polish_threshold", "Polish word-drift limit",
                       default=cfg["polish_threshold"], lo=0, hi=0.5, step=0.01),
                Text("tfcc.ollama_url", "Ollama URL", default=cfg["ollama_url"]),
                Text("tfcc.ollama_model", "Ollama model", default=cfg["ollama_model"]),
                Toggle("tfcc.allow_remote_models", "Allow remote model hosts",
                       default=cfg["allow_remote_models"]),
                Text("tfcc.whisper_model", "Whisper model size",
                       default=cfg["whisper_model"],
                       hint="Used by the audio command in the CLI."),
                PathField("tfcc.library_path", "Library database",
                          default=str(cfg["library_path"]), directory=False,
                          filters="SQLite database (*.db);;All files (*)",
                          hint="The app reopens the library when this changes.",
                          on_change=lambda *_a: self._reload_library()),
                Button("open_library_folder", "Open library folder",
                       on_change=self._open_library_folder,
                       hint="Reveal the folder containing library.db."),
                Button("import_legacy_history", "Import legacy history.json…",
                       on_change=self._import_legacy,
                       hint="Import notes from the 1.x app (idempotent)."),
                Info("tfcc_about", "About",
                     hint=f"Config file: {session.config.CONFIG_PATH} — edit it for CLI settings."),
            ])

    def _reload_library(self) -> None:
        old = self._library
        self._library = None
        if old is not None:
            try:
                old.close()
            except Exception:  # noqa: BLE001
                pass
        self.library()
        self._refresh_drawer()
        self._refresh_all_pages()
        self.set_status(f"Library: {self.library_path()}", 4000)

    def _open_library_folder(self) -> None:
        folder = Path(self.library_path()).parent
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _import_legacy(self) -> None:
        # The 1.x app stored notes under QStandardPaths AppConfigLocation with
        # org "Rama" / app "Transcript Cleaner"; also check a few common spots.
        home = Path.home()
        candidates = [p for p in (
            home / "Library/Application Support/Rama/Transcript Cleaner/history.json",
            home / "Library/Application Support/TFCC/Transcript Cleaner/history.json",
            home / ".config/Rama/Transcript Cleaner/history.json",
            home / ".config/TFCC/transcript-cleaner/history.json",
            home / ".tfcc/history.json",
        ) if p.exists()]
        if candidates:
            path, _ = QFileDialog.getOpenFileName(
                self, "Import legacy history", str(candidates[0]), "JSON files (*.json)")
        else:
            path, _ = QFileDialog.getOpenFileName(
                self, "Import legacy history", str(Path.home()), "JSON files (*.json)")
        if not path:
            return
        try:
            result = self.library().import_legacy(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Import failed", str(exc))
            return
        self.notifications.send(
            "Legacy import",
            f"Added {result['added']} note(s), skipped {result['skipped']}.", "success")
        self.set_status(f"Imported {result['added']} note(s)", 5000)
        self._refresh_all_pages()

    # -- page navigation -----------------------------------------------------------
    def set_status(self, message: str, timeout_ms: int = 0) -> None:
        """Status bar is hidden; mirror messages into the editor's status line."""
        super().set_status(message, timeout_ms)
        editor = getattr(self, "editor", None)
        if editor is not None:
            editor.status_label.setText(message)

    def _open_document(self, doc_id: str) -> None:
        page = self.findChild(_DocumentPage)
        if page is not None and page.show_document(doc_id):
            self.show_page(PAGE_DOCUMENT)

    def _refresh_all_pages(self) -> None:
        self._refresh_drawer()
        editor = getattr(self, "editor", None)
        if editor is not None:
            editor.refresh_notes()
        lib_page = self.findChild(_LibraryPage)
        if lib_page is not None:
            lib_page.refresh()
        doc_page = self.findChild(_DocumentPage)
        if doc_page is not None and doc_page._doc is not None:
            doc_page._refresh_text_tabs()

    # -- command palette with document search ------------------------------------
    def _install_document_palette(self) -> None:
        """Replace the shell palette with one that also searches documents."""
        palette = _StudioPalette(
            self.actions, self, prefs=self.prefs,
            doc_searcher=self._palette_doc_search,
            on_open_doc=self._open_document)
        self.command_palette = palette
        self.actions.register(
            "app.command_palette", "Open Command Palette", palette.open,
            category="Application",
            description="Search commands and library documents", shortcut="Ctrl+K")

    def _palette_doc_search(self, query: str) -> list[tuple[str, str, str]]:
        try:
            hits = self.library().search(query, limit=8)
        except Exception:  # noqa: BLE001
            return []
        return [(h["id"], h.get("title") or h["id"], h.get("snippet") or "")
                for h in hits]

    # -- library power features ---------------------------------------------------
    def _step_library_selection(self, delta: int = 1) -> None:
        page = self.findChild(_LibraryPage)
        if page is None or not page.isVisible():
            self.show_page(PAGE_LIBRARY)
            page = self.findChild(_LibraryPage)
        if page is None:
            return
        row = page.list.currentRow()
        count = page.list.count()
        if count == 0:
            return
        page.list.setCurrentRow((row + delta) % count)
        item = page.list.currentItem()
        if item is not None:
            page._open_item(item)

    def _open_review_queue(self) -> None:
        rows = session.review_queue(self.library(), days=30, limit=30)
        if not rows:
            self.set_status("Nothing due for review", 3000)
            return
        menu = _SquircleMenu(self)
        for r in rows:
            label = f"{r['title'] or r['id']}  ({(r['last_read'] or 'never')[:10]})"
            menu.addAction(label[:90],
                           lambda i=str(r["id"]): self._open_document(i))
        menu.exec(self.mapToGlobal(self.rect().center()))

    def _show_topics(self) -> None:
        from tfcc import topics as _topics
        lib = self.library()
        docs = [lib.get(r["id"]) for r in lib.list()]
        index = _topics.index_topics(docs)
        dialog = QDialog(self)
        dialog.setWindowTitle("Topic index")
        dialog.resize(520, 480)
        lay = QVBoxLayout(dialog)
        view = QPlainTextEdit(dialog)
        view.setReadOnly(True)
        lines = [f"{len(ids):3d} docs  {term}" for term, ids in
                 sorted(index.items(), key=lambda kv: -len(kv[1]))[:200]]
        view.setPlainText("\n".join(lines) or "No topics found")
        lay.addWidget(view)
        dialog.exec()

    def _watch_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Folder to watch")
        if not folder:
            return
        from tfcc import watch as _watch
        lib = self.library()
        report = _watch.scan_once(
            folder, lib, preset=str(self.prefs.get("tfcc.default_preset", "default")))
        self.notifications.send(
            "Watch folder",
            f"+{report['added']} new, {report['failed']} failed, {report['skipped']} seen.",
            "error" if report["failed"] else "success")
        self.set_status(f"Watch scan: +{report['added']} documents", 5000)
        self._refresh_all_pages()

    def _sync_export(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Export library bundle to")
        if not folder:
            return
        from tfcc import sync as _sync
        try:
            _sync.export_bundle(self.library(), folder)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        self.notifications.send("Library exported", f"Bundle written to {folder}", "success")
        self.set_status(f"Exported library bundle to {folder}", 5000)

    def _sync_import(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Import library bundle from")
        if not folder:
            return
        from tfcc import sync as _sync
        try:
            result = _sync.import_bundle(folder, self.library())
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Import failed", str(exc))
            return
        self.notifications.send(
            "Library imported",
            f"Added {result['added']} document(s), skipped {result['skipped']}.", "success")
        self._refresh_all_pages()

    # -- first-run onboarding ------------------------------------------------------
    def _maybe_onboard(self) -> None:
        if self.prefs.get("tfcc.onboarded"):
            return
        from PySide6.QtGui import QGuiApplication
        if QGuiApplication.platformName() == "offscreen":
            self.prefs.set("tfcc.onboarded", True)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Welcome to TFCC Studio")
        dialog.resize(480, 380)
        lay = QVBoxLayout(dialog)
        lay.addWidget(QLabel(
            "<b>Welcome.</b><br><br>"
            "TFCC Studio fetches text from YouTube, web pages and files, cleans it, "
            "and keeps everything in a searchable library.<br><br>"
            "A few quick choices:"))
        lay.addWidget(QLabel("Cleaning preset:"))
        preset_combo = _SquircleCombo(self.ui, dialog)
        for name in session.preset_names():
            preset_combo.addItem(name, name)
        preset_combo.setCurrentText(
            str(self.prefs.get("tfcc.default_preset", self._cfg["default_preset"])))
        lay.addWidget(preset_combo)
        lay.addWidget(QLabel("Citation style:"))
        style_combo = _SquircleCombo(self.ui, dialog)
        for style in citations.STYLES:
            style_combo.addItem(style.upper(), style)
        style_combo.setCurrentText(
            str(self.prefs.get("tfcc.citation_style", self._cfg["citation_style"])).upper())
        lay.addWidget(style_combo)
        lay.addWidget(QLabel(f"Library: {self.library_path()}"))
        buttons = QHBoxLayout()
        skip = QPushButton("Skip", dialog)
        skip.clicked.connect(dialog.reject)
        go = QPushButton("Get started", dialog)
        go.setDefault(True)
        go.clicked.connect(dialog.accept)
        buttons.addStretch(1)
        buttons.addWidget(skip)
        buttons.addWidget(go)
        lay.addLayout(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.prefs.set("tfcc.default_preset", preset_combo.currentData())
            self.prefs.set("tfcc.citation_style", style_combo.currentData())
        self.prefs.set("tfcc.onboarded", True)

    # -- editor actions --------------------------------------------------------------
    def _on_fetch_from_field(self) -> None:
        src = self.editor.source_edit.text().strip()
        if src:
            self._on_fetch(src)

    def _on_stop_fetch(self) -> None:
        """Stop fetching: drop the queue and orphan the in-flight worker.
        We never terminate() a Python QThread (it segfaults mid-request);
        the orphan finishes silently in the background."""
        self._fetch_pending.clear()
        self.editor.set_queue([])
        for worker in list(self._workers):
            for sig in (getattr(worker, "done", None),
                        getattr(worker, "failed", None)):
                if sig is not None:
                    try:
                        sig.disconnect()
                    except (TypeError, RuntimeError):
                        pass
            self._workers.remove(worker)
            self._fetch_orphans.append(worker)
            worker.finished.connect(
                lambda w=worker: self._fetch_orphans.remove(w)
                if w in self._fetch_orphans else None)
        self.editor.set_fetching(False)
        self.editor.fetch_btn.setEnabled(True)
        self.set_status("Fetch stopped", 3000)

    def _on_fetch(self, source: str) -> None:
        source = (source or "").strip()
        if not source:
            return
        busy = self._workers and any(w.isRunning() for w in self._workers)
        if busy:
            # Queue it: fetches run one at a time, results land in order.
            self._fetch_pending.append(source)
            self.editor.set_queue(self._fetch_pending)
            self.set_status(f"Queued ({len(self._fetch_pending)}): {source}", 4000)
            return
        self.editor.fetch_btn.setEnabled(False)
        worker = _FetchWorker(source)
        worker.done.connect(self._on_fetch_done)
        worker.failed.connect(self._on_fetch_failed)
        worker.finished.connect(lambda w=worker: self._forget_worker(w))
        self._workers.append(worker)
        worker.start()
        self.editor.set_fetching(True)
        self.set_status(f"Fetching {source}…")

    def _pump_fetch_queue(self) -> None:
        """Start the next queued fetch, if any. Called when a fetch finishes."""
        if self._fetch_pending:
            nxt = self._fetch_pending.pop(0)
            self.editor.set_queue(self._fetch_pending)
            self._on_fetch(nxt)

    def _forget_worker(self, worker: QThread) -> None:
        if worker in self._workers:
            self._workers.remove(worker)
        self.editor.fetch_btn.setEnabled(True)
        if not any(w.isRunning() for w in self._workers):
            self.editor.set_fetching(False)
        QTimer.singleShot(0, self._pump_fetch_queue)

    def _on_fetch_done(self, doc: Document) -> None:
        preset = self._preset(doc)
        try:
            doc.extra["raw_envelope"] = session.raw_envelope(doc)
        except Exception:  # noqa: BLE001
            pass
        session.clean_in_place(doc, preset=preset)
        doc_id, is_new, flags = session.store_document(doc, self.library())
        self._show_cleaned(doc)
        title = doc.title or doc.source_name or doc_id
        self.set_status(f"{'Saved' if is_new else 'Already in library'}: {title}", 6000)
        if flags:
            self.set_status(f"{title} — quality flags: {'; '.join(flags[:2])}", 8000)
        self._refresh_all_pages()

    def _on_fetch_failed(self, message: str) -> None:
        # A bare pasted transcript is not a fetchable source: treat it as text.
        src = self.editor.source_edit.text().strip()
        if src and not Path(src).exists() and not src.startswith(("http://", "https://")):
            try:
                doc = session.paste_document(src)
            except ValueError:
                self.set_status(f"Fetch failed: {message}", 8000)
                return
            cleaned, _ = session.clean_copy(doc, preset=self._preset(doc))
            self._show_cleaned(cleaned)
            self.set_status("Treated input as pasted text", 4000)
            return
        self.set_status(f"Fetch failed: {message}", 8000)

    def _new_document(self) -> None:
        """Cmd/Ctrl+N — start a fresh editor document."""
        ed = getattr(self, "editor", None)
        if ed is None:
            return
        try:
            self._show_tab("Home")
        except Exception:  # noqa: BLE001
            pass
        for attr in ("raw_edit", "output"):
            w = getattr(ed, attr, None)
            if w is not None:
                w.clear()
        if hasattr(ed, "set_queue"):
            ed.set_queue([])
        if hasattr(ed, "set_fetching"):
            ed.set_fetching(False)

    def _on_print(self) -> None:
        """Cmd/Ctrl+P — print the editor's cleaned output (falls back to raw)."""
        from PySide6.QtGui import QTextDocument
        from PySide6.QtPrintSupport import QPrinter
        ed = getattr(self, "editor", None)
        text = ""
        if ed is not None:
            out = getattr(ed, "output", None)
            text = out.toPlainText() if out is not None else ""
            if not text.strip():
                raw = getattr(ed, "raw_edit", None)
                text = raw.toPlainText() if raw is not None else ""
        if not text.strip():
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        doc = QTextDocument()
        doc.setPlainText(text)
        dlg = QMessageBox(self)
        doc.print_(printer)

    def _toggle_fullscreen(self) -> None:
        self.setWindowState(
            Qt.WindowState.WindowFullScreen
            if not self.isFullScreen() else Qt.WindowState.WindowNoState)

    def _paste_match_style(self) -> None:
        """Paste-and-match-style — plain-text editors paste identically;
        forward to the focused editor widget."""
        w = QApplication.focusWidget()
        paste = getattr(w, "paste", None)
        if callable(paste):
            paste()

    def _find_edit(self):
        """The text edit find should target (editor raw or output)."""
        ed = getattr(self, "editor", None)
        if ed is None:
            return None
        for attr in ("output", "raw_edit"):
            w = getattr(ed, attr, None)
            if w is not None and w.hasFocus():
                return w
        for attr in ("output", "raw_edit"):
            w = getattr(ed, attr, None)
            if w is not None:
                return w
        return None

    def _find_prompt(self) -> None:
        from PySide6.QtWidgets import QInputDialog
        edit = self._find_edit()
        if edit is None:
            return
        cur = edit.textCursor()
        sel = cur.selectedText()
        text, ok = QInputDialog.getText(
            self, "Find", "Find:",
            text=sel or getattr(self, "_find_text", ""))
        if not ok:
            return
        self._find_text = text
        self._find_edit_widget = edit
        if text:
            self._find_in(edit, text, backwards=False)

    def _find_in(self, edit, text: str, backwards: bool) -> bool:
        doc = edit.document()
        cursor = edit.textCursor()
        flags = QTextDocument.FindFlag.FindCaseSensitively
        if backwards:
            flags |= QTextDocument.FindFlag.FindBackward
        found = doc.find(text, cursor, flags)
        if found.isNull():
            # wrap around
            cursor.movePosition(
                QTextCursor.MoveOperation.Start
                if not backwards else QTextCursor.MoveOperation.End)
            found = doc.find(text, cursor, flags)
        if not found.isNull():
            edit.setTextCursor(found)
            edit.ensureCursorVisible()
            return True
        return False

    def _find_step(self, direction: int) -> None:
        text = getattr(self, "_find_text", "")
        edit = getattr(self, "_find_edit_widget", None) or self._find_edit()
        if not text or edit is None:
            self._find_prompt()
            return
        self._find_edit_widget = edit
        self._find_in(edit, text, backwards=direction < 0)

    def _on_open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open document",
            "", "Documents (*.txt *.md *.srt *.vtt *.html *.htm *.docx *.pdf);;All files (*)")
        if not path:
            return
        self.editor.source_edit.setText(path)
        self._on_fetch(path)

    def _on_clean_editor(self) -> None:
        raw = self.editor.raw_edit.toPlainText()
        try:
            doc = session.paste_document(raw)
        except ValueError:
            self.set_status("Paste or fetch some text first", 4000)
            return
        cleaned, _ = session.clean_copy(doc, preset=self._preset(doc))
        self._show_cleaned(cleaned)
        self.set_status("Cleaned — nothing saved yet; use Add to library", 4000)

    def _show_cleaned(self, doc: Document) -> None:
        self._current_doc = doc
        self.editor.set_language(getattr(doc, "language", ""))
        self.editor.set_output(session.render(doc, style=self._style(),
                                              markdown=self.editor.markdown()))
        self.editor.raw_edit.setPlainText(
            doc.extra.get("raw_envelope") or doc.extra.get("raw_text", ""))

    def _on_copy(self) -> None:
        text = self.editor.output_text()
        if text.strip():
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.clipboard().setText(text)
            self.set_status("Copied to clipboard", 3000)
        else:
            self.set_status("Nothing to copy — run Clean or Fetch first", 4000)

    def _on_save(self) -> None:
        text = self.editor.output_text()
        if not text.strip():
            self.set_status("Nothing to save — run Clean or Fetch first", 4000)
            return
        fmt = "md" if self.editor.markdown() else "txt"
        title = (self._current_doc.title if self._current_doc else None) or "document"
        folder = self.editor.save_folder()

        if folder:
            # default folder set: auto-save straight into it, no dialog
            safe = "".join(c if c.isalnum() or c in "-_ " else "-"
                           for c in title).strip()[:80] or "document"
            path = Path(folder) / f"{safe}.{fmt}"
            self.editor.set_saving(True)
            QTimer.singleShot(350, lambda: self._write_save(path, text))
            return

        default = f"{title}.{fmt}"
        path, _ = QFileDialog.getSaveFileName(
            self, "Save document", default,
            "Markdown (*.md);;Text files (*.txt)")
        if not path:
            return
        self.editor.set_saving(True)
        QTimer.singleShot(350, lambda: self._write_save(Path(path), text))

    def _write_save(self, path: Path, text: str) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        except OSError as exc:
            self.set_status(f"Could not save: {exc}", 8000)
        else:
            self.set_status(f"Saved {path.name} → {path.parent}", 4000)
        self.editor.set_saving(False)

    def _on_add_to_library(self) -> None:
        doc = self._current_doc
        if doc is None:
            self.set_status("Nothing to add — run Clean or Fetch first", 4000)
            return
        doc_id, is_new, _flags = session.store_document(doc, self.library())
        self._refresh_all_pages()
        self.set_status(
            f"{'Added' if is_new else 'Already in library'}: {doc.title or doc_id}", 5000)

    def _on_diff(self) -> None:
        doc = self._current_doc
        if doc is None:
            self.set_status("Nothing to diff — run Clean or Fetch first", 4000)
            return
        html = session.diff_html(doc)
        if html is None:
            self.set_status("No raw text kept for this document", 4000)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Diff — what cleaning removed")
        dialog.resize(760, 560)
        lay = QVBoxLayout(dialog)
        view = QTextBrowser(dialog)
        view.setHtml(html)
        lay.addWidget(view)
        dialog.exec()

    def _on_quality(self) -> None:
        doc = self._current_doc
        if doc is None:
            self.set_status("Nothing to check — run Clean or Fetch first", 4000)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Quality report")
        dialog.resize(560, 420)
        lay = QVBoxLayout(dialog)
        view = QPlainTextEdit(dialog)
        view.setReadOnly(True)
        view.setPlainText(session.quality_text(doc))
        lay.addWidget(view)
        dialog.exec()

    def _icon_button(self, kind: str, tooltip: str = ""):
        """AppShell-compatible helper: themed icon button for page chrome."""
        try:
            return _FrameIconButton(kind, self.ui, tooltip)
        except Exception:  # noqa: BLE001
            from PySide6.QtWidgets import QPushButton
            b = QPushButton(tooltip or kind)
            b.setToolTip(tooltip)
            return b

    def set_page_title(self, key: str = "", title: str = "") -> None:
        label = title or key or ""
        self.setWindowTitle(f"TFCC Studio — {label}" if label else "TFCC Studio")

    def set_status(self, message: str, timeout_ms: int = 0) -> None:
        label = getattr(self, "_status_label", None)
        if label is not None:
            label.setText(message)
            label.setToolTip(message)
            if timeout_ms:
                QTimer.singleShot(timeout_ms, lambda: label.setText(""))

    # -- lifecycle ------------------------------------------------------------------
    def closeEvent(self, event) -> None:
        for worker in list(getattr(self, "_workers", [])):
            worker.wait(15000)
        for worker in list(getattr(self, "_batch_workers", [])):
            worker.wait(15000)
        if self._library is not None:
            try:
                self._library.close()
            except Exception:  # noqa: BLE001
                pass
        super().closeEvent(event)


if __name__ == "__main__":
    _app = QApplication.instance() or QApplication(sys.argv)
    try:
        from components.shared.hover_tips import install_hover_tips
        install_hover_tips(_app)
    except Exception:  # noqa: BLE001
        pass

    # Single instance: a second launch pings the running window and exits.
    # TFCC_SOCKET lets you run a second, independent instance alongside.
    _SOCKET = os.environ.get("TFCC_SOCKET", "tfcc-studio")
    _probe = QLocalSocket()
    _probe.connectToServer(_SOCKET)
    if _probe.waitForConnected(200):
        _probe.write(b"activate")
        _probe.flush()
        _probe.disconnectFromServer()
        raise SystemExit(0)
    _probe.deleteLater()
    QLocalServer.removeServer(_SOCKET)   # clear a stale socket file
    _server = QLocalServer()
    _server.listen(_SOCKET)

    _win = StudioWindow()
    try:
        _win.prefs.restore_geometry(_win)
    except Exception:  # noqa: BLE001
        pass
    if not _win.frameGeometry().isValid() or _win.width() < 400:
        _win.resize(1440, 900)
    _win.show()

    # Pre-warm the VRIE WebEngine once the app has fully loaded, so the
    # Viewer tab opens instantly instead of spinning up Chromium on demand.
    def _warm_viewer() -> None:
        viewer = getattr(_win, "output_viewer", None)
        if viewer is not None:
            viewer._boot_engine()
    QTimer.singleShot(1500, _warm_viewer)

    def _activate_existing() -> None:
        while _server.hasPendingConnections():
            conn = _server.nextPendingConnection()
            conn.disconnectFromServer()
            conn.deleteLater()
        _win.showNormal()
        _win.raise_()
        _win.activateWindow()

    _server.newConnection.connect(_activate_existing)
    _rc = _app.exec()
    # QtWebEngine teardown segfaults inside QApplication's destructor on
    # Python 3.15/PySide6 — destroy web views while the app object is alive.
    try:
        from PySide6.QtWebEngineWidgets import QWebEngineView
        for w in list(_app.topLevelWidgets()):
            for v in w.findChildren(QWebEngineView):
                v.setPage(None)
                v.deleteLater()
        for v in list(_app.findChildren(QWebEngineView)):
            v.setPage(None)
            v.deleteLater()
        _app.processEvents()
    except Exception:  # noqa: BLE001
        pass
    raise SystemExit(_rc)
