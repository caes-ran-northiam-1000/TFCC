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
    QTextEdit,
    QWidget,
)

from components.rama_ta_translucent_sbar import (
    RamaTranslucentScrollBar,
    enable_translucent_scrollbars,
    install_translucent_scrollbars,
    install_translucent_scrollbars_in_tree,
)


class _RejectingScrollArea(QScrollArea):
    def setVerticalScrollBar(self, scroll_bar):
        raise RuntimeError("custom scrollbar unavailable")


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

    def test_tree_and_late_shown_areas_are_installed(self):
        root = QWidget()
        layout_area = QScrollArea(root)
        installed = install_translucent_scrollbars_in_tree(root)
        self.assertEqual(installed, [layout_area])
        self.assertIsInstance(
            layout_area.verticalScrollBar(), RamaTranslucentScrollBar)
        self.assertIsInstance(
            layout_area.horizontalScrollBar(), RamaTranslucentScrollBar)

        enable_translucent_scrollbars(self.app, theme="light", thickness=7)
        late_area = QTextEdit()
        late_area.show()
        self.app.processEvents()
        self.assertIsInstance(
            late_area.verticalScrollBar(), RamaTranslucentScrollBar)
        self.assertIsInstance(
            late_area.horizontalScrollBar(), RamaTranslucentScrollBar)
        self.assertEqual(late_area.verticalScrollBar().width(), 7)
        self.assertFalse(late_area.verticalScrollBar()._is_dark_theme())
        late_area.close()

    def test_tree_keeps_native_bars_when_an_area_rejects_replacement(self):
        area = _RejectingScrollArea()
        vertical = area.verticalScrollBar()
        horizontal = area.horizontalScrollBar()

        self.assertEqual(install_translucent_scrollbars_in_tree(area), [])
        self.assertIs(area.verticalScrollBar(), vertical)
        self.assertIs(area.horizontalScrollBar(), horizontal)


if __name__ == "__main__":
    unittest.main()
