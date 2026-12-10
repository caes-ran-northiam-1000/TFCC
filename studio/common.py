"""Shared imports and base constants for TFCC Studio modules.

Built on rama_shell_v5 (window chrome, rail, settings, command palette) and the
tfcc engine (sources, pipeline, library, citations, corpus batch). The Qt-free
logic lives in tfcc/session.py.
"""

from __future__ import annotations

import math
import importlib.util
import os
import re
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtSvg import QSvgRenderer
from PySide6.QtNetwork import (
    QLocalServer, QLocalSocket, QNetworkAccessManager, QNetworkReply,
    QNetworkRequest,
)
from PySide6.QtCore import (
    QVariantAnimation,
    QEvent, QObject, QRectF, QSize, QThread, QTimer,
    Qt, QUrl, Signal,
)
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen,
    QTextCursor, QTextDocument,
    QKeySequence, QShortcut, QPixmap, QLinearGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QFrame,
    QScrollArea,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QDoubleSpinBox,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QStyledItemDelegate,
    QStyle,
    QTabWidget,
    QToolButton,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QCheckBox,
)

# rama_shell_v5 can be supplied through RAMA_SHELL_SRC or installed in the
# project's Python environment.
_RAMA_SRC = os.environ.get("RAMA_SHELL_SRC")
if _RAMA_SRC and Path(_RAMA_SRC).is_dir() and _RAMA_SRC not in sys.path:
    sys.path.insert(0, _RAMA_SRC)

from components.squircle import select as squircle_select
try:
    from components.rounded_list import (RoundedItemDelegate, SUBTITLE_ROLE,
                                         colors_for)
except Exception:  # noqa: BLE001
    RoundedItemDelegate = None
    SUBTITLE_ROLE = Qt.UserRole + 1
    def colors_for(_w):  # noqa: ANN001
        from components.rounded_list import LIGHT
        return LIGHT
from components.shared.code_block import CodeBlock
from rama_shell_v5 import register_icon
from rama_shell_v5.rama_shell_v5 import Shell as _Shell, SettingsWin as _FrameSettingsWin
from rama_shell_v5.core.prefs import Prefs as _FramePrefs
from rama_shell_v5.core import runtime as _frame_runtime
from rama_shell_v5.style.ui_style import UIStyle as _FrameUIStyle
from rama_shell_v5.settings.page import SettingsPage as _FrameSettingsPage
from RamaVRIECanvas import RamaVRIECanvas
from rama_shell_v5.widgets.nav import SectionedNav as _FrameNav
from rama_shell_v5.widgets.icons import IconButton as _FrameIconButton
from rama_shell_v5.settings.fields import (
    Button, Choice, Info, Number, PathField, Text, Toggle,
)

from tfcc import channels, citations, corpus, session
from tfcc.model import Document

from rama_shell_v5.services.command_palette import CommandPalette
from rama_shell_v5.services.actions import ActionRegistry
from rama_shell_v5.services.notifications import NotificationCenter

PAGE_LIBRARY = "library"



PROJECT_ROOT = Path(__file__).resolve().parent.parent
__all__ = [name for name in globals() if not name.startswith("__")]
