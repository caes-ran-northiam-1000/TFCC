"""Entry points: make_shell(), run(), run_widget(), get_ui(), get_prefs()."""

from __future__ import annotations

import sys
import warnings
import re
from pathlib import Path
from collections.abc import Callable, Mapping
from typing import Any

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication, QWidget

from .core.prefs import Prefs
from .core.runtime import current_prefs, current_ui
from .core.themes import load_theme_directory
from .shell import AppContext, AppShell
from .style.ui_style import UIStyle


def get_ui() -> UIStyle:
    """The running app's UIStyle (available once make_shell()/run() started)."""
    ui = current_ui()
    if ui is None:
        raise RuntimeError("get_ui() called before run()/make_shell()")
    return ui


def get_prefs() -> Prefs:
    """The running app's Prefs (available once make_shell()/run() started)."""
    prefs = current_prefs()
    if prefs is None:
        raise RuntimeError("get_prefs() called before run()/make_shell()")
    return prefs


def make_shell(
    window_cls: type[AppShell] = AppShell,
    *,
    app_name: str | None = None,
    org: str | None = None,
    argv: list[str] | None = None,
    defaults: Mapping[str, Any] | None = None,
    memory: bool = False,
    path: str | None = None,
    window_id: str = "main",
    **window_kwargs: Any,
) -> AppShell:
    """Build the app + window WITHOUT showing it or entering the event loop.

    Use `memory=True` (or `path=...`) in tests so real user settings are never touched.
    """
    if not isinstance(window_id, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", window_id):
        raise ValueError("window_id must be a safe 1–64 character identifier")
    qapp = QApplication.instance() or QApplication(list(argv) if argv is not None else sys.argv[:1])
    name = app_name or window_cls.app_name
    organisation = org or window_cls.org
    qapp.setApplicationName(name)
    qapp.setOrganizationName(organisation)
    config_root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)
    if not config_root:
        config_root = str(Path.home() / ".config" / "rama-shell-v4")
    for error in load_theme_directory(str(Path(config_root) / "themes")):
        warnings.warn(f"Could not load custom theme: {error}", RuntimeWarning, stacklevel=2)

    merged = {**dict(window_cls.defaults), **dict(defaults or {})}
    namespace = None if window_id == "main" else f"windows/{window_id}"
    prefs = Prefs(organisation, name, path=path, memory=memory, defaults=merged, schema=2, namespace=namespace)
    ui = UIStyle(prefs, force_fusion=False)
    return window_cls(AppContext(prefs, ui, name, organisation, window_id=window_id), **window_kwargs)


def run(
    window_cls: type[AppShell] = AppShell,
    *,
    app_name: str | None = None,
    org: str | None = None,
    argv: list[str] | None = None,
    defaults: Mapping[str, Any] | None = None,
    memory: bool = False,
    path: str | None = None,
    window_id: str = "main",
    **window_kwargs: Any,
) -> int:
    """Create the app, apply theme/font, show the window, run the event loop.

    app_name/org/defaults fall back to the window class attributes.
    """
    window = make_shell(
        window_cls, app_name=app_name, org=org, argv=argv, defaults=defaults,
        memory=memory, path=path, window_id=window_id, **window_kwargs
    )
    window.prefs.restore_geometry(window)
    window.show()
    return QApplication.instance().exec()


def run_widget(
    factory: Callable[[AppShell], QWidget],
    *,
    app_name: str = "Rama Base",
    org: str = "Rama",
    drawer: Callable[[AppShell], QWidget] | None = None,
    **kwargs: Any,
) -> int:
    """Fast path: host an existing widget in the shell.

        run_widget(lambda shell: LegacyEditor(), app_name="Legacy Tool")
    """
    attrs: dict[str, Any] = {
        "app_name": app_name,
        "org": org,
        "build_main_page": lambda self: factory(self),
    }
    if drawer is not None:
        attrs["build_drawer_body"] = lambda self: drawer(self)
    return run(type("HostedShell", (AppShell,), attrs), **kwargs)
