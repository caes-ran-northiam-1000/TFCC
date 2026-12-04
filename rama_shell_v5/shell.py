"""AppContext and AppShell: the framed window with rail, drawer and page stack."""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QEasingCurve, Qt, QTimer, Signal, QVariantAnimation
from PySide6.QtGui import QAction, QIcon, QKeySequence

from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .chrome.drawer import Drawer
from .chrome.panel import _Panel
from .chrome.side_panel import SidePanel
from .chrome.titlebar import TitleBar
from .core.constants import (
    EDGE,
    HOME,
    ICON_BUTTON,
    MAC_LIGHTS_INSET,
    MIN_WINDOW,
    RAIL_WIDTH,
    SETTINGS,
    SIDE_PANEL_DEFAULT,
    SIDE_PANEL_MIN,
    TITLEBAR_HEIGHT,
    TRANSLUCENT_OK,
)
from .core.utils import shortcut_text
from .settings.page import SettingsPage
from .widgets.icons import IconButton

if TYPE_CHECKING:
    from .core.prefs import Prefs
    from .style.ui_style import UIStyle


@dataclass
class AppContext:
    """Everything the shell hands to a window. New services can be added here
    later without breaking subclasses."""

    prefs: Prefs
    ui: UIStyle
    app_name: str = "App"
    org: str = ""


