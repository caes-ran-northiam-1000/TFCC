"""Focused offscreen smoke tests for the reusable Rama scrollbar component."""
import os
import pathlib
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QScrollArea,
    QWidget,
)

from components.rama_ta_translucent_sbar import (
    RamaTranslucentScrollBar,
    install_translucent_scrollbars,
)


class TranslucentScrollBarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_theme_and_thickness_controls(self):
        vertical = RamaTranslucentScrollBar(Qt.Orientation.Vertical)
        horizontal = RamaTranslucentScrollBar(Qt.Orientation.Horizontal)

        vertical.set_theme("dark")
        self.assertTrue(vertical._is_dark_theme())
        vertical.set_theme("light")
        self.assertFalse(vertical._is_dark_theme())
        with self.assertRaises(ValueError):
            vertical.set_theme("system")

        vertical.set_thickness(2)
        horizontal.set_thickness(12)
        self.assertEqual(vertical.width(), 4)
        self.assertEqual(horizontal.height(), 12)

    def test_installs_both_orientations_on_scroll_area(self):
        area = QScrollArea()
        vertical, horizontal = install_translucent_scrollbars(
            area, theme="dark", thickness=11)

        self.assertIs(area.verticalScrollBar(), vertical)
        self.assertIs(area.horizontalScrollBar(), horizontal)
        self.assertEqual(vertical.orientation(), Qt.Orientation.Vertical)
        self.assertEqual(horizontal.orientation(), Qt.Orientation.Horizontal)
        self.assertEqual(vertical.width(), 11)
        self.assertEqual(horizontal.height(), 11)
        self.assertTrue(vertical._is_dark_theme())

        with self.assertRaises(TypeError):
            install_translucent_scrollbars(QWidget())

    def test_native_bars_remain_default_until_explicit_install(self):
        area = QScrollArea()
        vertical = area.verticalScrollBar()
        horizontal = area.horizontalScrollBar()
        self.assertNotIsInstance(vertical, RamaTranslucentScrollBar)
        self.assertNotIsInstance(horizontal, RamaTranslucentScrollBar)

        area.show()
        self.app.processEvents()
        self.assertIs(area.verticalScrollBar(), vertical)
        self.assertIs(area.horizontalScrollBar(), horizontal)
        area.close()


if __name__ == "__main__":
    unittest.main()
