"""Shared Studio controls, delegates, and viewer utilities."""
from . import common as _common
from .common import *  # noqa: F403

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
register_icon("eye", _eye_icon)


# ---------------------------------------------------------------------------
# Widgets ported from the 1.x app: note cards, squircle card, folder pills
# ---------------------------------------------------------------------------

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



"""Studio workspace pages and page-specific widgets."""
from . import common as _common
from .common import *  # noqa: F403
from .workers import *  # noqa: F403
from .widgets import *  # noqa: F403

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
        from RamaVRIECanvas import RichPage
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
            PROJECT_ROOT / "assets" / "loading.svg", size=44,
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



__all__ = list(_common.__all__) + [name for name, value in globals().items() if name.startswith("_") and name not in _common.__all__ and getattr(value, "__module__", None) == __name__] + [name for name, value in globals().items() if not name.startswith("_") and getattr(value, "__module__", None) == __name__]
