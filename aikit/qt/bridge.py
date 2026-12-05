"""Small QObject bridge shared by optional AIKit widgets."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from .runtime import AgentController


class KitBridge(QObject):
    settings_changed = Signal()
    engine_changed = Signal(str, str)
    conversations_changed = Signal()

    def __init__(self, kit, parent: QObject | None = None):
        super().__init__(parent)
        self.kit = kit
        self._unsubscribe = kit.config.subscribe(self._config_changed)
        kit.conversations.subscribe(self.conversations_changed.emit)

    def _config_changed(self) -> None:
        self.settings_changed.emit()
        self.engine_changed.emit(*self.kit.current_engine())

    def controller(self, parent: QObject | None = None) -> AgentController:
        return AgentController(self.kit, parent)

    def close(self) -> None:
        if self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None
