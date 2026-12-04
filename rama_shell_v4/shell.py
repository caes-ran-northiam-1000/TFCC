"""AppContext and AppShell: the framed window with rail, drawer and page stack."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, Qt, Signal, QStandardPaths
from PySide6.QtGui import QAction, QIcon, QKeySequence

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QMessageBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .chrome.drawer import Drawer
from .chrome.panel import _Panel
from .chrome.titlebar import TitleBar
from .platform import capabilities, apply_backdrop
from .core.runtime import bind_window
from .core.events import EventBus
from .core.constants import (
    EDGE,
    HOME,
    ICON_BUTTON,
    MAC_LIGHTS_INSET,
    MIN_WINDOW,
    SETTINGS,
    TITLEBAR_HEIGHT,
)
from .core.utils import shortcut_text
from .settings.page import SettingsPage
from .widgets.icons import IconButton
from .design_systems.shared.animation import AnimationManager
from .services import (
    ActionRegistry, CommandPalette, ConfigProfileManager, NotificationCenter,
    PluginManager, ShortcutManager, TrayService,
)
from pathlib import Path
from weakref import ref as weakref_ref
from uuid import uuid4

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
    events: EventBus | None = None
    window_id: str = "main"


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

    # Chrome metrics: slim centred icon rail, edge inset on all four sides,
    # and an optional hidden title bar whose controls move into the visible chrome.
    rail_width: int = 42
    rail_button_size: int = 32
    rail_top_gap: int = 20
    edge_inset_all: bool = True
    title_bar_visible: bool = False

    pageChanged = Signal(str)
    userRequested = Signal()

    def __init__(self, ctx: AppContext):
        super().__init__()
        self.events = ctx.events or EventBus(self)
        ctx = replace(ctx, events=self.events)
        self.ctx = ctx
        self.window_id = ctx.window_id
        self.prefs, self.ui = ctx.prefs, ctx.ui
        prefs, ui = self.prefs, self.ui
        self._pages: dict[str, tuple[QWidget, str]] = {}
        self._lazy: dict[str, tuple[Callable[[], QWidget], str]] = {}
        self._icon_buttons: list[IconButton] = []
        self._rail_buttons: dict[str, IconButton] = {}
        self._history: list[str] = []
        self._active_page_widget: QWidget | None = None
        self._global_toolbar_widgets: list[QWidget] = []
        self._page_toolbar_widgets: dict[str, list[QWidget]] = {}
        self._window_control_widgets: list[QWidget] = []
        self._child_windows: list[AppShell] = []
        self._drag_pos = None
        # Services are per-window. Nothing is installed globally or loaded implicitly.
        self.animations = AnimationManager(ui=self.ui)
        self.actions = ActionRegistry(self)
        self.shortcuts = ShortcutManager(self)
        self.notifications = NotificationCenter(self)
        self.notifications.enabled = bool(self.prefs["toasts_enabled"])
        self.plugins = PluginManager()
        self.tray = TrayService(self, app_name=ctx.app_name)
        self.tray.add_action("show", "Show window", self._restore_from_tray)
        self.tray.add_separator()
        self.tray.add_action("quit", "Quit", QApplication.quit)
        config_root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)
        if not config_root:
            config_root = str(Path.home() / ".config" / "rama-shell-v4")
        self.profiles = ConfigProfileManager(self.prefs, Path(config_root) / "profiles")
        self.command_palette: CommandPalette | None = None
        self._drawer_available = True
        self._drawer_navigation: Any = None
        self._return_page = HOME
        self.current_page = HOME
        self.setWindowTitle(ctx.app_name or QApplication.applicationName() or "App")
        self.resize(1100, 720)   # minimum size is set (zoom-aware) in _apply_metrics

        self.setup()

        # See-through frame/drawer (macOS). Always created translucent so the
        # "Reduce transparency" switch can flip at runtime; opaque colours
        # simply cover it.
        self._platform_caps = capabilities()
        self._frameless = bool(prefs["window_frame"] == "custom" and self._platform_caps.frameless)
        if self._frameless:
            self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        if self._platform_caps.translucency or self._platform_caps.backdrop:
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        # Merge our title bar with the native one where Qt supports it.
        self._unified = False
        if self._platform_caps.unified_titlebar:
            flags = [
                getattr(Qt.WindowType, name, None)
                for name in ("ExpandedClientAreaHint", "NoTitleBarBackgroundHint")
            ]
            if all(flag is not None for flag in flags):
                import warnings
                with warnings.catch_warnings():
                    # ExpandedClientAreaHint aliases the deprecated
                    # MaximizeUsingFullscreenGeometryHint on newer Qt versions.
                    warnings.simplefilter("ignore", DeprecationWarning)
                    for flag in flags:
                        self.setWindowFlag(flag, True)
                self._unified = True

        # Frame: title bar on top; rail + panel below; thin edge right/bottom.
        root = QFrame()
        root.setObjectName("chrome")
        root.setMouseTracking(True)
        root.installEventFilter(self)
        self.setCentralWidget(root)
        self.ui.set_scope(root)
        self.ui.apply()
        if self._frameless:
            # Frameless: drop the chrome backdrop so the strip behind the custom
            # title bar is fully transparent (WA_TranslucentBackground is set
            # above when the platform supports it). Append, don't replace —
            # ui.apply() owns the generated stylesheet on this widget.
            root.setStyleSheet(
                root.styleSheet() + "\n#chrome { background: transparent; }")
        bind_window(self, prefs=self.prefs, ui=self.ui,
                    primary=self.window_id == "main")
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
        self.page_area = QWidget(self.panel)
        self.page_area.setObjectName("pageArea")
        self.page_area_layout = QVBoxLayout(self.page_area)
        self.page_area_layout.setContentsMargins(0, 0, 0, 0)
        self.page_area_layout.setSpacing(0)
        self.header_strip = QFrame(self.page_area)
        self.header_strip.setObjectName("contentHeader")
        self.header_strip.setVisible(not self.title_bar_visible)
        self.header_layout = QHBoxLayout(self.header_strip)
        self.header_layout.setContentsMargins(ui.s(16), ui.s(4), ui.s(16), ui.s(4))
        self.header_layout.setSpacing(ui.s(8))
        self.content_title = QLabel(self.windowTitle())
        self.content_title.setObjectName("contentTitle")
        self.header_layout.addWidget(self.content_title)
        self.header_strip.installEventFilter(self)
        self.content_title.installEventFilter(self)
        self.header_layout.addStretch(1)
        self.page_area_layout.addWidget(self.header_strip)
        self.stack = QStackedWidget()
        self.stack.setObjectName("pageStack")
        self.page_area_layout.addWidget(self.stack, 1)
        from PySide6.QtWidgets import QStatusBar
        self.status = QStatusBar(self.page_area)
        self.status.setObjectName("shellStatusBar")
        self.status.setSizeGripEnabled(False)
        self._status_progress = QProgressBar(self.page_area)
        self._status_progress.setObjectName("statusProgress")
        self._status_progress.setFixedWidth(ui.s(150))
        self._status_progress.setTextVisible(False)
        self._status_progress.hide()
        self.status.addPermanentWidget(self._status_progress)
        self.page_area_layout.addWidget(self.status)
        panel_row.addWidget(self.page_area, 1)
        self._middle.addWidget(self.panel, 1)
        outer.addLayout(self._middle, 1)

        self.rail.installEventFilter(self)
        self._build_actions()
        if self._frameless:
            self._build_window_controls()
        self.command_palette = CommandPalette(self.actions, self, prefs=self.prefs)
        self.actions.register(
            "app.command_palette", "Open Command Palette", self.command_palette.open,
            category="Application", description="Search and run application commands", shortcut="Ctrl+K",
        )
        self.actions.register(
            "appearance.edit_theme", "Edit Current Theme", self.edit_theme,
            category="Appearance", description="Create a custom theme from the current palette",
        )
        self.actions.register("settings.export_profile", "Export Settings Profile", self.export_profile,
                              category="Settings", description="Save non-secret preferences to JSON")
        self.actions.register("settings.import_profile", "Import Settings Profile", self.import_profile,
                              category="Settings", description="Apply a validated JSON settings profile")
        self.actions.register("settings.create_backup", "Create Configuration Backup", self.create_backup,
                              category="Settings", description="Create a recoverable local configuration backup")
        self.actions.register("settings.restore_backup", "Restore Configuration Backup", self.restore_backup,
                              category="Settings", description="Restore a previous local configuration backup")
        self.actions.register("settings.reset_all", "Reset All Settings", self.reset_all_settings,
                              category="Settings", description="Restore all registered settings to defaults")
        self.notifications.attach(root)

        # Hooks
        self.set_drawer_body(self.build_drawer_body())
        self.add_page(HOME, self.build_main_page(), self.windowTitle())
        self.settings_page = SettingsPage(prefs, ui)
        self.add_page(SETTINGS, self.settings_page, "Settings")
        self.build_settings_sections(self.settings_page)
        self.settings_page.add_section(
            "Profiles & Backups",
            "Export or restore preferences. Secret values are never included in profile files.",
            self._build_profile_controls,
        )

        self.drawer.set_state(prefs["drawer_width"], prefs["drawer_expanded"], animate=False)
        prefs.changed.connect(self._on_pref)
        ui.changed.connect(self._apply_metrics)
        self._apply_metrics()
        self._relocate_title_bar()
        self.show_page(HOME)
        self.panel.raise_edge()
        self.on_ready()
        self._apply_metrics()  # include any rail items registered by on_ready()
        self.events.publish("shell.ready", {"app_name": self.ctx.app_name})
        if self._frameless:
            self._install_resize_filters(root)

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
        self.rail_top.removeWidget(self.home_button)
        self.rail_top.insertWidget(1, self.toggle_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.rail_top.insertWidget(2, self.back_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.rail_top.insertWidget(3, self.home_button, 0, Qt.AlignmentFlag.AlignHCenter)
        tb_layout.removeWidget(self.header_extras_host)
        self.header_layout.insertWidget(2, self.header_extras_host)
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

    def publish_event(self, topic: str, payload: Any = None) -> None:
        """Publish an application event to this shell's event bus."""
        self.events.publish(topic, payload)

    def subscribe_event(self, topic: str, callback: Callable[[Any], None],
                        owner: QObject | None = None) -> Callable[[], None]:
        """Subscribe to an application event; tie lifetime to an optional widget."""
        return self.events.subscribe(topic, callback, owner)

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
        bar = TitleBar(self._unified or self._frameless)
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
        self.header_extras_host = QWidget(bar)
        self.header_extras = QHBoxLayout(self.header_extras_host)
        self.header_extras.setContentsMargins(0, 0, 0, 0)
        self.header_extras.setSpacing(6)

        if self._unified:
            m = layout.contentsMargins()
            layout.setContentsMargins(0, m.top(), 14, m.bottom())
            layout.addSpacing(MAC_LIGHTS_INSET)   # room for the native traffic lights
        layout.addWidget(self.toggle_button)
        layout.addWidget(self.back_button)
        layout.addWidget(self.page_title)
        layout.addStretch(1)
        layout.addWidget(self.header_extras_host)
        return bar

    def _build_window_controls(self) -> None:
        """Add accessible minimize, maximize/restore and close controls for custom frames."""
        specs = (("—", "Minimize window", self.showMinimized),
                 ("□", "Maximize or restore window", self._toggle_window_state),
                 ("×", "Close window", self.close))
        for glyph, name, callback in specs:
            button = QPushButton(glyph)
            button.setObjectName("windowControlButton")
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.setFixedSize(self.ui.s(28), self.ui.s(28))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, fn=callback: fn())
            self._window_control_widgets.append(button)

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _toggle_window_state(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._sync_window_controls()

    def _sync_window_controls(self) -> None:
        controls = getattr(self, "_window_control_widgets", [])
        if len(controls) >= 2:
            controls[1].setText("❐" if self.isMaximized() else "□")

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
        self.rail_bottom = QVBoxLayout()
        self.rail_bottom.setContentsMargins(0, 0, 0, 0)
        self.rail_bottom.setSpacing(6)
        self.rail_bottom.addWidget(self.settings_button, 0, Qt.AlignmentFlag.AlignHCenter)
        self.rail_bottom.addWidget(self.user_button, 0, Qt.AlignmentFlag.AlignHCenter)

        layout.addLayout(self.rail_top)
        layout.addStretch(1)
        layout.addLayout(self.rail_bottom)
        return rail

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        drag_targets = tuple(getattr(self, name, None) for name in ("rail", "header_strip", "content_title", "title_bar"))
        if any(obj is target for target in drag_targets if target is not None) and (self._unified or self._frameless):
            if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                handle = self.windowHandle()
                root = self.centralWidget()
                point = obj.mapTo(root, event.position().toPoint()) if root is not None else None
                margin = max(3, self.ui.s(4))
                on_edge = point is not None and (
                    point.x() <= margin or point.y() <= margin
                    or point.x() >= root.width() - margin
                    or point.y() >= root.height() - margin
                )
                if self._frameless and not on_edge:
                    if handle is not None:
                        try:
                            if handle.startSystemMove():
                                event.accept()
                                return True
                        except RuntimeError:
                            pass
                    # Fallback for compositors without a native move operation.
                    self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                    event.accept()
                    return True
                if self._unified and not self._frameless:
                    self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                    event.accept()
                    return True
            if event.type() == QEvent.Type.MouseMove and self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
                self.move(event.globalPosition().toPoint() - self._drag_pos)
                return True
            if event.type() == QEvent.Type.MouseButtonRelease:
                self._drag_pos = None
                return True
        if self._frameless and event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            root = self.centralWidget()
            if root is not None and isinstance(obj, QWidget):
                try:
                    local = event.position().toPoint()
                    point = obj.mapTo(root, local)
                    rect = root.rect()
                    margin = max(3, self.ui.s(4))
                    edges = Qt.Edge(0)
                    if point.x() <= margin: edges |= Qt.Edge.LeftEdge
                    elif point.x() >= rect.width() - margin: edges |= Qt.Edge.RightEdge
                    if point.y() <= margin: edges |= Qt.Edge.TopEdge
                    elif point.y() >= rect.height() - margin: edges |= Qt.Edge.BottomEdge
                    if edges:
                        handle = self.windowHandle()
                        if handle is not None:
                            handle.startSystemResize(edges)
                            event.accept()
                            return True
                except (RuntimeError, AttributeError):
                    pass
        return super().eventFilter(obj, event)

    def _install_resize_filters(self, widget: QWidget) -> None:
        """Install a lightweight event filter so frameless edges remain resizable."""
        widget.installEventFilter(self)
        for child in widget.findChildren(QWidget):
            child.installEventFilter(self)

    def _apply_metrics(self) -> None:
        s = self.ui.s
        if not self._unified:
            self.title_bar.setFixedHeight(s(TITLEBAR_HEIGHT))
            left = s(12)
            self._title_layout.setContentsMargins(left, 0, s(14), 0)
        self._title_layout.setSpacing(s(6))
        edge = s(EDGE)
        top = edge if self.edge_inset_all else 0
        self._middle.setContentsMargins(0, top, edge, edge)
        self.rail.setFixedWidth(s(self.rail_width))
        pad = max(0, (s(self.rail_width) - s(self.rail_button_size)) // 2)
        self._rail_layout.setContentsMargins(pad, s(4), pad, s(10))
        self._rail_layout.setSpacing(s(6))
        self.rail_top.setSpacing(s(6))
        self.rail_bottom.setSpacing(s(6))
        self._status_progress.setFixedWidth(s(150))
        if self.rail_top_gap:
            if not hasattr(self, "_rail_gap_widget"):
                self._rail_gap_widget = QWidget(self.rail)
                self.rail_top.insertWidget(0, self._rail_gap_widget)
            self._rail_gap_widget.setFixedHeight(s(self.rail_top_gap))
        self.header_layout.setContentsMargins(s(16), s(4), s(16), s(4))
        self.header_layout.setSpacing(s(8))
        self.header_extras.setSpacing(s(6))
        for control in self._window_control_widgets:
            control.setFixedSize(s(28), s(28))
        for button in self._icon_buttons:
            scale = self.rail_button_size / ICON_BUTTON
            if button is self.home_button:
                scale *= 0.875
            button.scale = scale
            button.rescale()
        for extra in (getattr(self, "toggle_button", None), getattr(self, "back_button", None)):
            if extra is not None:
                try:
                    extra.setFixedSize(s(self.rail_button_size), s(self.rail_button_size))
                except RuntimeError:
                    pass
        self.drawer.rescale()
        self.panel.raise_edge()
        # minimum window size follows zoom, but never exceeds the screen.
        w, h = s(MIN_WINDOW[0]), s(MIN_WINDOW[1])
        screen = self.screen()
        if screen is not None:
            avail = screen.availableGeometry()
            w, h = min(w, avail.width()), min(h, avail.height())
        self.setMinimumSize(w, h)

    def _build_actions(self) -> None:
        def action(action_id: str, text: str, key: str, slot: Callable[[], None]) -> QAction:
            act = QAction(text, self)
            act.setShortcut(QKeySequence(key))
            act.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            act.triggered.connect(slot)
            self.addAction(act)
            self.actions.add(action_id, act, category="Window", description=text)
            return act

        self._drawer_action = action("window.toggle_drawer", "Toggle Drawer", "Ctrl+B", self.toggle_drawer)
        action("window.settings", "Settings", "Ctrl+,", self.toggle_settings)
        # Esc is only claimed while Settings is showing (see show_page),
        # so editors / search boxes / views on other pages still receive it.
        self._escape_action = action("window.close_settings", "Close Settings", "Esc", self._escape)
        self._escape_action.setEnabled(False)
        action("view.zoom_in", "Zoom In", "Ctrl+=", lambda: self._zoom_by(0.1))
        action("view.zoom_out", "Zoom Out", "Ctrl+-", lambda: self._zoom_by(-0.1))
        action("view.reset_zoom", "Reset Zoom", "Ctrl+0", lambda: self.prefs.set("ui_zoom", 1.0))

    def _zoom_by(self, delta: float) -> None:
        self.prefs.set("ui_zoom", round(self.prefs["ui_zoom"] + delta, 2))

    def _escape(self) -> None:
        if self.current_page == SETTINGS:
            self.close_settings()

    def _sync_drawer_controls(self) -> None:
        """ The drawer is suppressed (not collapsed) on the Settings page."""
        on_settings = self.current_page == SETTINGS
        usable = self._drawer_available and not on_settings
        self.toggle_button.setVisible(self._drawer_available)
        self.toggle_button.setEnabled(usable)
        self._drawer_action.setEnabled(usable)
        self.drawer.set_suppressed(on_settings)

    # -- public API: pages ---------------------------------------------------
    def add_page(self, key: str, widget: QWidget, title: str | None = None) -> None:
        """Register a page. Re-using a key replaces the old page."""
        if not isinstance(key, str) or not key.strip():
            raise ValueError("Page key must be a non-empty string")
        if not isinstance(widget, QWidget):
            raise TypeError("Page must be a QWidget")
        widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._lazy.pop(key, None)
        title = title or key.title()
        old = self._pages.get(key)
        if old is not None and old[0] is widget:       # same widget: only the title
            self._pages[key] = (widget, title)
            if self.current_page == key:
                self.page_title.setText(title)
                self.content_title.setText(title)
            return
        self._pages[key] = (widget, title)
        self.stack.addWidget(widget)
        if self._frameless:
            self._install_resize_filters(widget)
        if old is not None:
            old_widget = old[0]
            if self.current_page == key and self._active_page_widget is old_widget:
                self._page_hook(old_widget, "on_deactivated")
                self._page_hook(old_widget, "on_hide")
            self.stack.removeWidget(old_widget)
            old_widget.deleteLater()
            if self.current_page == key:
                self.stack.setCurrentWidget(widget)
                self._active_page_widget = widget
                self.page_title.setText(title)
                self.content_title.setText(title)
                self._page_hook(widget, "on_show")
                self._page_hook(widget, "on_activated")
                self._refresh_toolbar()

    def show_page(self, key: str, *, _record: bool = True) -> None:
        if key not in self._pages and key in self._lazy:  # build lazily, once
            factory, lazy_title = self._lazy.pop(key)
            self.add_page(key, factory(), lazy_title)
        if key not in self._pages:
            available = sorted(set(self._pages) | set(self._lazy))
            raise KeyError(f"Unknown page {key!r}. Available pages: {', '.join(available)}")
        widget, title = self._pages[key]
        previous = self.current_page
        if _record and previous != key and (not self._history or self._history[-1] != previous):
            self._history.append(previous)
            del self._history[:-50]
        if key != SETTINGS:
            self._return_page = key
        previous_widget = self._active_page_widget
        if previous_widget is not None and previous_widget is not widget:
            self._page_hook(previous_widget, "on_deactivated")
            self._page_hook(previous_widget, "on_hide")
        self.current_page = key
        self._active_page_widget = widget
        self.stack.setCurrentWidget(widget)
        self.page_title.setText(title)
        self.content_title.setText(title)
        self._refresh_toolbar()
        if previous_widget is not widget:
            self._page_hook(widget, "on_show")
            self._page_hook(widget, "on_activated")
        self.back_button.setVisible(key != HOME)
        for button_key, button in self._rail_buttons.items():
            button.set_active(button_key == key)
        if self._drawer_navigation is not None:
            try:
                self._drawer_navigation.set_current(key)
            except RuntimeError:
                self._drawer_navigation = None
        self._escape_action.setEnabled(key == SETTINGS)   #
        self._sync_drawer_controls()                      #
        self.pageChanged.emit(key)
        self.events.publish("shell.page_changed", {"previous": previous, "key": key, "title": title})

    def _page_hook(self, page: QWidget, name: str, *args: Any) -> None:
        """Invoke an optional page lifecycle hook without imposing a base class."""
        hook = getattr(page, name, None)
        if not callable(hook):
            return
        try:
            import inspect
            parameter_count = len(inspect.signature(hook).parameters)
        except (TypeError, ValueError):
            parameter_count = 0
        hook(*args[:parameter_count])

    def set_page_title(self, key: str, title: str) -> None:
        if key in self._lazy:
            self._lazy[key] = (self._lazy[key][0], title)
            return
        widget, _ = self._pages[key]
        self._pages[key] = (widget, title)
        if self.current_page == key:
            self.page_title.setText(title)
            self.content_title.setText(title)

    def add_rail_page(
        self,
        key: str,
        *,
        icon: str,
        tooltip: str,
        page: QWidget | Callable[[], QWidget],
        title: str | None = None,
        placement: str = "top",
    ) -> IconButton:
        """Rail button + page in one call. `page` may be a widget or a factory
        (built the first time the page is shown). `icon` is a built-in glyph
        or a register_icon() name. The button highlights while its page is current."""
        if key in self._rail_buttons:
            raise ValueError(f"A rail button is already registered for page {key!r}")
        if placement not in ("top", "bottom"):
            raise ValueError("Rail placement must be 'top' or 'bottom'")
        title = title or tooltip
        button = self._icon_button(icon, tooltip)
        button.clicked.connect(lambda _=False, k=key: self.show_page(k))
        if placement == "top":
            self.rail_top.addWidget(button)
        elif placement == "bottom":
            self.rail_bottom.insertWidget(max(0, self.rail_bottom.count() - 2), button,
                                          0, Qt.AlignmentFlag.AlignHCenter)
        self._rail_buttons[key] = button
        if isinstance(page, QWidget):
            self.add_page(key, page, title)
        else:
            self._lazy[key] = (page, title)
        button.set_active(self.current_page == key)
        self._apply_metrics()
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
        """Add an always-visible widget to the shell's header action strip.

        Alias for ``add_toolbar_widget(widget)`` with no page scope.
        """
        self.add_toolbar_widget(widget)

    def add_header_action(
        self,
        content: str | QIcon | QAction,
        callback: Callable[[], None] | None = None,
        tooltip: str = "",
    ) -> QPushButton:
        """A flat title-bar button from text, an icon, or an existing QAction
        (handy for old toolbar items). Checkable actions stay in sync."""
        button = QPushButton()
        button.setObjectName("headerButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        if isinstance(content, QAction):
            act = content
            button.setText(act.text().replace("&", ""))
            button.setIcon(act.icon())
            button.setToolTip(tooltip or act.toolTip())
            button.setAccessibleName(tooltip or act.text().replace("&", ""))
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
            def disconnect_action(*_args) -> None:
                try:
                    import warnings
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", RuntimeWarning)
                        act.changed.disconnect(sync)
                except (RuntimeError, TypeError):
                    pass
            button.destroyed.connect(disconnect_action)
        else:
            if isinstance(content, QIcon):
                button.setIcon(content)
            else:
                button.setText(str(content))
            button.setToolTip(tooltip)
            button.setAccessibleName(tooltip or button.text() or "Header action")
        if callback is not None:
            button.clicked.connect(lambda _=False: callback())
        self.add_header_widget(button)
        return button

    def add_rail_widget(self, widget: QWidget, *, placement: str = "top") -> None:
        """Add a widget to the upper or lower rail group."""
        if placement == "top":
            self.rail_top.addWidget(widget)
        elif placement == "bottom":
            self.rail_bottom.insertWidget(max(0, self.rail_bottom.count() - 2), widget)
        else:
            raise ValueError("Rail placement must be 'top' or 'bottom'")

    # -- public API: toolbar, status and split pages --------------------------
    def _refresh_toolbar(self) -> None:
        while self.header_extras.count():
            item = self.header_extras.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
        active = (self._global_toolbar_widgets
                  + self._page_toolbar_widgets.get(self.current_page, [])
                  + self._window_control_widgets)
        for widget in active:
            self.header_extras.addWidget(widget)
            widget.show()

    def add_toolbar_widget(self, widget: QWidget, *, page: str | None = None) -> None:
        """Add a toolbar widget globally or to one page's contextual toolbar."""
        if page is None:
            self._global_toolbar_widgets.append(widget)
            self._refresh_toolbar()
            return
        self._page_toolbar_widgets.setdefault(page, []).append(widget)
        if page == self.current_page:
            self._refresh_toolbar()

    def add_toolbar_action(self, text: str, callback: Callable[[], None], tooltip: str = "", *, page: str | None = None) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("headerButton")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAccessibleName(tooltip or text)
        if tooltip:
            button.setToolTip(tooltip)
        button.clicked.connect(lambda _=False: callback())
        self.add_toolbar_widget(button, page=page)
        return button

    def clear_toolbar(self, *, page: str | None = None) -> None:
        if page is None:
            widgets = self._global_toolbar_widgets
            self._global_toolbar_widgets = []
            for items in self._page_toolbar_widgets.values():
                widgets.extend(items)
            self._page_toolbar_widgets.clear()
        else:
            widgets = self._page_toolbar_widgets.pop(page, [])
        for widget in widgets:
            widget.setParent(None)
            widget.deleteLater()
        self._refresh_toolbar()

    def _build_profile_controls(self, layout) -> None:
        for label, callback in (
            ("Export profile…", self.export_profile),
            ("Import profile…", self.import_profile),
            ("Create backup now", self.create_backup),
            ("Restore backup…", self.restore_backup),
            ("Reset all settings…", self.reset_all_settings),
        ):
            button = QPushButton(label)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, fn=callback: fn())
            layout.addWidget(button)

    def export_profile(self) -> None:
        path, _filter = QFileDialog.getSaveFileName(
            self, "Export Settings Profile", "rama-settings-profile.json", "JSON files (*.json)"
        )
        if path:
            try:
                self.profiles.export_profile(path)
            except Exception as exc:
                QMessageBox.warning(self, "Profile export failed", str(exc))
                return
            self.notifications.send("Profile exported", path, "success")

    def import_profile(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self, "Import Settings Profile", "", "JSON files (*.json)"
        )
        if not path:
            return
        answer = QMessageBox.question(
            self, "Import settings", "Apply this profile? A backup of the current settings will be created first.",
            QMessageBox.StandardButton.Apply | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Apply:
            return
        try:
            applied, skipped = self.profiles.import_profile(path)
        except Exception as exc:
            QMessageBox.warning(self, "Profile import failed", str(exc))
            return
        self.notifications.send("Profile imported", f"Applied {len(applied)} setting(s); skipped {len(skipped)}.", "success")

    def reset_all_settings(self) -> None:
        answer = QMessageBox.question(
            self, "Reset all settings", "Restore every registered setting to its default?",
            QMessageBox.StandardButton.Reset | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Reset:
            return
        try:
            self.profiles.create_backup(label="before-reset-all")
            count = self.settings_page.reset_all_preferences()
        except Exception as exc:
            QMessageBox.warning(self, "Settings reset failed", str(exc))
            return
        self.notifications.send("Settings reset", f"Restored {count} setting(s) to defaults.", "success")

    def create_backup(self) -> None:
        try:
            path = self.profiles.create_backup()
        except Exception as exc:
            QMessageBox.warning(self, "Backup failed", str(exc))
            return
        self.notifications.send("Configuration backup created", str(path), "success")

    def restore_backup(self) -> None:
        backups = self.profiles.list_backups()
        if not backups:
            QMessageBox.information(self, "No backups", "There are no configuration backups to restore yet.")
            return
        path, _filter = QFileDialog.getOpenFileName(
            self, "Restore Configuration Backup", str(self.profiles.backup_dir), "JSON files (*.json)"
        )
        if not path:
            return
        answer = QMessageBox.question(
            self, "Restore backup", "Restore this backup? Current settings will be backed up first.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            applied, skipped = self.profiles.restore_backup(path)
        except Exception as exc:
            QMessageBox.warning(self, "Backup restore failed", str(exc))
            return
        self.notifications.send("Backup restored", f"Restored {len(applied)} setting(s); skipped {len(skipped)}. Restart to reload restored custom themes.", "success")

    def edit_theme(self) -> None:
        """Open the theme editor and activate the newly registered theme."""
        from .services.theme_editor import ThemeEditorDialog
        dialog = ThemeEditorDialog(self.ui.theme, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            theme = dialog.theme()
            from .core.themes import save_theme_pack
            theme_dir = self.profiles.directory.parent / "themes"
            try:
                save_theme_pack(str(theme_dir / f"{theme.key}.json"), [theme])
            except OSError as exc:
                self.notifications.send("Theme not saved", str(exc), "error")
                return
            self.prefs.set("theme", theme.key)
            self.events.publish("theme.created", theme.to_dict())

    def load_plugins(self, groups: tuple[str, ...] | None = None):
        """Explicitly discover and load installed extension entry points."""
        results = self.plugins.load_all(self, groups)
        for result in results:
            if not result.loaded:
                self.notifications.send(
                    f"Plugin failed: {result.name}", result.error, "warning"
                )
        return results

    def show_tray(self) -> bool:
        """Show the optional system tray icon when the desktop provides one."""
        return self.tray.show()

    def set_status(self, message: str, timeout_ms: int = 0) -> None:
        self.status.showMessage(message, timeout_ms)

    def set_progress(self, value: int | None, *, maximum: int = 100, text: str = "") -> None:
        """Show progress in the status bar; ``None`` hides it, ``-1`` is indeterminate."""
        if value is None:
            self._status_progress.hide()
            return
        if maximum < 1:
            raise ValueError("Progress maximum must be positive")
        if value < 0:
            self._status_progress.setRange(0, 0)
        else:
            self._status_progress.setRange(0, maximum)
            self._status_progress.setValue(min(maximum, value))
        self._status_progress.setToolTip(text or ("Working…" if value < 0 else f"{value}/{maximum}"))
        self._status_progress.show()

    def add_split_page(self, key: str, primary: QWidget, secondary: QWidget, *,
                       orientation: Qt.Orientation = Qt.Orientation.Horizontal,
                       title: str | None = None, sizes: tuple[int, int] | None = None) -> QWidget:
        """Register a resizable two-pane page using a native QSplitter."""
        from PySide6.QtWidgets import QSplitter
        splitter = QSplitter(orientation)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(primary)
        splitter.addWidget(secondary)
        if sizes:
            splitter.setSizes(list(sizes))
        self.add_page(key, splitter, title)
        return splitter

    def create_window(self, window_cls: type[AppShell] | None = None, **kwargs: Any) -> AppShell:
        """Create another independently themed shell window in this QApplication."""
        from .app import make_shell
        cls = window_cls or type(self)
        window_id = kwargs.setdefault("window_id", f"secondary-{uuid4().hex[:10]}")
        if window_id == self.window_id or any(child.window_id == window_id for child in self._child_windows):
            raise ValueError(f"Window id {window_id!r} is already in use by this shell")
        window = make_shell(cls, app_name=self.ctx.app_name, org=self.ctx.org, **kwargs)
        self._child_windows.append(window)
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        parent_ref, child_ref = weakref_ref(self), weakref_ref(window)
        def discard_child(*_args) -> None:
            parent, child = parent_ref(), child_ref()
            if parent is not None and child is not None and child in parent._child_windows:
                parent._child_windows.remove(child)
        window.destroyed.connect(discard_child)
        window.show()
        return window

    # -- public API: drawer ----------------------------------------------------
    def toggle_drawer(self) -> None:
        if self._drawer_available:
            self.prefs.set("drawer_expanded", not self.drawer.expanded)

    def set_drawer_body(self, widget: QWidget | None) -> None:
        """Set the drawer content. None hides the drawer, its toggle and Ctrl+B."""
        self.drawer.set_body(widget)
        self._drawer_navigation = widget if callable(getattr(widget, "set_current", None)) else None
        if self._drawer_navigation is not None:
            self._drawer_navigation.set_current(self.current_page)
        self._drawer_available = widget is not None
        self.drawer.set_available(self._drawer_available)
        self._sync_drawer_controls()

    def set_drawer_title(self, title: str) -> None:
        self.drawer.set_title(title)

    # -- events --------------------------------------------------------------
    def _on_pref(self, key: str, _value: object) -> None:
        if key == "toasts_enabled":
            self.notifications.enabled = bool(_value)
        if key in ("drawer_width", "drawer_expanded"):
            self.drawer.set_state(self.prefs["drawer_width"], self.prefs["drawer_expanded"])
        if key in ("backdrop", "reduce_transparency") and self._platform_caps.backdrop:
            kind = self.prefs["backdrop"] if self.ui.backdrop_active else "none"
            apply_backdrop(self, kind, dark=self.ui.theme.mode == "dark")
        current = self._pages.get(self.current_page, (None, ""))[0]
        if current is not None:
            self._page_hook(current, "on_settings_changed", key, _value)

    def closeEvent(self, event) -> None:
        if not self.can_close():
            event.ignore()
            return
        current = self._pages.get(self.current_page, (None, ""))[0]
        if current is not None:
            self._page_hook(current, "on_deactivated")
            self._page_hook(current, "on_hide")
        self.events.publish("shell.closing", {"page": self.current_page})
        self.tray.hide()
        self.prefs.save_geometry(self)
        self.prefs.sync()
        super().closeEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_window_controls()
        if self.ui.backdrop_active:
            apply_backdrop(self, self.prefs["backdrop"], dark=self.ui.theme.mode == "dark")

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.Type.WindowStateChange:
            self._sync_window_controls()
