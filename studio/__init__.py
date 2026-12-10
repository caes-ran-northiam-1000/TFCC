"""TFCC Studio desktop application package."""
from .common import *  # noqa: F403
from .widgets import *  # noqa: F403
from .workers import *  # noqa: F403
from .pages import *  # noqa: F403
from .window import StudioWindow
from .app import main

__all__ = [name for name in globals() if not name.startswith("__")]
