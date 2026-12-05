"""Focused offscreen smoke tests for the reusable Rama scrollbar component."""
import os
import pathlib
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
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

    def test_real_scroll_area_paints_and_moves_handle_during_drag(self):
        area = QScrollArea()
        area.resize(240, 300)
        area.setWidgetResizable(True)
        content = QWidget()
        content.setMinimumSize(400, 1200)
        area.setWidget(content)
        vertical, _horizontal = install_translucent_scrollbars(
            area, theme="light", thickness=9)
        area.show()
        self.app.processEvents()

        self.assertGreater(vertical.maximum(), vertical.minimum())
        self.assertGreater(vertical.pageStep(), 0)
        self.assertTrue(vertical.isVisible())
        initial_handle = vertical._handle_rect()
        self.assertGreater(initial_handle.height(), 0)
        self.assertGreater(initial_handle.width(), 0)

        initial_image = QImage(
            vertical.size(), QImage.Format.Format_ARGB32_Premultiplied)
        initial_image.fill(Qt.GlobalColor.transparent)
        vertical.render(initial_image)
        initial_center = initial_handle.center()
        initial_pixel = initial_image.pixelColor(initial_center)
        self.assertGreater(initial_pixel.alpha(), 100)

        vertical.setTracking(False)
        drag_end = QPoint(initial_center.x(), vertical.height() - 20)
        QTest.mousePress(
            vertical, Qt.MouseButton.LeftButton, pos=initial_center)
        QTest.mouseMove(vertical, drag_end, 100)
        self.app.processEvents()

        moved_handle = vertical._handle_rect()
        self.assertGreater(vertical.sliderPosition(), vertical.minimum())
        self.assertEqual(vertical.value(), vertical.minimum())
        self.assertGreater(moved_handle.top(), initial_handle.top())

        moved_image = QImage(
            vertical.size(), QImage.Format.Format_ARGB32_Premultiplied)
        moved_image.fill(Qt.GlobalColor.transparent)
        vertical.render(moved_image)
        moved_center = moved_handle.center()
        self.assertGreater(moved_image.pixelColor(moved_center).alpha(), 100)
        self.assertLess(
            moved_image.pixelColor(initial_center).alpha(),
            initial_pixel.alpha())

        QTest.mouseRelease(vertical, Qt.MouseButton.LeftButton, pos=drag_end)
        self.app.processEvents()
        self.assertGreater(vertical.value(), vertical.minimum())
        self.assertEqual(vertical.value(), vertical.sliderPosition())
        self.assertLess(content.y(), 0)
        area.close()


if __name__ == "__main__":
    unittest.main()