class AppShell(QMainWindow):
    """Title bar + left rail + framed panel (drawer + page stack) + settings.

    Class-level config (read by run()/make_shell()):
        app_name, org, defaults  (defaults overrides e.g. {"theme": "nord"})

    Lifecycle hooks (all optional):
        setup()                              create models/services (before build_*)
        build_drawer_body()                  -> QWidget | None   (None: no drawer)
        build_main_page()                    -> QWidget
        build_settings_sections(settings)    -> None  (call settings.add_section)
        on_ready()                           everything exists
        can_close()                          -> bool  (False vetoes closing)

    Signals:
        pageChanged(key)
        userRequested()      the rail's user button was clicked

    Subclasses overriding __init__ should forward `*args, **kwargs`.
    """

    app_name = "Rama Base"
    org = "Rama"
    defaults: Mapping[str, Any] = {}

    # Chrome metrics (Rag88 design): slim centred icon rail, edge inset on all
    # four sides, and an optional hidden title bar whose controls move to the rail.
    rail_width: int = 42
    rail_button_size: int = 32
    rail_top_gap: int = 20
    edge_inset_all: bool = True
    title_bar_visible: bool = False

    pageChanged = Signal(str)
    userRequested = Signal()

    def __init__(self, ctx: AppContext | Prefs, ui: UIStyle | None = None, title: str | None = None):
        super().__init__()
        if not isinstance(ctx, AppContext):  # legacy: AppShell(prefs, ui, title)
            ctx = AppContext(ctx, ui, title or type(self).app_name, type(self).org)
        elif title:
            ctx = replace(ctx, app_name=title)
        self.ctx = ctx
        self.prefs, self.ui = ctx.prefs, ctx.ui
        prefs, ui = self.prefs, self.ui
        self._pages: dict[str, tuple[QWidget, str]] = {}
        self._lazy: dict[str, tuple[Callable[[], QWidget], str]] = {}
        self._icon_buttons: list[IconButton] = []
        self._rail_buttons: dict[str, IconButton] = {}
        self._history: list[str] = []
        self._drawer_available = True
        self._return_page = HOME
        self.current_page = HOME
        self.setWindowTitle(ctx.app_name or QApplication.applicationName() or "App")
        self.resize(1100, 720)   # minimum size is set (zoom-aware) in _apply_metrics

        self.setup()

        # See-through frame/drawer (macOS). Always created translucent so the
        # "Reduce transparency" switch can flip at runtime; opaque colours
        # simply cover it.
        if TRANSLUCENT_OK:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        # Merge our title bar with the native one where Qt supports it.
        self._unified = False
        if sys.platform == "darwin":
            flags = [
                getattr(Qt.WindowType, name, None)
                for name in ("ExpandedClientAreaHint", "NoTitleBarBackgroundHint")
            ]
            if all(flag is not None for flag in flags):
                for flag in flags:
                    self.setWindowFlag(flag, True)
                self._unified = True

        # Frame: title bar on top; rail + panel below; thin edge right/bottom.
        root = QFrame()
        root.setObjectName("chrome")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.title_bar = self._build_title_bar()
        if self._unified:
            self.title_bar.setObjectName("rail")   # same styling as left rail
            self.title_bar.setStyleSheet("background: transparent; border: none;")
        outer.addWidget(self.title_bar)

        self._middle = QHBoxLayout()
        self._middle.setSpacing(0)
        self.rail = self._build_rail()
        self._middle.addWidget(self.rail)

        self.panel = _Panel(ui)
        panel_row = QHBoxLayout(self.panel)
        panel_row.setContentsMargins(0, 0, 0, 0)
        panel_row.setSpacing(0)
        self.drawer = Drawer(self.windowTitle(), ui)
        self.drawer.widthCommitted.connect(lambda w: self.prefs.set("drawer_width", w))
        panel_row.addWidget(self.drawer)
        self.stack = QStackedWidget()
        panel_row.addWidget(self.stack, 1)
        self.side_panel = SidePanel(ui)
        self.side_panel.widthCommitted.connect(
            lambda w: self.prefs.set("side_panel_width", w))
        self.side_panel.widthLiveChanged.connect(self._side_drag_live)
        panel_row.addWidget(self.side_panel)
        self._middle.addWidget(self.panel, 1)
        outer.addLayout(self._middle, 1)

        self.rail.installEventFilter(self)
        self._drag_pos = None
        self._build_actions()

        # Hooks
        self.set_drawer_body(self.build_drawer_body())
        self.add_page(HOME, self.build_main_page(), self.windowTitle())
        self.settings_page = SettingsPage(prefs, ui)
        self.add_page(SETTINGS, self.settings_page, "Settings")
        self.build_settings_sections(self.settings_page)

        self.drawer.set_state(prefs["drawer_width"], prefs["drawer_expanded"], animate=False)
        self.side_panel.set_state(
            prefs["side_panel_width"], prefs["side_panel_expanded"], animate=False)
        prefs.changed.connect(self._on_pref)
        ui.changed.connect(self._apply_metrics)
        self._apply_metrics()
        self._relocate_title_bar()
        self.show_page(HOME)
        self.panel.raise_edge()

        # right-panel chrome: floating toggle + expand buttons, parented to
        # the panel so they ride its top-right corner
        self.side_toggle = self._icon_button("sidepanel", "Toggle side panel")
        self.side_toggle.setParent(self.panel)
        self.side_toggle.clicked.connect(self.toggle_side_panel)
        self.side_expand = self._icon_button("expand", "Slide panel fully left")
        self.side_expand.setParent(self.panel)
        self.side_expand.clicked.connect(lambda: self._set_side_expanded(True))
        self._side_expanded = False
        self._side_saved_w = SIDE_PANEL_DEFAULT
        self._side_anim = None
        self._side_sliding = False
        self.side_panel._anim.valueChanged.connect(lambda _v: self._place_side_buttons())
        self.drawer._anim.valueChanged.connect(lambda _v: self._place_side_buttons())
        QTimer.singleShot(0, self._place_side_buttons)
        self.on_ready()

    def _relocate_title_bar(self) -> None:
        """When ``title_bar_visible`` is False, hide the title bar and move its
        controls (drawer toggle, back, page title) onto the top of the rail."""
        if self.title_bar_visible or getattr(self, "title_bar", None) is None:
            return
        tb_layout = self.title_bar.layout()
        for w in (self.toggle_button, self.back_button, self.page_title):
            if w is None:
                continue
            tb_layout.removeWidget(w)
            self.rail_top.addWidget(w)
        self.back_button.setText("\u2039")  # icon-only
        self.page_title.hide()
        self.title_bar.hide()

    # -- hooks ---------------------------------------------------------------
    def setup(self) -> None:
        """Create models/services. Runs before any widget of the shell exists."""

    def on_ready(self) -> None:
        """Everything exists: add rail pages, header actions, restore state."""

    def can_close(self) -> bool:
        """Return False to veto closing (e.g. unsaved changes)."""
        return True

    def build_main_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        m = self.ui.s(24)
        layout.setContentsMargins(m, m, m, m)
        layout.addStretch(1)
        title = QLabel("Blank page")
        title.setObjectName("emptyTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint = QLabel(
            f"Toggle the drawer with the button or {shortcut_text('Ctrl+B')}. "
            f"Settings: the gear at the bottom left ({shortcut_text('Ctrl+,')})."
        )
        hint.setObjectName("emptyHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addStretch(1)
        return page

    def build_drawer_body(self) -> QWidget | None:
        """Return the drawer content. None (default) hides the drawer, its
        toggle button and Ctrl+B until set_drawer_body() is called."""
        return None

    def build_settings_sections(self, settings: SettingsPage) -> None:
        pass

    # -- chrome --------------------------------------------------------------
    def _icon_button(self, kind: str, tooltip: str) -> IconButton:
        button = IconButton(kind, self.ui, tooltip)
        self._icon_buttons.append(button)
        return button

    def _build_title_bar(self) -> QWidget:
        bar = TitleBar(self._unified)
        layout = QHBoxLayout(bar)
        layout.setSpacing(6)
        self._title_layout = layout

        self.toggle_button = self._icon_button(
            "sidebar", f"Toggle drawer ({shortcut_text('Ctrl+B')})"
        )
        self.toggle_button.clicked.connect(self.toggle_drawer)
        self.back_button = QPushButton("\u2039  Back")
        self.back_button.setObjectName("headerButton")
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.clicked.connect(self.go_back)
        self.page_title = QLabel()
        self.page_title.setObjectName("headerTitle")
        self.header_extras = QHBoxLayout()
        self.header_extras.setSpacing(6)

        if self._unified:
            m = layout.contentsMargins()
            layout.setContentsMargins(0, m.top(), 14, m.bottom())
            layout.addSpacing(MAC_LIGHTS_INSET)   # room for the native traffic lights
        layout.addWidget(self.toggle_button)
        layout.addWidget(self.back_button)
        layout.addWidget(self.page_title)
        layout.addStretch(1)
        layout.addLayout(self.header_extras)
        return bar

    def _build_rail(self) -> QWidget:
        rail = QWidget()
        rail.setObjectName("rail")
        layout = QVBoxLayout(rail)
        self._rail_layout = layout

        self.home_button = self._icon_button("home", "Home")
        self.home_button.scale = 0.7
        self.home_button.clicked.connect(lambda: self.show_page(HOME))
        self.settings_button = self._icon_button(
            "gear", f"Settings ({shortcut_text('Ctrl+,')})"
        )
        self.settings_button.clicked.connect(self.toggle_settings)
        self.user_button = self._icon_button("user", "Account")
        self.user_button.clicked.connect(self.userRequested)
        self._rail_buttons[HOME] = self.home_button
        self._rail_buttons[SETTINGS] = self.settings_button

        self.rail_top = QVBoxLayout()
        self.rail_top.setContentsMargins(0, 0, 0, 0)
        self.rail_top.setSpacing(6)
        self.rail_top.addWidget(self.home_button, 0, Qt.AlignmentFlag.AlignHCenter)

        layout.addLayout(self.rail_top)
        layout.addStretch(1)
        layout.addWidget(self.settings_button)
        layout.addWidget(self.user_button)
        return rail

    def eventFilter(self, obj, event):
        if obj is self.rail and self._unified:
            from PySide6.QtCore import QEvent, QPoint
            if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                return True
            if event.type() == QEvent.Type.MouseMove and self._drag_pos is not None                     and event.buttons() & Qt.MouseButton.LeftButton:
                self.move(event.globalPosition().toPoint() - self._drag_pos)
                return True
            if event.type() == QEvent.Type.MouseButtonRelease:
                self._drag_pos = None
                return True
        return super().eventFilter(obj, event)

    def _apply_metrics(self) -> None:
        s = self.ui.s
        if not self._unified:
            self.title_bar.setFixedHeight(s(TITLEBAR_HEIGHT))
            left = s(12)
            self._title_layout.setContentsMargins(left, 0, s(14), 0)
        edge = s(EDGE)
        top = edge if self.edge_inset_all else 0
        self._middle.setContentsMargins(0, top, edge, edge)
        self.rail.setFixedWidth(s(self.rail_width))
        pad = max(0, (s(self.rail_width) - s(self.rail_button_size)) // 2)
        self._rail_layout.setContentsMargins(pad, s(4), pad, s(10))
        self._rail_layout.setSpacing(s(6))
        self.rail_top.setSpacing(s(6))
        if self.rail_top_gap and not getattr(self, "_rail_gap_done", False):
            self.rail_top.insertSpacing(0, s(self.rail_top_gap))
            self._rail_gap_done = True
        for button in self._icon_buttons:
            button.rescale()
            button.setFixedSize(s(self.rail_button_size), s(self.rail_button_size))
        for extra in (getattr(self, "toggle_button", None), getattr(self, "back_button", None)):
            if extra is not None:
                try:
                    extra.setFixedSize(s(self.rail_button_size), s(self.rail_button_size))
                except RuntimeError:
                    pass
        self.drawer.rescale()
        self.side_panel.rescale()
        self.panel.raise_edge()
        # [FIX 9] minimum window size follows zoom, but never exceeds the screen.
        w, h = s(MIN_WINDOW[0]), s(MIN_WINDOW[1])
        screen = self.screen()
        if screen is not None:
            avail = screen.availableGeometry()
            w, h = min(w, avail.width()), min(h, avail.height())
        self.setMinimumSize(w, h)

    def _build_actions(self) -> None:
        def action(text: str, key: str, slot: Callable[[], None]) -> QAction:
            act = QAction(text, self)
            act.setShortcut(QKeySequence(key))
            act.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            act.triggered.connect(slot)
            self.addAction(act)
            return act

        self._drawer_action = action("Toggle Drawer", "Ctrl+B", self.toggle_drawer)
        action("Settings", "Ctrl+,", self.toggle_settings)
        # [FIX 5] Esc is only claimed while Settings is showing (see show_page),
        # so editors / search boxes / views on other pages still receive it.
        self._escape_action = action("Close Settings", "Esc", self._escape)
        self._escape_action.setEnabled(False)
        action("Zoom In", "Ctrl+=", lambda: self._zoom_by(0.1))
        action("Zoom Out", "Ctrl+-", lambda: self._zoom_by(-0.1))
        action("Reset Zoom", "Ctrl+0", lambda: self.prefs.set("ui_zoom", 1.0))

    def _zoom_by(self, delta: float) -> None:
        self.prefs.set("ui_zoom", round(self.prefs["ui_zoom"] + delta, 2))

    def _escape(self) -> None:
        if self.current_page == SETTINGS:
            self.close_settings()

    def _sync_drawer_controls(self) -> None:
        """[FIX 11] The drawer is suppressed (not collapsed) on the Settings page."""
        on_settings = self.current_page == SETTINGS
        usable = self._drawer_available and not on_settings
        self.toggle_button.setVisible(self._drawer_available)
        self.toggle_button.setEnabled(usable)
        self._drawer_action.setEnabled(usable)
        self.drawer.set_suppressed(on_settings)
        self.side_panel.set_suppressed(on_settings)
        if hasattr(self, "side_toggle"):
            self.side_toggle.setEnabled(usable)

    # -- public API: pages ---------------------------------------------------
    def add_page(self, key: str, widget: QWidget, title: str | None = None) -> None:
        """Register a page. Re-using a key REPLACES the old page. [SMALL 5]"""
        widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._lazy.pop(key, None)
        title = title or key.title()
        old = self._pages.get(key)
        if old is not None and old[0] is widget:       # same widget: only the title
            self._pages[key] = (widget, title)
            if self.current_page == key:
                self.page_title.setText(title)
            return
        self._pages[key] = (widget, title)
        self.stack.addWidget(widget)
        if old is not None:
            self.stack.removeWidget(old[0])
            old[0].deleteLater()
            if self.current_page == key:
                self.stack.setCurrentWidget(widget)
                self.page_title.setText(title)

    def show_page(self, key: str, *, _record: bool = True) -> None:
        if key not in self._pages and key in self._lazy:  # build lazily, once
            factory, lazy_title = self._lazy.pop(key)
            self.add_page(key, factory(), lazy_title)
        widget, title = self._pages[key]
        previous = self.current_page
        if _record and previous != key and (not self._history or self._history[-1] != previous):
            self._history.append(previous)
            del self._history[:-50]
        if key != SETTINGS:
            self._return_page = key
        self.current_page = key
        self.stack.setCurrentWidget(widget)
        self.page_title.setText(title)
        self.back_button.setVisible(key != HOME)
        for button_key, button in self._rail_buttons.items():
            button.set_active(button_key == key)
        self._escape_action.setEnabled(key == SETTINGS)   # [FIX 5]
        self._sync_drawer_controls()                      # [FIX 11]
        self.pageChanged.emit(key)

    def set_page_title(self, key: str, title: str) -> None:
        if key in self._lazy:
            self._lazy[key] = (self._lazy[key][0], title)
            return
        widget, _ = self._pages[key]
        self._pages[key] = (widget, title)
        if self.current_page == key:
            self.page_title.setText(title)

    def add_rail_page(
        self,
        key: str,
        *,
        icon: str,
        tooltip: str,
        page: QWidget | Callable[[], QWidget],
        title: str | None = None,
    ) -> IconButton:
        """Rail button + page in one call. `page` may be a widget or a factory
        (built the first time the page is shown). `icon` is a built-in glyph
        or a register_icon() name. The button highlights while its page is current."""
        title = title or tooltip
        button = self._icon_button(icon, tooltip)
        button.clicked.connect(lambda _=False, k=key: self.show_page(k))
        self.rail_top.addWidget(button)
        self._rail_buttons[key] = button
        if isinstance(page, QWidget):
            self.add_page(key, page, title)
        else:
            self._lazy[key] = (page, title)
        button.set_active(self.current_page == key)
        return button

    def go_back(self) -> None:
        """Back through the page history (falls back to the page before
        Settings, then Home)."""
        while self._history:
            key = self._history.pop()
            if key != self.current_page and (key in self._pages or key in self._lazy):
                self.show_page(key, _record=False)
                return
        fallback = self._return_page if self.current_page == SETTINGS else HOME
        self.show_page(fallback, _record=False)

    def open_settings(self) -> None:
        self.show_page(SETTINGS)

    def close_settings(self) -> None:
        if self.current_page == SETTINGS:
            self.go_back()

    def toggle_settings(self) -> None:
        self.close_settings() if self.current_page == SETTINGS else self.open_settings()

    # -- public API: header + rail extras ---------------------------------------
    def add_header_widget(self, widget: QWidget) -> None:
        """Add a widget to the right side of the title bar."""
        self.header_extras.addWidget(widget)

    def add_header_action(
        self,
        content: str | QIcon | QAction,
        callback: Callable[[], None] | None = None,
        tooltip: str = "",
    ) -> QPushButton:
        """A flat title-bar button from text, an icon, or an existing QAction
        (handy for old toolbar items). Checkable actions stay in sync. [SMALL 6]"""
        button = QPushButton()
        button.setObjectName("headerButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        if isinstance(content, QAction):
            act = content
            button.setText(act.text().replace("&", ""))
            button.setIcon(act.icon())
            button.setToolTip(tooltip or act.toolTip())
            button.setEnabled(act.isEnabled())
            if act.isCheckable():
                button.setCheckable(True)
                button.setChecked(act.isChecked())
            button.clicked.connect(lambda _=False: act.trigger())

            def sync() -> None:
                try:
                    button.setEnabled(act.isEnabled())
                    button.setText(act.text().replace("&", ""))
                    if act.isCheckable():
                        button.setChecked(act.isChecked())
                except RuntimeError:
                    pass

            act.changed.connect(sync)
        else:
            if isinstance(content, QIcon):
                button.setIcon(content)
            else:
                button.setText(str(content))
            button.setToolTip(tooltip)
        if callback is not None:
            button.clicked.connect(lambda _=False: callback())
        self.header_extras.addWidget(button)
        return button

    def add_rail_widget(self, widget: QWidget) -> None:
        """Add a widget to the rail, under the Home button."""
        self.rail_top.addWidget(widget)

    # -- public API: drawer ----------------------------------------------------
    def toggle_drawer(self) -> None:
        if self._drawer_available:
            self.prefs.set("drawer_expanded", not self.drawer.expanded)

    def set_drawer_body(self, widget: QWidget | None) -> None:
        """Set the drawer content. None hides the drawer, its toggle and Ctrl+B."""
        self.drawer.set_body(widget)
        self._drawer_available = widget is not None
        self.drawer.set_available(self._drawer_available)
        self._sync_drawer_controls()

    def set_drawer_title(self, title: str) -> None:
        self.drawer.set_title(title)

    # -- public API: side panel -------------------------------------------------
    def toggle_side_panel(self) -> None:
        self.prefs.set("side_panel_expanded", not self.side_panel.expanded)

    def set_side_panel_body(self, widget: QWidget | None) -> None:
        """Set the right-panel content (None leaves it empty)."""
        self.side_panel.set_body(widget)

    def set_side_panel_title(self, title: str) -> None:
        self.side_panel.set_title(title)

    # -- side panel chrome ------------------------------------------------------
    def _place_side_buttons(self) -> None:
        if not hasattr(self, "side_toggle"):
            return
        x = self.panel.width() - self.side_toggle.width() - 10
        self.side_toggle.move(x, 10)
        self.side_toggle.raise_()
        self.side_expand.move(x - self.side_expand.width() - 6, 10)
        self.side_expand.raise_()
        want = self.side_panel.width() > 1 and not self._side_expanded
        self.side_expand.setVisible(want)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_side_buttons()

    def _side_full_width(self) -> int:
        # cover the page stack, keep the left drawer
        return max(SIDE_PANEL_MIN, int(self.panel.width() - self.drawer.width()))

    def _restore_stack(self) -> None:
        self.stack.setMinimumWidth(0)
        self.stack.setMaximumWidth(16777215)

    def _stop_side_slide(self) -> None:
        if self._side_anim is not None:
            self._side_anim.stop()
            self._side_anim = None
        self._side_sliding = False

    def _set_side_expanded(self, on: bool) -> None:
        """Slide the side panel max to the left, covering the page stack."""
        if on == self._side_expanded:
            return
        self._side_expanded = on
        self._stop_side_slide()
        if on:
            self._side_saved_w = self.side_panel.full_width
            self._side_slide_from = (self.side_panel.width(), self.stack.width())
            self._side_slide_to = self._side_full_width()
            self._side_sliding = True
            self._side_anim = QVariantAnimation(self)
            self._side_anim.setDuration(300)
            self._side_anim.setEasingCurve(QEasingCurve.InOutCubic)
            self._side_anim.valueChanged.connect(self._side_slide_tick)
            self._side_anim.finished.connect(self._side_slide_done)
            self._side_anim.setStartValue(0.0)
            self._side_anim.setEndValue(1.0)
            self._side_anim.start()
        else:
            self.side_panel.set_state(self._side_saved_w, True)
            self._restore_stack()
        self._place_side_buttons()

    def _side_slide_tick(self, v: float) -> None:
        t = float(v)
        p0, m0 = self._side_slide_from
        self.side_panel.set_width(int(p0 + (self._side_slide_to - p0) * t))
        self.stack.setFixedWidth(int(m0 * (1.0 - t)))
        self._place_side_buttons()

    def _side_slide_done(self) -> None:
        self._side_anim = None
        self._side_sliding = False
        self.side_panel.set_width(self._side_slide_to)
        self.stack.setFixedWidth(0)
        self._place_side_buttons()

    def _side_drag_live(self, _px: int) -> None:
        """Grip drag while expanded: slide the page stack back out."""
        if self._side_expanded and not self._side_sliding:
            self._side_expanded = False
            self._stop_side_slide()
            self._restore_stack()
            self._place_side_buttons()

    # -- events --------------------------------------------------------------
    def _on_pref(self, key: str, _value: object) -> None:
        if key in ("drawer_width", "drawer_expanded"):
            self.drawer.set_state(self.prefs["drawer_width"], self.prefs["drawer_expanded"])
        elif key in ("side_panel_width", "side_panel_expanded"):
            expanded = self.prefs["side_panel_expanded"]
            if not expanded:
                self._side_expanded = False
                self._stop_side_slide()
                self._restore_stack()
            self.side_panel.set_state(
                self.prefs["side_panel_width"], expanded)
            self._place_side_buttons()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not getattr(self, "_cp_installed_app", False):
            self._cp_installed_app = True
            try:
                from .context_panel import install_app_context
                install_app_context(self)
            except Exception:
                pass
            try:
                from .tool_tips import install_hover_tips
                install_hover_tips()
            except Exception:
                pass

    def closeEvent(self, event) -> None:
        if not self.can_close():
            event.ignore()
            return
        self.prefs.save_geometry(self)
        self.prefs.sync()
        super().closeEvent(event)
