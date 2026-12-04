"""The demo app (`python -m rama_shell_v4`) — a design-capability showcase.

Workspaces: Home, Components, Data, Forms, Fluent, Logs and About, reachable
from both the navigation rail and the drawer's SectionedNav.
"""

from __future__ import annotations

import logging
import random
from typing import ClassVar

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QStandardItem, QStandardItemModel, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QGroupBox,
    QPlainTextEdit,
    QProgressBar,
    QSlider,
    QSplitter,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QTextBrowser,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .app import run
import html
from .core.themes import THEMES
from .design_systems import (
    BadgeTone,
    ButtonSize,
    ButtonVariant,
    ChipVariant,
    DepthLevel,
    FluentButton,
    FluentCard,
    FluentCheckbox,
    FluentCommandBar,
    FluentNavigationView,
    FluentSwitch,
    FluentTextField,
    InfoBar,
    MaterialButton,
    MaterialCheckbox,
    MaterialChip,
    MaterialDataTable,
    MaterialEmptyState,
    MaterialInfoBar,
    MaterialProgressRing,
    MaterialSegmentedControl,
    MaterialSwitch,
    MaterialTextField,
    ProgressRing,
    SegmentedControl,
    StatusBadge,
    TextFieldVariant,
)
from .design_systems import MaterialBottomSheet, MaterialDialog, ThemedDialog
from .design_systems.fluent.button import ButtonStyle
from .services.log_viewer import LogViewer
from .settings.fields import Choice, Number, Slider, Text, Toggle
from .settings.page import SettingsPage
from .shell import AppShell
from .widgets.hover_button import HoverButton
from .widgets.nav import SectionedNav
from .widgets.select import DropDown
from .widgets.stepper import Stepper


# -- small layout helpers ----------------------------------------------------

from ._demo_components import (
    _card_shell, _caption, _heading, _page, _section_title, _vrow,
    _FramelessPreview, _HoverFrame, _LoadingOverlay, _MacChromePreview,
    _PanelItem, _RetractablePanel, _SelectionPanel, _SquircleDropdown,
    _SquircleFrame, _SquircleHoverFrame,
)

