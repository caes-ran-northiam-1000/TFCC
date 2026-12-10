"""Focused tests for pasting the system clipboard into the TFCC Home URL field."""
import os
import pathlib
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QByteArray, QMimeData
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from rama_shell_v5.rama_shell_v5 import Shell


class HomePasteButtonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.shell = Shell.__new__(Shell)
        QWidget.__init__(self.shell)
        self.home = self.shell._home_page()
        self.clipboard = self.app.clipboard()

    def tearDown(self):
        self.home.deleteLater()
        self.shell.deleteLater()
        self.app.processEvents()

    def test_paste_button_fills_address_field_from_text_clipboard(self):
        self.assertIsInstance(self.shell._demo_paste_btn, QPushButton)
        self.clipboard.setText("  https://example.com/article  ")

        self.shell._demo_paste_btn.click()

        self.assertEqual(self.shell._demo_src.text(),
                         "https://example.com/article")
        self.assertIn("Pasted", self.shell._demo_status_label.text())

    def test_empty_or_non_text_clipboard_shows_inline_status_without_overwriting(self):
        self.shell._demo_src.setText("https://keep.example/")
        for mime_data in (None, QMimeData()):
            if mime_data is None:
                self.clipboard.clear()
            else:
                mime_data.setData("application/octet-stream",
                                  QByteArray(b"not text"))
                self.clipboard.setMimeData(mime_data)

            self.shell._demo_paste_btn.click()

            self.assertEqual(self.shell._demo_src.text(), "https://keep.example/")
            self.assertIn("Clipboard", self.shell._demo_status_label.text())
