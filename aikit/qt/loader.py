"""Animated busy indicator — ports TFCC Studio's fetch loader.

Plays an SVG (spin + pulse driven by Qt, since QtSvg can't run SMIL) and
falls back to a drawn arc spinner when no SVG is available, so the widget
works in apps that don't ship the asset.
"""
from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

try:
    from PySide6.QtSvg import QSvgRenderer
except Exception:  # noqa: BLE001 — QtSvg is optional; arc fallback covers it
    QSvgRenderer = None


def _default_svg() -> str:
    """Locate assets/loading.svg — TFCC vendors it next to the aikit package."""
    here = Path(__file__).resolve()
    for base in here.parents:
        cand = base / "assets" / "loading.svg"
        if cand.exists():
            return str(cand)
    return ""


class SvgLoader(QWidget):
    """Spinning+pulsing loader, hidden until start() is called."""

    def __init__(self, path: str | None = None, size: int = 28, parent=None):
        super().__init__(parent)
        self._path = _default_svg() if path is None else path
        self._renderer = (QSvgRenderer(self._path)
                          if self._path and QSvgRenderer is not None else None)
        if self._renderer is not None and not self._renderer.isValid():
            self._renderer = None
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
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = float(min(self.width(), self.height()))
        p.translate(self.width() / 2.0, self.height() / 2.0)
        p.rotate(self._angle)
        if self._renderer is not None:
            p.scale(1.0 + 0.06 * math.sin(self._t / 8.0),
                    1.0 + 0.06 * math.sin(self._t / 8.0))
            p.translate(-side / 2.0, -side / 2.0)
            self._renderer.render(p, QRectF(0, 0, side, side))
        else:
            pen = QPen(QColor(128, 128, 128))
            pen.setWidthF(max(2.0, side * 0.09))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            r = side * 0.34
            p.drawArc(QRectF(-r, -r, 2 * r, 2 * r), 0, 270 * 16)
        p.end()
