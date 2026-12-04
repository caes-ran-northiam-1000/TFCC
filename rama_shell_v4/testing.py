"""Testing helpers for shells, isolated preferences and screenshot comparisons."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QWidget

from .app import make_shell
from .core.runtime import clear_current
from .shell import AppShell


class VisualRegressionError(AssertionError):
    """Raised when a rendered widget differs too much from its approved baseline."""


def make_test_shell(window_cls: type[AppShell] = AppShell, **kwargs: Any) -> AppShell:
    """Build a shell with in-memory preferences and no event loop."""
    kwargs.setdefault("app_name", "Rama Test")
    kwargs.setdefault("org", "Rama")
    return make_shell(window_cls, memory=True, **kwargs)


def settle(shell: AppShell | None = None) -> None:
    """Flush the coalesced restyle timer and pending Qt events."""
    if shell is not None:
        shell.ui.apply()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def reset_runtime() -> None:
    """Forget the compatibility lookup registry (useful between tests)."""
    clear_current()


def capture_widget(widget: QWidget, path: str | Path) -> Path:
    """Render a widget to a PNG after processing pending layout/style events."""
    app = QApplication.instance()
    if app is None:
        raise RuntimeError("A QApplication must exist before capturing a widget")
    if not widget.isVisible():
        widget.show()
    app.processEvents()
    pixmap = widget.grab()
    if pixmap.isNull():
        raise RuntimeError("Qt returned an empty widget snapshot")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not pixmap.save(str(target), "PNG"):
        raise OSError(f"Could not write screenshot to {target}")
    return target


def assert_visual_match(
    widget: QWidget,
    baseline: str | Path,
    *,
    max_diff_ratio: float = 0.002,
    channel_tolerance: int = 8,
) -> None:
    """Compare a widget snapshot to an approved PNG baseline.

    A pixel is considered different when any RGBA channel differs by more than
    ``channel_tolerance``. The assertion reports the changed-pixel ratio.
    """
    if not 0 <= max_diff_ratio <= 1:
        raise ValueError("max_diff_ratio must be between 0 and 1")
    if not 0 <= channel_tolerance <= 255:
        raise ValueError("channel_tolerance must be between 0 and 255")
    reference = QImage(str(baseline))
    if reference.isNull():
        raise FileNotFoundError(f"Visual baseline could not be loaded: {baseline}")
    current = widget.grab().toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    reference = reference.convertToFormat(QImage.Format.Format_RGBA8888)
    if current.size() != reference.size():
        raise VisualRegressionError(
            f"Screenshot dimensions changed: current={current.width()}x{current.height()}, "
            f"baseline={reference.width()}x{reference.height()}"
        )
    width, height = current.width(), current.height()
    changed = 0
    total = max(1, width * height)
    for y in range(height):
        for x in range(width):
            a, b = current.pixelColor(x, y), reference.pixelColor(x, y)
            if any(abs(xv - yv) > channel_tolerance for xv, yv in zip(
                (a.red(), a.green(), a.blue(), a.alpha()),
                (b.red(), b.green(), b.blue(), b.alpha()),
            )):
                changed += 1
    ratio = changed / total
    if ratio > max_diff_ratio:
        raise VisualRegressionError(
            f"Visual difference {ratio:.3%} exceeds allowed {max_diff_ratio:.3%} "
            f"({changed:,}/{total:,} pixels)"
        )
