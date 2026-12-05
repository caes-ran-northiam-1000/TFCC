"""Focused tests for preserving the Viewer text selection context menu."""
import os
import pathlib
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QMenu, QTextBrowser, QWidget
from PySide6.QtWebEngineCore import QWebEngineSettings

from context_panel import install_app_context, install_text_context
from rama_shell_v5.context_panel import (
    install_app_context as install_shell_app_context,
    install_text_context as install_shell_text_context,
)


class ViewerContextMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_flagged_viewer_uses_native_context_menu_policy(self):
        from studio import _OutputViewer

        viewer = QTextBrowser()
        _OutputViewer._install_viewer_context(None, viewer)

        self.assertIsNone(install_text_context(viewer))
        self.assertIsNone(install_shell_text_context(viewer))
        self.assertEqual(
            viewer.contextMenuPolicy(), Qt.ContextMenuPolicy.DefaultContextMenu)
        self.assertFalse(viewer.property("_cp_installed"))

    def test_existing_context_filters_yield_native_menu_for_flagged_viewer(self):
        for install_context in (install_text_context, install_shell_text_context):
            with self.subTest(installer=install_context.__module__):
                viewer = QTextBrowser()
                context_filter = install_context(viewer)
                self.assertEqual(
                    viewer.contextMenuPolicy(), Qt.ContextMenuPolicy.NoContextMenu)

                viewer.setProperty("_preserve_native_context_menu", True)
                event = QContextMenuEvent(
                    QContextMenuEvent.Reason.Mouse, QPoint(8, 8), QPoint(8, 8))
                self.assertFalse(context_filter.eventFilter(viewer, event))
                self.assertEqual(
                    viewer.contextMenuPolicy(), Qt.ContextMenuPolicy.DefaultContextMenu)

    def test_app_context_filters_skip_flagged_viewer_fallbacks(self):
        for install_context in (install_app_context, install_shell_app_context):
            with self.subTest(installer=install_context.__module__):
                root = QWidget()
                install_context(root)
                viewer = QTextBrowser()
                viewer.setProperty("_preserve_native_context_menu", True)
                viewer.setParent(root)
                self.app.processEvents()

                self.assertFalse(viewer.property("_cp_installed"))
                self.assertEqual(
                    viewer.contextMenuPolicy(), Qt.ContextMenuPolicy.DefaultContextMenu)

    def test_webengine_viewer_uses_native_context_menu_policy(self):
        from studio import _OutputViewer
        from rich_workspace import RichPage

        viewer = RichPage()

        _OutputViewer._install_viewer_context(None, viewer)

        self.assertEqual(
            viewer.contextMenuPolicy(), Qt.ContextMenuPolicy.DefaultContextMenu)
        self.assertTrue(viewer.settings().testAttribute(
            QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard))
        self.assertIsNotNone(viewer._bridge)
        self.assertTrue(viewer.property("_viewer_native_text_services"))

    def test_webengine_viewer_context_menu_always_has_copy_and_select_all(self):
        from studio import _OutputViewer
        from rich_workspace import RichPage

        viewer = RichPage()
        _OutputViewer._install_viewer_context(None, viewer)

        menu = viewer._create_viewer_context_menu()
        labels = {action.text().split("\t", 1)[0].replace("&", "").strip().casefold()
                  for action in menu.actions() if not action.isSeparator()}

        self.assertIn("copy", labels)
        self.assertIn("select all", labels)

        shown_at = []

        class FakeMenu:
            def exec(self, position):
                shown_at.append(position)

        viewer._create_viewer_context_menu = lambda: FakeMenu()
        event = QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, QPoint(8, 8), QPoint(8, 8))
        viewer.contextMenuEvent(event)
        self.assertEqual(shown_at, [event.globalPos()])

    def test_text_browser_standard_menu_has_copy_and_select_all_enabled_as_expected(self):
        viewer = QTextBrowser()
        viewer.setPlainText("Viewer text")

        menu = viewer.createStandardContextMenu()
        actions = {action.text().split("\t", 1)[0].replace("&", "").strip().casefold(): action
                   for action in menu.actions() if not action.isSeparator()}
        self.assertIn("copy", actions)
        self.assertIn("select all", actions)
        self.assertFalse(actions["copy"].isEnabled())
        self.assertTrue(actions["select all"].isEnabled())

        viewer.selectAll()
        menu = viewer.createStandardContextMenu()
        actions = {action.text().split("\t", 1)[0].replace("&", "").strip().casefold(): action
                   for action in menu.actions() if not action.isSeparator()}
        self.assertTrue(actions["copy"].isEnabled())

    def test_selected_webengine_text_keeps_standard_actions_and_adds_text_services(self):
        from rich_workspace import _add_viewer_selection_actions

        menu = QMenu()
        menu.addAction("Copy")
        services = _add_viewer_selection_actions(menu, "selected text")

        labels = [action.text() for action in menu.actions()]
        self.assertIn("Copy", labels)
        self.assertIn("Look Up", labels)
        self.assertIn("Read Aloud", labels)
        self.assertIsNotNone(services)
        self.assertTrue(any(action.text() == "Services" for action in menu.actions()))
        self.assertEqual(
            [action.text() for action in services.actions()],
            ["Search the web", "Translate…"],
        )


if __name__ == "__main__":
    unittest.main()
