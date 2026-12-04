"""Qt translation helpers."""
from __future__ import annotations
from PySide6.QtCore import QCoreApplication

def tr(message: str, context: str = "RamaShell") -> str:
    """Translate a user-facing string through Qt's installed translators."""
    return QCoreApplication.translate(context, message)
