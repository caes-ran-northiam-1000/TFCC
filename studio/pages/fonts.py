"""Font browser workspace page."""
from ..common import *  # noqa: F403
from ..widgets import *  # noqa: F403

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

__all__ = ["_FontsPage"]
