"""Background text-stream worker for RichPage."""
from __future__ import annotations

from PySide6.QtCore import QThread, Signal

class StreamWorker(QThread):
    """Iterates a (blocking) source of text chunks off the GUI thread."""
    chunk = Signal(str)
    failed = Signal(str)

    def __init__(self, source, parent=None):
        super().__init__(parent)
        self._source, self._stop = source, False

    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        it = None
        try:
            it = self._source() if callable(self._source) else self._source
            for piece in it:
                if self._stop:
                    break
                if piece:
                    self.chunk.emit(str(piece))
        except Exception as e:                               # surfaced inside the message
            self.failed.emit(f"{type(e).__name__}: {e}")
        finally:
            close = getattr(it, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