class Demo(AppShell):
    app_name = "Rama Shell V4"
    defaults: ClassVar[dict] = {"theme": "midnight"}

    PAGES = (
        ("home", "⌂", "Home"),
        ("components", "◈", "Components"),
        ("data", "▦", "Data"),
        ("forms", "✎", "Forms"),
        ("fluent", "❖", "Fluent 2"),
        ("logs", "≡", "Logs"),
        ("lab", "◐", "Theme Lab"),
        ("dialogs", "✦", "Dialogs"),
        ("widgets", "▤", "Widget Kit"),
        ("windows", "⧉", "Windows"),
        ("composer", "✎", "Composer"),
        ("hover", "≈", "Hover FX"),
        ("squircle", "◯", "Squircle"),
        ("squircle-hover", "◍", "Squircle Hover"),
        ("selection", "☰", "Selection"),
        ("side-panel", "◫", "Side Panel"),
        ("squircle-selection", "☷", "Squircle Select"),
        ("dropdown", "▾", "Dropdown"),
        ("loading", "◔", "Loading"),
        ("chrome", "▭", "Chrome"),
        ("mac-chrome", "✺", "Mac Chrome"),
        ("about", "?", "About"),
    )

    # -- pages ---------------------------------------------------------------

    def on_ready(self) -> None:
        super().on_ready()
        factories = {
            "components": self._build_components,
            "data": self._build_data,
            "forms": self._build_forms,
            "fluent": self._build_fluent,
            "logs": self._build_logs,
            "lab": self._build_theme_lab,
            "dialogs": self._build_dialogs,
            "widgets": self._build_widget_kit,
            "windows": self._build_windows_page,
            "composer": self._build_composer,
            "hover": self._build_hover_section,
            "squircle": self._build_squircle_section,
            "squircle-hover": self._build_squircle_hover_section,
            "selection": self._build_selection_section,
            "side-panel": self._build_side_panel_section,
            "squircle-selection": self._build_squircle_selection_section,
            "dropdown": self._build_dropdown_section,
            "loading": self._build_loading_section,
            "chrome": self._build_chrome_section,
            "mac-chrome": self._build_mac_chrome_section,
            "about": self._build_about,
        }
        for key, icon, tooltip in self.PAGES:
            if key == "home":
                continue  # HOME is already the main page
            self.add_rail_page(key, icon=icon, tooltip=tooltip,
                               page=factories[key], title=tooltip)
        self._log_viewer: LogViewer | None = None

    def build_drawer_body(self) -> QWidget:
        nav = SectionedNav(ui=self.ui)
        nav.add_section("Workspaces", [
            (key, title, icon) for key, icon, title in self.PAGES
        ])
        nav.navigated.connect(self._navigate)
        nav.finish()
        return nav

    def _navigate(self, key: str) -> None:
        self.show_page(key)

    # -- Home ------------------------------------------------------------------

    def build_main_page(self) -> QWidget:
        """One scrollable page stacking every component section vertically."""
        ui = self.ui
        outer = QWidget()
        outer_lay = QVBoxLayout(outer)
        outer_lay.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        lay = QVBoxLayout(body)
        m = ui.s(28)
        lay.setContentsMargins(m, m, m, m)
        lay.setSpacing(ui.s(40))

        sections = [
            (self._build_hover_section, 480),
            (self._build_squircle_hover_section, 420),
            (self._build_squircle_section, 300),
            (self._build_selection_section, 380),
            (self._build_components, 900),
            (self._build_data, 760),
            (self._build_forms, 520),
            (self._build_widget_kit, 620),
            (self._build_dialogs, 560),
            (self._build_theme_lab, 320),
            (self._build_windows_page, 560),
            (self._build_fluent, 560),
            (self._build_logs, 620),
            (self._build_composer, 720),
            (self._build_about, 260),
        ]
        for builder, min_h in sections:
            try:
                section = builder()
            except Exception:
                continue
            section.setMinimumHeight(ui.s(min_h))
            lay.addWidget(section)
        lay.addStretch(1)
        scroll.setWidget(body)
        outer_lay.addWidget(scroll)
        return outer

    # -- Components --------------------------------------------------------------

    def _build_components(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Components"))
        lay.addWidget(_caption(ui, "Material 3 and Fluent 2 families share the "
                               "same theme engine — every control restyles live."))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        grid = QVBoxLayout(body)
        grid.setSpacing(ui.s(18))

        # -- Material buttons
        card, cl = _card_shell(ui, "Material 3 · Buttons")
        flow = QHBoxLayout()
        flow.setSpacing(ui.s(10))
        flow.addWidget(MaterialButton(ui, "Filled", ButtonVariant.FILLED))
        flow.addWidget(MaterialButton(ui, "Outlined", ButtonVariant.OUTLINED))
        flow.addWidget(MaterialButton(ui, "Tonal", ButtonVariant.TONAL))
        flow.addWidget(MaterialButton(ui, "Text", ButtonVariant.TEXT))
        flow.addWidget(MaterialButton(ui, "Elevated", ButtonVariant.ELEVATED))
        flow.addStretch(1)
        cl.addLayout(flow)
        flow2 = QHBoxLayout()
        flow2.setSpacing(ui.s(10))
        flow2.addWidget(MaterialButton(ui, "Small", ButtonVariant.FILLED, ButtonSize.SMALL))
        flow2.addWidget(MaterialButton(ui, "Large", ButtonVariant.FILLED, ButtonSize.LARGE))
        disabled = MaterialButton(ui, "Disabled", ButtonVariant.FILLED)
        disabled.setEnabled(False)
        flow2.addWidget(disabled)
        flow2.addStretch(1)
        cl.addLayout(flow2)
        grid.addWidget(card)

        # -- Fluent buttons
        card, cl = _card_shell(ui, "Fluent 2 · Buttons")
        flow = QHBoxLayout()
        flow.setSpacing(ui.s(10))
        for style, label in ((ButtonStyle.PRIMARY, "Primary"), (ButtonStyle.SECONDARY, "Secondary"),
                             (ButtonStyle.OUTLINE, "Outline"), (ButtonStyle.TEXT, "Text")):
            flow.addWidget(FluentButton(ui, label, style))
        flow.addStretch(1)
        cl.addLayout(flow)
        grid.addWidget(card)

        # -- Selection controls
        card, cl = _card_shell(ui, "Selection · switches, checks, segmented")
        row = QHBoxLayout()
        row.setSpacing(ui.s(20))
        col = _vrow(MaterialSwitch("Material switch", ui), MaterialCheckbox("Material checkbox", ui), spacing=10)
        row.addLayout(col)
        col = _vrow(FluentSwitch("Fluent switch", ui), FluentCheckbox("Fluent checkbox", ui), spacing=10)
        row.addLayout(col)
        row.addStretch(1)
        cl.addLayout(row)
        seg_row = QHBoxLayout()
        seg_row.setSpacing(ui.s(16))
        segm = MaterialSegmentedControl([("Day", "day"), ("Week", "week"), ("Month", "month")], ui, "week")
        segm.valueChanged.connect(lambda v: self.set_status(f"Segmented: {v}"))
        shared_seg = SegmentedControl([("List", "list"), ("Grid", "grid")], ui, "list")
        shared_seg.valueChanged.connect(lambda v: self.set_status(f"View: {v}"))
        seg_row.addWidget(segm)
        seg_row.addWidget(shared_seg)
        seg_row.addStretch(1)
        cl.addLayout(seg_row)
        grid.addWidget(card)

        # -- Chips, badges, rings
        card, cl = _card_shell(ui, "Chips, badges & progress")
        chips = QHBoxLayout()
        chips.setSpacing(ui.s(8))
        chips.addWidget(MaterialChip(ui, "Filled", ChipVariant.FILLED))
        chips.addWidget(MaterialChip(ui, "Outlined", ChipVariant.OUTLINED, selectable=True))
        chips.addWidget(MaterialChip(ui, "Closable", ChipVariant.FILLED, closable=True))
        chips.addStretch(1)
        cl.addLayout(chips)
        tones = QHBoxLayout()
        tones.setSpacing(ui.s(8))
        for tone in BadgeTone:
            tones.addWidget(StatusBadge(tone.value.title(), ui, tone))
        tones.addStretch(1)
        cl.addLayout(tones)
        rings = QHBoxLayout()
        rings.setSpacing(ui.s(18))
        for value in (25, 60, None):
            rings.addWidget(ProgressRing(ui, value, size=40))
        rings.addWidget(MaterialProgressRing(ui, 90, size=40))
        rings.addStretch(1)
        cl.addLayout(rings)
        grid.addWidget(card)

        # -- Feedback
        card, cl = _card_shell(ui, "Feedback · info bars, hover buttons, empty state")
        cl.addWidget(MaterialInfoBar("Material info bar — action required.", ui, BadgeTone.WARNING))
        cl.addWidget(InfoBar("Shared info bar — informational message.", ui, BadgeTone.INFO))
        hb = QHBoxLayout()
        hb.setSpacing(ui.s(10))
        hb.addWidget(HoverButton("Hover me", ui=self.ui))
        hb.addWidget(HoverButton("Accent", variant="accent", ui=self.ui))
        hb.addStretch(1)
        cl.addLayout(hb)
        empty = MaterialEmptyState("Nothing here yet",
                                    "Empty states guide users when a view has no content.", ui,
                                    action_text="Create", action_callback=lambda: self.notifications.send("Demo", "Create clicked", "info"))
        empty.setMaximumHeight(ui.s(140))
        cl.addWidget(empty)
        grid.addWidget(card)

        scroll.setWidget(body)
        lay.addWidget(scroll, 1)
        return page

    # -- Data ---------------------------------------------------------------------

    def _build_data(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Data"))
        lay.addWidget(_caption(ui, "A model/view table, filter controls and a "
                               "virtualized-feeling list. Try the search and "
                               "dropdown — they are live."))

        # toolbar
        bar = QHBoxLayout()
        bar.setSpacing(ui.s(10))
        self._data_search = QLineEdit()
        self._data_search.setPlaceholderText("Filter rows…")
        self._data_search.setClearButtonEnabled(True)
        self._data_search.setFixedWidth(ui.s(220))
        self._data_search.textChanged.connect(self._filter_table)
        bar.addWidget(self._data_search)

        combo = QComboBox()
        combo.addItems(["All severities", "Info", "Warning", "Error"])
        drop = DropDown(combo, ui=ui)
        combo.currentTextChanged.connect(lambda t: self.set_status(f"Severity filter: {t}"))
        bar.addWidget(drop)

        refresh = MaterialButton(ui, "Shuffle", ButtonVariant.OUTLINED, ButtonSize.SMALL)
        refresh.clicked.connect(self._shuffle_table)
        bar.addWidget(refresh)
        export = FluentButton(ui, "Export CSV", ButtonStyle.OUTLINE)
        export.clicked.connect(self._export_table_csv)
        bar.addWidget(export)
        bar.addStretch(1)
        lay.addLayout(bar)

        # table (model/view — no per-row widgets)
        self._table = MaterialDataTable(ui)
        self._table_model = QStandardItemModel(self._table)
        self._table_model.setHorizontalHeaderLabels(["Service", "Status", "Latency", "Owner"])
        self._table.setModel(self._table_model)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.setSortingEnabled(False)
        self._populate_table()
        lay.addWidget(self._table, 2)

        # list
        card, cl = _card_shell(ui, "Activity")
        self._activity = QListWidget()
        self._activity.setFrameShape(QFrame.Shape.NoFrame)
        for i, (name, sub, tone) in enumerate([
            ("Build #4821", "Completed successfully · 3m 12s", "success"),
            ("Deploy staging", "Running · step 4 of 7", "info"),
            ("Nightly tests", "2 flaky tests detected", "warning"),
            ("Cache warmup", "Scheduled for 02:00", "muted"),
        ]):
            item = QListWidgetItem(f"●  {name}\n{sub}")
            item.setData(Qt.ItemDataRole.UserRole, tone)
            self._activity.addItem(item)
        cl.addWidget(self._activity)
        lay.addWidget(card, 1)
        return page

    _SERVICES = [
        ("api-gateway", "Healthy", "12 ms", "platform"),
        ("auth-service", "Healthy", "8 ms", "security"),
        ("billing", "Degraded", "340 ms", "payments"),
        ("search-index", "Healthy", "45 ms", "discovery"),
        ("notify-worker", "Down", "—", "comms"),
        ("ml-inference", "Healthy", "210 ms", "ai"),
        ("cdn-edge", "Healthy", "4 ms", "infra"),
        ("audit-log", "Healthy", "19 ms", "compliance"),
    ]

    def _populate_table(self) -> None:
        model = self._table_model
        model.setRowCount(len(self._SERVICES))
        for r, (svc, status, lat, owner) in enumerate(self._SERVICES):
            tone = {"Healthy": "success", "Degraded": "warning", "Down": "danger"}.get(status, "info")
            color = QColor(self.ui.colors.get(tone, self.ui.colors["text"]))
            for c, text in enumerate((svc, status, lat, owner)):
                item = QStandardItem(text)
                if c == 1:
                    item.setForeground(color)
                model.setItem(r, c, item)

    def _shuffle_table(self) -> None:
        random.shuffle(self._SERVICES)
        self._populate_table()
        self.set_status("Table shuffled")

    def _filter_table(self, text: str) -> None:
        needle = text.casefold().strip()
        model = self._table_model
        for r in range(model.rowCount()):
            row_text = " ".join(
                model.item(r, c).text() for c in range(model.columnCount())
            ).casefold()
            self._table.setRowHidden(r, bool(needle) and needle not in row_text)

    def _export_table_csv(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(self, "Export table", "services.csv", "CSV (*.csv)")
        if not path:
            return
        lines = ["Service,Status,Latency,Owner"]
        lines += [",".join(row) for row in self._SERVICES]
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines))
            self.notifications.send("Export complete", path, "success")
        except OSError as exc:
            self.notifications.send("Export failed", str(exc), "error")

    # -- Forms ---------------------------------------------------------------------

    def _build_forms(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Forms"))
        lay.addWidget(_caption(ui, "Material and Fluent fields, steppers, "
                               "dropdowns and chips — all theme-bound."))

        grid = QHBoxLayout()
        grid.setSpacing(ui.s(24))

        left = _vrow(spacing=ui.s(14))
        left.addWidget(_section_title(ui, "Material fields"))
        m_name = MaterialTextField(ui, label="Display name", placeholder="Ada Lovelace")
        left.addWidget(m_name)
        m_mail = MaterialTextField(ui, label="Email", placeholder="you@example.com",
                                   variant=TextFieldVariant.OUTLINED)
        left.addWidget(m_mail)
        m_chip_row = QHBoxLayout()
        m_chip_row.setSpacing(ui.s(8))
        for label in ("Design", "Engineering", "QA"):
            chip = MaterialChip(ui, label, ChipVariant.OUTLINED, selectable=True)
            m_chip_row.addWidget(chip)
        m_chip_row.addStretch(1)
        left.addLayout(m_chip_row)
        grid.addLayout(left, 1)

        right = _vrow(spacing=ui.s(14))
        right.addWidget(_section_title(ui, "Fluent fields & pickers"))
        right.addWidget(FluentTextField(ui, placeholder="Search the workspace…"))
        spin = QSpinBox()
        spin.setRange(1, 99)
        spin.setValue(4)
        right.addWidget(Stepper(spin, ui=ui))
        dbl = QDoubleSpinBox()
        dbl.setRange(0, 100)
        dbl.setValue(42.5)
        dbl.setSuffix(" %")
        right.addWidget(Stepper(dbl, ui=ui))
        combo = QComboBox()
        combo.addItems(["Production", "Staging", "Development"])
        combo.setCurrentText("Staging")
        right.addWidget(DropDown(combo, ui=ui))
        grid.addLayout(right, 1)

        lay.addLayout(grid)

        # live preview card
        card, cl = _card_shell(ui, "Live values")
        self._form_summary = _caption(ui, "MaterialTextField exposes text_input; "
                                           "wire it to Prefs.register() keys in a real app.")
        cl.addWidget(self._form_summary)
        m_name.text_input.textChanged.connect(
            lambda t: self._form_summary.setText(f"Name: {t or '—'}"))
        lay.addWidget(card)
        lay.addStretch(1)
        return page

    # -- Fluent ---------------------------------------------------------------------

    def _build_fluent(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Fluent 2"))
        lay.addWidget(_caption(ui, "Navigation view, command bar, depth cards "
                               "and reveal-focus interactions."))

        row = QHBoxLayout()
        row.setSpacing(ui.s(20))

        nav = FluentNavigationView(ui)
        nav.setFixedWidth(ui.s(200))
        nav.add_item("home", "Home", lambda: self.show_page("home"), icon="⌂")
        nav.add_item("components", "Components", lambda: self.show_page("components"), icon="◈")
        nav.add_item("data", "Data", lambda: self.show_page("data"), icon="▦")
        nav.add_item("forms", "Forms", lambda: self.show_page("forms"), icon="✎")
        row.addWidget(nav)

        right = _vrow(spacing=ui.s(14))
        bar = FluentCommandBar(ui)
        bar.add_action("Refresh", lambda: self.notifications.send("Demo", "Refreshed", "info"),
                       tooltip="Refresh demo data")
        bar.add_action("Notify", lambda: self.notifications.send("Demo", "Hello from the command bar", "success"))
        bar.add_stretch()
        right.addWidget(bar)

        cards = QHBoxLayout()
        cards.setSpacing(ui.s(14))
        for depth, label in ((DepthLevel.DEPTH_1, "Depth 1 — card"),
                             (DepthLevel.DEPTH_2, "Depth 2 — hover"),
                             (DepthLevel.DEPTH_3, "Depth 3 — dialog")):
            card = FluentCard(ui, depth)
            card.setFixedSize(ui.s(180), ui.s(110))
            card.add_widget(_caption(ui, label))
            cards.addWidget(card)
        right.addLayout(cards)
        right.addStretch(1)
        row.addLayout(right, 1)

        lay.addLayout(row, 1)
        return page

    # -- Logs -------------------------------------------------------------------------

    def _build_logs(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Logs"))
        lay.addWidget(_caption(ui, "Bounded model/view log viewer with severity "
                               "filter, search, pause/follow, clear and export."))

        emit = QHBoxLayout()
        emit.setSpacing(ui.s(10))
        for level, label, meth in (("INFO", "Info", "info"), ("WARNING", "Warn", "warning"),
                                   ("ERROR", "Error", "error")):
            btn = MaterialButton(ui, label, ButtonVariant.OUTLINED, ButtonSize.SMALL)
            btn.clicked.connect(lambda _c=False, lv=level, m=meth: self._emit_log(lv, m))
            emit.addWidget(btn)
        burst = FluentButton(ui, "Burst ×50", ButtonStyle.SECONDARY)
        burst.clicked.connect(self._emit_burst)
        emit.addWidget(burst)
        emit.addStretch(1)
        lay.addLayout(emit)

        self._log_viewer = LogViewer(max_entries=5000)
        self._log_viewer.install(logging.getLogger("rama.demo"), level=logging.DEBUG)
        lay.addWidget(self._log_viewer, 1)
        return page

    def _emit_log(self, level: str, method: str) -> None:
        getattr(logging.getLogger("rama.demo"), method)("Demo %s event at %s", level.lower(), self.current_page)

    def _emit_burst(self) -> None:
        log = logging.getLogger("rama.demo")
        for i in range(50):
            log.info("burst entry %02d", i)
        self.set_status("Emitted 50 log entries")


    def _build_hover_section(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Hover Surfaces"))
        lay.addWidget(_caption(ui, "hover.py port — soft rounded tint fades in on "
                               "hover, deepens on press. Theme-aware, no per-theme code."))
        for i, label in enumerate(("Recent chat", "Release notes", "Design tokens",
                                   "Nightly build", "User feedback")):
            frame = _HoverFrame(ui, radius=ui.s(10))
            row = QHBoxLayout(frame)
            row.setContentsMargins(ui.s(16), ui.s(12), ui.s(16), ui.s(12))
            lbl = QLabel(f"{label}  ·  row {i + 1}")
            lbl.setStyleSheet(f"color: {ui.colors['text']}; font-size: {ui.s(13)}px;")
            row.addWidget(lbl)
            row.addStretch(1)
            badge = QLabel("hover me")
            badge.setStyleSheet(f"color: {ui.colors['muted']}; font-size: {ui.s(11)}px;")
            row.addWidget(badge)
            frame.clicked.connect(lambda _c=False, t=label: self.set_status(f"Opened {t}"))
            lay.addWidget(frame)
        lay.addStretch(1)
        return page


    def _build_squircle_section(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Squircle Selection"))
        lay.addWidget(_caption(ui, "squircle.py — continuous-corner (iOS-style) "
                               "shapes. Click tiles to toggle selection."))
        tiles = QHBoxLayout()
        tiles.setSpacing(ui.s(14))
        for i, label in enumerate(("Alpha", "Beta", "Gamma", "Delta")):
            tile = _SquircleFrame(ui, radius=ui.s(16), selectable=True)
            tile.setFixedSize(ui.s(140), ui.s(90))
            tile.setStyleSheet(
                f"background: {ui.colors['card']}; border: 1px solid {ui.colors['border']};")
            inner = QVBoxLayout(tile)
            inner.setContentsMargins(ui.s(12), ui.s(10), ui.s(12), ui.s(10))
            inner.addWidget(_caption(ui, label))
            inner.addStretch(1)
            tile.toggled.connect(lambda on, t=label: self.set_status(
                f"{t} {'selected' if on else 'deselected'}"))
            tiles.addWidget(tile)
        tiles.addStretch(1)
        lay.addLayout(tiles)
        lay.addWidget(_caption(ui, "Accent outlines + tinted fill when selected; "
                                     "smoothing=0.6 gives the continuous corner."))
        lay.addStretch(1)
        return page

    def _build_squircle_hover_section(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Squircle Hover"))
        lay.addWidget(_caption(ui, "hover (1).py — same hover surface as before "
                               "but painted with the squircle path."))
        for i, label in enumerate(("Recent chat", "Release notes", "Design tokens",
                                   "Nightly build")):
            frame = _SquircleHoverFrame(ui, radius=ui.s(14))
            row = QHBoxLayout(frame)
            row.setContentsMargins(ui.s(16), ui.s(12), ui.s(16), ui.s(12))
            lbl = QLabel(f"{label}  ·  squircle row {i + 1}")
            lbl.setStyleSheet(f"color: {ui.colors['text']}; font-size: {ui.s(13)}px;")
            row.addWidget(lbl)
            row.addStretch(1)
            frame.clicked.connect(lambda _c=False, t=label: self.set_status(f"Opened {t}"))
            lay.addWidget(frame)
        lay.addStretch(1)
        return page


    def _build_selection_section(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Selection Panel"))
        lay.addWidget(_caption(ui, "selection_panel.py — rounded panel of "
                               "selectable rows. Up/Down + Enter/Space work."))
        panel = _SelectionPanel(ui)
        panel.setFixedWidth(ui.s(380))
        panel.set_items([
            _PanelItem("ask", "Ask permissions", "Confirm each edit", "shield_x"),
            _PanelItem("accept", "Accept edits", "Apply changes automatically"),
            _PanelItem("plan", "Plan mode", "Read-only exploration", "search"),
            _PanelItem("bypass", "Bypass permissions", "Full autonomy"),
        ], "ask")
        panel.chosen.connect(lambda v: self.set_status(f"Selection mode: {v}"))
        row = QHBoxLayout()
        row.addWidget(panel)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return page


    def _build_side_panel_section(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Retractable Side Panel"))
        lay.addWidget(_caption(ui, "side_panel.py — slides open from the right, "
                               "drag the left edge to resize."))

        row = QHBoxLayout()
        row.setSpacing(ui.s(16))
        left = _vrow(spacing=ui.s(10))
        toggle = MaterialButton(ui, "Toggle panel", ButtonVariant.FILLED)
        left.addWidget(toggle)
        for i in range(1, 6):
            item = _HoverFrame(ui, radius=ui.s(10))
            il = QHBoxLayout(item)
            il.setContentsMargins(ui.s(14), ui.s(10), ui.s(14), ui.s(10))
            lbl = QLabel(f"Content row {i} — resizes with the panel")
            lbl.setStyleSheet(f"color:{ui.colors['text']};font-size:{ui.s(12)}px;")
            il.addWidget(lbl)
            il.addStretch(1)
            left.addWidget(item)
        left.addStretch(1)
        row.addLayout(left, 1)

        panel = _RetractablePanel(ui, "Inspector", expanded=True)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setSpacing(ui.s(8))
        for name in ("Status", "Latency", "Owner", "Region", "Version"):
            row_w = QWidget()
            rl = QHBoxLayout(row_w)
            rl.setContentsMargins(0, 0, 0, 0)
            k = QLabel(name)
            k.setStyleSheet(f"color:{ui.colors['muted']};font-size:{ui.s(11)}px;")
            v = QLabel("—")
            v.setStyleSheet(f"color:{ui.colors['text']};font-size:{ui.s(12)}px;")
            rl.addWidget(k); rl.addStretch(1); rl.addWidget(v)
            bl.addWidget(row_w)
        bl.addStretch(1)
        panel.set_content(body)
        toggle.clicked.connect(panel.toggle)
        row.addWidget(panel)
        lay.addLayout(row, 1)
        return page


    def _build_squircle_selection_section(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Squircle Selection Panel"))
        lay.addWidget(_caption(ui, "selection_panel (1).py — the same selection "
                               "panel painted with squircle corners. Up/Down + Enter."))
        panel = _SelectionPanel(ui, radius=22, row_radius=13)
        panel._squircle = True
        panel.setFixedWidth(ui.s(380))
        panel.set_items([
            _PanelItem("ask", "Ask permissions", "Confirm each edit", "shield_x"),
            _PanelItem("accept", "Accept edits", "Apply changes automatically"),
            _PanelItem("plan", "Plan mode", "Read-only exploration", "search"),
            _PanelItem("bypass", "Bypass permissions", "Full autonomy"),
        ], "ask")
        panel.chosen.connect(lambda v: self.set_status(f"Squircle mode: {v}"))
        row = QHBoxLayout()
        row.addWidget(panel)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return page

    def _build_dropdown_section(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Squircle Dropdown"))
        lay.addWidget(_caption(ui, "dropdown.py — squircle trigger opening a "
                               "floating squircle option list."))
        card, cl = _card_shell(ui, "Pick a model")
        dd = _SquircleDropdown(ui, [
            _PanelItem("swe-flash-med", "SWE-2 Flash Medium", "fast · cheap"),
            _PanelItem("swe-flash-high", "SWE-2 Flash High", "balanced"),
            _PanelItem("swe-pro", "SWE-2 Pro", "deep reasoning"),
        ], "swe-flash-med")
        dd.valueChanged.connect(lambda v: self.set_status(f"Model: {v}"))
        cl.addWidget(dd)
        dd2 = _SquircleDropdown(ui, [
            _PanelItem("ask", "Ask", "confirm edits"),
            _PanelItem("accept", "Accept", "auto-apply"),
            _PanelItem("bypass", "Bypass", "full autonomy"),
        ], "ask", placeholder="Permission mode…")
        dd2.valueChanged.connect(lambda v: self.set_status(f"Mode: {v}"))
        cl.addWidget(dd2)
        lay.addWidget(card)
        lay.addStretch(1)
        return page


    def _build_loading_section(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Loading Overlay"))
        lay.addWidget(_caption(ui, "loading_overlay.py — dims a target, spins, "
                               "and blocks all input until every start() stops."))

        card, cl = _card_shell(ui, "Demo target")
        target = QWidget()
        tl = QVBoxLayout(target)
        tl.setSpacing(ui.s(10))
        for i in range(4):
            row = _HoverFrame(ui, radius=ui.s(10))
            rl = QHBoxLayout(row)
            rl.setContentsMargins(ui.s(14), ui.s(10), ui.s(14), ui.s(10))
            lbl = QLabel(f"Interactive row {i + 1} — try clicking while loading")
            lbl.setStyleSheet(f"color:{ui.colors['text']};font-size:{ui.s(12)}px;")
            rl.addWidget(lbl); rl.addStretch(1)
            row.clicked.connect(lambda _c=False, n=i: self.set_status(f"Row {n + 1} clicked"))
            tl.addWidget(row)
        target.setMinimumHeight(ui.s(220))
        target.setStyleSheet(
            f"background: {ui.colors['input']}; border: 1px solid {ui.colors['border']};"
            f" border-radius: {ui.s(10)}px;")
        cl.addWidget(target)

        btns = QHBoxLayout()
        btns.setSpacing(ui.s(10))
        start = MaterialButton(ui, "Start loading", ButtonVariant.FILLED)
        stop = MaterialButton(ui, "Stop", ButtonVariant.OUTLINED)
        overlap = MaterialButton(ui, "Start twice", ButtonVariant.TONAL)
        btns.addWidget(start); btns.addWidget(stop); btns.addWidget(overlap)
        btns.addStretch(1)
        cl.addLayout(btns)

        overlay = _LoadingOverlay(ui, target)
        start.clicked.connect(lambda: overlay.start("Loading project…"))
        stop.clicked.connect(overlay.stop)
        overlap.clicked.connect(lambda: (overlay.start("Task A"), overlay.start("Task B")))
        lay.addWidget(card, 1)
        return page


    def _build_chrome_section(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Window Chrome"))
        lay.addWidget(_caption(ui, "app_window.py — frameless top-level window "
                               "with its own title bar, OS move/resize, snapping."))
        preview = _FramelessPreview(ui)
        lay.addWidget(preview, 1)

        card, cl = _card_shell(ui, "Live switch")
        cl.addWidget(_caption(ui, "The shell supports a real frameless mode via the "
                                     "window_frame preference (custom). It applies "
                                     "on next launch."))
        row = QHBoxLayout()
        row.setSpacing(ui.s(10))
        cur = self.prefs["window_frame"]
        to_custom = MaterialButton(ui, "Switch to frameless", ButtonVariant.FILLED)
        to_native = MaterialButton(ui, "Switch to native", ButtonVariant.OUTLINED)
        to_custom.clicked.connect(lambda: self._set_window_frame("custom"))
        to_native.clicked.connect(lambda: self._set_window_frame("native"))
        row.addWidget(to_custom); row.addWidget(to_native)
        state = QLabel(f"current: {cur}")
        state.setStyleSheet(f"color:{ui.colors['muted']};font-size:{ui.s(12)}px;")
        row.addWidget(state); row.addStretch(1)
        cl.addLayout(row)
        lay.addWidget(card)
        lay.addStretch(1)
        return page

    def _set_window_frame(self, value: str) -> None:
        self.prefs.set("window_frame", value)
        self.notifications.send(
            "Window frame",
            f"Set to '{value}' — restart the app to apply.",
            "info")


    def _build_mac_chrome_section(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "macOS Window Chrome"))
        lay.addWidget(_caption(ui, "mac_window.py — traffic lights + unified title "
                               "bar, the macOS-native frameless look."))
        preview = _MacChromePreview(ui)
        lay.addWidget(preview, 1)
        preview.title_bar._lights.activated.connect(
            lambda i: self.set_status(["close", "minimize", "zoom/fullscreen"][i] + " clicked"))
        card, cl = _card_shell(ui, "Notes")
        cl.addWidget(_caption(ui, "Traffic-light colours are the fixed macOS "
                                     "system palette; the band and frame follow "
                                     "the active rama-shell theme."))
        lay.addWidget(card)
        lay.addStretch(1)
        return page

    # -- Theme Lab ------------------------------------------------------------------

    def _build_theme_lab(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Theme Lab"))
        lay.addWidget(_caption(ui, "Every registered theme as a live swatch card — "
                               "click one and the whole shell restyles instantly."))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        flow = QHBoxLayout(body)
        flow.setSpacing(ui.s(14))
        for key, theme in THEMES.items():
            card = QFrame()
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.setFixedSize(ui.s(180), ui.s(96))
            cl = QVBoxLayout(card)
            cl.setContentsMargins(ui.s(10), ui.s(10), ui.s(10), ui.s(10))
            cl.setSpacing(ui.s(6))
            swatches = QHBoxLayout()
            swatches.setSpacing(ui.s(4))
            for role in ("window", "card", "accent", "text"):
                dot = QLabel()
                dot.setFixedSize(ui.s(18), ui.s(18))
                dot.setStyleSheet(
                    f"background: {theme.colors[role]};"
                    f" border: 1px solid {theme.colors['border']}; border-radius: 9px;")
                swatches.addWidget(dot)
            swatches.addStretch(1)
            cl.addLayout(swatches)
            name = QLabel(f"{theme.name} · {theme.mode}")
            name.setStyleSheet(f"color: {theme.colors['text']}; font-size: {ui.s(11)}px;")
            cl.addWidget(name)
            cl.addStretch(1)
            card.setStyleSheet(
                f"QFrame {{ background: {theme.colors['card']};"
                f" border: 1px solid {theme.colors['border']}; border-radius: {ui.s(10)}px; }}")
            card.mousePressEvent = lambda _e, k=key: self.prefs.set("theme", k)
            flow.addWidget(card)
        flow.addStretch(1)
        scroll.setWidget(body)
        lay.addWidget(scroll, 1)
        return page

    # -- Dialogs & overlays ---------------------------------------------------------

    def _build_dialogs(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Dialogs & Overlays"))
        lay.addWidget(_caption(ui, "Themed dialogs, bottom sheet, toasts, "
                               "command palette and the font picker."))

        def opener(label, fn, variant=ButtonVariant.FILLED):
            b = MaterialButton(ui, label, variant)
            b.clicked.connect(fn)
            return b

        card, cl = _card_shell(ui, "Dialogs")
        row = QHBoxLayout()
        row.setSpacing(ui.s(10))
        row.addWidget(opener("Themed dialog", self._show_themed_dialog))
        row.addWidget(opener("Material dialog", self._show_material_dialog, ButtonVariant.OUTLINED))
        row.addWidget(opener("Fluent dialog", self._show_fluent_dialog, ButtonVariant.TONAL))
        row.addWidget(opener("Bottom sheet", self._show_bottom_sheet, ButtonVariant.ELEVATED))
        row.addStretch(1)
        cl.addLayout(row)
        lay.addWidget(card)

        card, cl = _card_shell(ui, "Notifications & commands")
        row = QHBoxLayout()
        row.setSpacing(ui.s(10))
        for sev, label in (("info", "Info"), ("success", "Success"),
                           ("warning", "Warning"), ("error", "Error")):
            b = MaterialButton(ui, label, ButtonVariant.OUTLINED, ButtonSize.SMALL)
            b.clicked.connect(lambda _c=False, v=sev: self.notifications.send(
                f"{label} notification", "This is a demo toast.", v))
            row.addWidget(b)
        row.addWidget(opener("Command palette", lambda: self.command_palette.open(),
                             ButtonVariant.FILLED))
        row.addStretch(1)
        cl.addLayout(row)
        lay.addWidget(card)

        card, cl = _card_shell(ui, "Pickers")
        row = QHBoxLayout()
        row.setSpacing(ui.s(10))
        row.addWidget(opener("Interface font…", self._pick_demo_font, ButtonVariant.OUTLINED))
        row.addWidget(opener("Choose theme color…", self._pick_demo_color, ButtonVariant.TONAL))
        row.addStretch(1)
        cl.addLayout(row)
        lay.addWidget(card)
        lay.addStretch(1)
        return page

    def _dialog_content(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(_caption(self.ui, "Dialog body content — labels, fields and "
                                          "buttons all inherit the active theme."))
        field = QLineEdit()
        field.setPlaceholderText("Type something…")
        lay.addWidget(field)
        return w

    def _show_themed_dialog(self) -> None:
        dlg = ThemedDialog("Themed Dialog", self.ui, self._dialog_content())
        dlg.exec()

    def _show_material_dialog(self) -> None:
        dlg = MaterialDialog("Material Dialog", self.ui, self._dialog_content())
        dlg.exec()

    def _show_fluent_dialog(self) -> None:
        from .design_systems import FluentDialog
        dlg = FluentDialog("Fluent Dialog", self.ui, self._dialog_content())
        dlg.exec()

    def _show_bottom_sheet(self) -> None:
        sheet = MaterialBottomSheet(self.ui)
        sheet.set_header("Bottom sheet")
        sheet.add_widget(_caption(self.ui, "A modal sheet anchored to the bottom edge."))
        sheet.add_action("Got it", sheet.dismiss)
        sheet.show_sheet(self)

    def _pick_demo_font(self) -> None:
        from .widgets.font_picker import FontPickerDialog
        choice = FontPickerDialog.choose("interface", self, initial=self.ui.font_choice,
                                         title="Interface Font")
        if choice is not None:
            self.prefs.set("ui_font_family", choice.family)
            self.prefs.set("ui_font_style", choice.style)
            self.notifications.send("Font updated", choice.label, "success")

    def _pick_demo_color(self) -> None:
        from PySide6.QtGui import QColorDialog, QColor
        color = QColorDialog.getColor(QColor(self.ui.colors["accent"]), self, "Accent")
        if color.isValid():
            self.notifications.send("Color picked", color.name(), "info")

    # -- Widget kit -----------------------------------------------------------------

    def _build_widget_kit(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Widget Kit"))
        lay.addWidget(_caption(ui, "Standard Qt controls restyled by the shell "
                               "stylesheet — tabs, sliders, trees, pickers."))

        tabs = QTabWidget()
        tabs.setDocumentMode(True)

        tab1 = QWidget()
        v = QVBoxLayout(tab1)
        v.addWidget(_caption(ui, "Sliders, progress and dials."))
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(65)
        slider.valueChanged.connect(lambda val: self.set_status(f"Slider: {val}"))
        v.addWidget(slider)
        prog = QProgressBar()
        prog.setRange(0, 100)
        prog.setValue(42)
        v.addWidget(prog)
        v.addStretch(1)
        tabs.addTab(tab1, "Feedback")

        tab2 = QWidget()
        v = QVBoxLayout(tab2)
        tree = QTreeWidget()
        tree.setHeaderLabels(["Name", "Kind"])
        for name, kind in (("src", "dir"), ("app.py", "file"), ("tests", "dir"),
                           ("test_demo.py", "file"), ("docs", "dir")):
            parent = tree.invisibleRootItem() if "/" not in name else None
            QTreeWidgetItem(parent or tree.invisibleRootItem(), [name, kind])
        v.addWidget(tree)
        tabs.addTab(tab2, "Tree")

        tab3 = QWidget()
        v = QVBoxLayout(tab3)
        group = QGroupBox("Account")
        gv = QVBoxLayout(group)
        gv.addWidget(_caption(ui, "Grouped fields inside a styled group box."))
        user = QLineEdit()
        user.setPlaceholderText("Username")
        pw = QLineEdit()
        pw.setPlaceholderText("Password")
        pw.setEchoMode(QLineEdit.EchoMode.Password)
        gv.addWidget(user)
        gv.addWidget(pw)
        v.addWidget(group)
        date = QDateEdit()
        date.setCalendarPopup(True)
        v.addWidget(date)
        v.addStretch(1)
        tabs.addTab(tab3, "Forms")

        tab4 = QWidget()
        v = QVBoxLayout(tab4)
        v.addWidget(_caption(ui, "Editable text area — long content scrolls."))
        v.addWidget(QPlainTextEdit())
        tabs.addTab(tab4, "Notes")

        lay.addWidget(tabs, 1)
        lay.addWidget(InfoBar("Tabs, trees, group boxes and editors pick up the "
                              "active theme automatically.", ui, BadgeTone.INFO))
        return page

    # -- Windows ---------------------------------------------------------------------

    def _build_windows_page(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Windows"))
        lay.addWidget(_caption(ui, "Independent shell windows with their own "
                               "context, preferences namespace and theme."))

        card, cl = _card_shell(ui, "Secondary windows")
        row = QHBoxLayout()
        row.setSpacing(ui.s(10))
        b = MaterialButton(ui, "Open inspector window", ButtonVariant.FILLED)
        b.clicked.connect(self._open_inspector)
        row.addWidget(b)
        b2 = MaterialButton(ui, "Open themed window", ButtonVariant.OUTLINED)
        b2.clicked.connect(self._open_themed_window)
        row.addWidget(b2)
        b3 = MaterialButton(ui, "Show tray icon", ButtonVariant.TONAL)
        b3.clicked.connect(lambda: self.notifications.send(
            "Tray", "Available" if self.show_tray() else "No tray on this desktop", "info"))
        row.addWidget(b3)
        row.addStretch(1)
        cl.addLayout(row)
        cl.addWidget(_caption(ui, "Each window gets its own prefs namespace "
                                     "(windows/<id>), geometry and services."))
        lay.addWidget(card)

        card, cl = _card_shell(ui, "Split panes")
        split = QSplitter(Qt.Orientation.Horizontal)
        left = QLabel("Left pane\n\nResizable via the splitter handle.")
        left.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right = QLabel("Right pane")
        right.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for w in (left, right):
            w.setStyleSheet(f"background: {ui.colors['card']}; border: 1px solid {ui.colors['border']};"
                            f" border-radius: {ui.s(8)}px; padding: {ui.s(16)}px;")
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([ui.s(300), ui.s(300)])
        cl.addWidget(split)
        lay.addWidget(card)
        lay.addStretch(1)
        return page

    def _open_inspector(self) -> None:
        win = self.create_window(memory=True, window_id="inspector")
        win.prefs.set("theme", "nord" if self.prefs["theme"] != "nord" else "dracula")
        self.notifications.send("Window opened", "Inspector (Nord theme)", "success")

    def _open_themed_window(self) -> None:
        win = self.create_window(memory=True, window_id=f"themed-{id(self) % 997}")
        win.prefs.set("theme", "rose" if self.prefs["theme"] != "rose" else "tokyo")
        self.notifications.send("Window opened", "Themed secondary window", "success")


    # -- Composer ---------------------------------------------------------------------

    def _build_composer(self) -> QWidget:
        from ._composer import (DARK, LIGHT, Composer, SlashCommand)
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "Composer"))
        lay.addWidget(_caption(ui, "Vendored composer widget: models, modes, "
                               "slash commands, attachments and changes bar."))

        transcript = QTextBrowser()
        transcript.setFrameShape(QTextBrowser.Shape.NoFrame)
        transcript.setOpenExternalLinks(False)
        lay.addWidget(transcript, 1)

        composer = Composer(tips=[
            "Tip: type / for slash commands",
            "Tip: drop files to attach them",
            "Tip: Ctrl+Enter sends"])
        composer.setMaximumWidth(ui.s(760))
        composer.set_models([
            ("swe-flash-med", "SWE-2 Flash Medium"),
            ("swe-flash-high", "SWE-2 Flash High"),
            ("swe-pro", "SWE-2 Pro")], "swe-flash-med")
        composer.set_commands([
            SlashCommand("clear", "Clear the transcript", lambda _a: transcript.clear()),
            SlashCommand("shell-theme", "Toggle shell light/dark pref",
                         lambda _a: self.prefs.set("theme",
                             "daylight" if self.ui.theme.mode == "dark" else "midnight")),
            SlashCommand("composer-theme", "Toggle composer light/dark",
                         lambda _a: composer.set_theme(
                             DARK if composer.theme().name == "light" else LIGHT)),
            SlashCommand("echo", "Echo the arguments back", self._composer_echo,
                         takes_args=True),
        ])
        composer.set_changes(2, 15, 9)
        composer.submitted.connect(
            lambda text, atts: self._composer_submit(transcript, composer, text, atts))
        composer.stopRequested.connect(lambda: self._composer_stop(transcript, composer))
        composer.modelChanged.connect(lambda m: transcript.append(
            f"<i style='color:{ui.colors['muted']}'>model → {html.escape(m)}</i>"))
        composer.modeChanged.connect(lambda m: transcript.append(
            f"<i style='color:{ui.colors['muted']}'>mode → {html.escape(m)}</i>"))

        dock = QHBoxLayout()
        dock.setContentsMargins(0, 0, 0, 0)
        dock.addStretch(1)
        dock.addWidget(composer, 1)
        dock.addStretch(1)
        lay.addLayout(dock)
        self._composer_state = {"queue": [], "pending": "", "shown": 0}
        return page

    def _composer_echo(self, args: str) -> None:
        self.set_status(f"echo: {args}")

    def _composer_note(self, transcript, msg: str) -> None:
        transcript.append(f"<i style='color:{self.ui.colors['muted']}'>{html.escape(msg)}</i>")

    def _composer_submit(self, transcript, composer, text: str, attachments) -> None:
        names = ", ".join(a.name for a in attachments)
        suffix = f" <small>[{html.escape(names)}]</small>" if names else ""
        transcript.append(f"<p><b>You</b>: {html.escape(text)}{suffix}</p>")
        state = self._composer_state
        if composer.is_busy():
            state["queue"].append(text)
            return
        self._composer_reply(transcript, composer, text)

    def _composer_reply(self, transcript, composer, text: str) -> None:
        state = self._composer_state
        state["pending"] = (f"Working on \u201c{text}\u201d \u2026 "
                            "Rama Shell demo reply — this is a stubbed "
                            "streaming response.")
        state["shown"] = 0
        transcript.append("<p><b>Assistant</b>: ")
        composer.set_busy(True)
        if not hasattr(self, "_composer_timer"):
            from PySide6.QtCore import QTimer
            self._composer_timer = QTimer(self)
            self._composer_timer.setInterval(24)
            self._composer_timer.timeout.connect(
                lambda: self._composer_tick(transcript, composer))
        self._composer_timer.start()
        self._composer_transcript, self._composer_widget = transcript, composer

    def _composer_tick(self, transcript, composer) -> None:
        state = self._composer_state
        pending = state["pending"]
        if state["shown"] < len(pending):
            transcript.moveCursor(QTextCursor.MoveOperation.End)
            transcript.insertPlainText(pending[state["shown"]:state["shown"] + 3])
            state["shown"] += 3
            return
        self._composer_timer.stop()
        composer.set_busy(False)
        if state["queue"]:
            self._composer_reply(transcript, composer, state["queue"].pop(0))

    def _composer_stop(self, transcript, composer) -> None:
        self._composer_timer.stop()
        self._composer_state["queue"].clear()
        composer.set_busy(False)
        self._composer_note(transcript, "stopped")


    # -- About ----------------------------------------------------------------------------

    def _build_about(self) -> QWidget:
        page, lay = _page()
        ui = self.ui
        lay.addWidget(_heading(ui, "About"))
        for text in (
            "rama-shell-v4 — a themed PySide6 application shell.",
            "20 built-in themes · Material 3 + Fluent 2 · scoped styling.",
            "Preferences, migrations, profiles & backups.",
            "Command palette (Ctrl+K) · notifications · plugins · tray.",
        ):
            lay.addWidget(_caption(ui, text))
        lay.addStretch(1)
        return page

    # -- settings -------------------------------------------------------------------------

    def build_settings_sections(self, settings: SettingsPage) -> None:
        settings.add_section("Demo", "Declarative fields.", fields=[
            Toggle("demo.flag", "Enable the thing", default=False),
            Number("demo.retries", "Retries", default=3, lo=0, hi=10),
            Choice("demo.mode", "Mode", default="safe", options=["fast", "safe"]),
            Text("demo.name", "Name", default="", placeholder="Your name"),
            Slider("demo.level", "Level", default=40),
        ], after="Appearance")


def main() -> int:
    """`python -m rama_shell_v4` / `rama-shell-v4`."""
    return run(Demo)
