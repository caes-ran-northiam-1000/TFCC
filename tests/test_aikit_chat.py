"""Focused offscreen coverage for the AIKit conversation page."""
import os
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTextBrowser

from RamaVRIECanvas import RamaVRIECanvas
from aikit import AIKit
from aikit.qt.chat_page import (
    _ConversationDelegate, _PREVIEW_ROLE, _UNREAD_ROLE, _relative_time,
)


class _CapturingTextBrowser(QTextBrowser):
    def setHtml(self, source):
        self.source_html = source
        super().setHtml(source)


class AIChatPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.kit = AIKit("Chat test", data_dir=pathlib.Path(self.tmp.name),
                         use_keyring=False)
        self.page = self.kit.chat_page()
        self.page.show()
        self.app.processEvents()

    def tearDown(self):
        self.page.close()
        self.page.deleteLater()
        self.app.processEvents()
        self.tmp.cleanup()

    def test_empty_state_and_suggestion_preserve_new_conversation(self):
        self.assertIs(self.page._content_stack.currentWidget(), self.page._empty_state)
        self.assertIn("No AI provider", self.page.provider_status.text())
        self.assertFalse(hasattr(self.page, "setup_button"))
        self.assertFalse(hasattr(self.page, "_message_action_row"))
        self.assertFalse(hasattr(self.page, "copy_prompt_button"))
        self.assertFalse(hasattr(self.page, "options_button"))
        self.assertFalse(hasattr(self.page, "_options_overlay"))
        self.assertIn("border: 0", self.page.canvas_frame.styleSheet())
        self.assertEqual(self.page.canvas_frame.contentsMargins().left(), 0)
        self.assertFalse(hasattr(self.page, "composer_status"))
        self.assertAlmostEqual(
            self.page._composer_widget.width() / self.page._composer_container.width(),
            0.7, delta=0.03)
        composer_rect = self.page._composer_widget.geometry()
        container_rect = self.page._composer_container.rect()
        self.assertAlmostEqual(composer_rect.center().x(),
                               container_rect.center().x(), delta=2)
        self.assertEqual(self.page._top_overlay.layout().count(), 2)
        grid = self.page._main_canvas_layout
        self.assertEqual(grid.count(), 3)
        self.assertEqual(grid.getItemPosition(grid.indexOf(self.page.canvas_frame))[:2],
                         (0, 0))
        self.assertEqual(grid.getItemPosition(grid.indexOf(self.page._top_overlay))[:2],
                         (0, 0))
        self.assertEqual(grid.getItemPosition(grid.indexOf(self.page._bottom_overlay))[:2],
                         (0, 0))
        canvas_rect = self.page.canvas_frame.geometry()
        self.assertEqual(canvas_rect, grid.parentWidget().rect())
        self.assertTrue(canvas_rect.contains(self.page._top_overlay.geometry().center()))
        self.assertTrue(canvas_rect.contains(self.page._bottom_overlay.geometry().center()))
        current_id = self.page._conversation_id
        self.page._suggest_prompt("Explain this simply.")
        self.assertEqual(self.page.composer.toPlainText(), "Explain this simply.")
        self.page.new_conversation()
        self.assertNotEqual(self.page._conversation_id, current_id)
        self.assertIs(self.page._content_stack.currentWidget(), self.page._empty_state)

    def test_message_actions_are_contextual_and_target_their_message(self):
        conv = self.kit.conversations.create("Actions")
        user = self.kit.conversations.append(conv["id"], "user", "First prompt")
        assistant = self.kit.conversations.append(
            conv["id"], "assistant", "First answer")
        self.kit.conversations.append(conv["id"], "user", "Second prompt")
        self.kit.conversations.append(conv["id"], "assistant", "Second answer")
        self.page._conversation_id = conv["id"]
        messages = self.kit.conversations.load(conv["id"])["messages"]

        markdown = self.page._transcript_markdown(messages)
        self.assertIn(
            f"tfcc-chat-action://copy-prompt/{user['id']}", markdown)
        self.assertIn(
            f"tfcc-chat-action://edit-prompt/{user['id']}", markdown)
        self.assertIn(
            f"tfcc-chat-action://copy-response/{assistant['id']}", markdown)
        self.assertIn(
            f"tfcc-chat-action://retry/{assistant['id']}", markdown)
        html = self.page._markdown(messages)
        self.assertIn('class="message-actions"', html)
        self.assertNotIn("AI provider settings", html)

        self.page._copy_message(user["id"], "user")
        self.assertEqual(self.app.clipboard().text(), "First prompt")
        with patch.object(self.page, "_start_prompt") as start_prompt:
            self.page._retry_message(assistant["id"])
        start_prompt.assert_called_once_with("First prompt", append_user=False)
        remaining = self.kit.conversations.load(conv["id"])["messages"]
        self.assertEqual([(m["role"], m["text"]) for m in remaining],
                         [("user", "First prompt")])

    def test_edit_prompt_action_truncates_after_selected_user_message(self):
        conv = self.kit.conversations.create("Edit action")
        earlier = self.kit.conversations.append(conv["id"], "user", "Keep this")
        earlier_response = self.kit.conversations.append(
            conv["id"], "assistant", "Keep answer")
        target = self.kit.conversations.append(conv["id"], "user", "Edit this")
        self.kit.conversations.append(conv["id"], "assistant", "Discard answer")
        self.page._conversation_id = conv["id"]
        with (
            patch("aikit.qt.chat_page.QInputDialog.getMultiLineText",
                  return_value=("Updated prompt", True)),
            patch.object(self.page, "_start_prompt") as start_prompt,
        ):
            self.page._edit_message(target["id"])
        start_prompt.assert_called_once_with("Updated prompt", append_user=True)
        remaining = self.kit.conversations.load(conv["id"])["messages"]
        self.assertEqual([message["id"] for message in remaining],
                         [earlier["id"], earlier_response["id"]])

    def test_vrie_canvas_dispatches_context_action_links(self):
        canvas = RamaVRIECanvas(engine_delay_ms=60_000)
        received = []
        canvas.actionRequested.connect(
            lambda action, message_id: received.append((action, message_id)))
        for action in ("copy-prompt", "edit-prompt", "copy-response", "retry"):
            canvas._handle_link(QUrl(f"tfcc-chat-action://{action}/abc123"))
        self.assertEqual(
            received,
            [(action, "abc123")
             for action in ("copy-prompt", "edit-prompt", "copy-response", "retry")])
        canvas.close()

    def test_vrie_receives_markdown_and_text_browser_keeps_styling(self):
        messages = [{"id": "m1", "role": "user", "text": "A **markdown** question",
                     "ts": 1_700_000_000},
                    {"id": "m2", "role": "assistant", "text": "A useful answer",
                     "ts": 1_700_000_060}]
        markdown = self.page._transcript_markdown(messages)
        self.assertIn("#### You", markdown)
        self.assertIn("**markdown**", markdown)
        self.assertNotIn("<div", markdown)
        self.page._render(messages)
        if hasattr(self.page.transcript, "markdown"):
            self.assertIn("A **markdown** question", self.page.transcript.markdown)
            self.assertNotIn("<div", self.page.transcript.markdown)

        old_transcript = self.page.transcript
        stack_layout = self.page._content_stack.layout()
        stack_index = stack_layout.indexOf(old_transcript)
        stack_layout.takeAt(stack_index)
        old_transcript.setParent(None)
        old_transcript.deleteLater()
        canvas = RamaVRIECanvas(engine_delay_ms=10)
        stack_layout.insertWidget(stack_index, canvas)
        self.page.transcript = canvas
        self.page._render(messages)
        self.assertGreaterEqual(self.page._content_stack.indexOf(canvas), 0)
        self.assertIn("A **markdown** question", canvas._fed_md)
        self.assertNotIn("<div", canvas._fed_md)

        self.page._content_stack.removeWidget(canvas)
        fallback = _CapturingTextBrowser()
        self.page.transcript = fallback
        self.page._content_stack.addWidget(fallback)
        self.page._render(messages)
        html = fallback.source_html
        self.assertIn("user-message", html)
        self.assertIn("A useful answer", html)

    def test_sidebar_preview_unread_keyboard_and_collapse(self):
        conv = self.kit.conversations.create("Background thread")
        self.kit.conversations.append(conv["id"], "user", "A useful preview")
        self.page.refresh_conversations()
        row = next(i for i in range(self.page.conversation_list.count())
                   if self.page.conversation_list.item(i).data(Qt.ItemDataRole.UserRole)
                   == conv["id"])
        item = self.page.conversation_list.item(row)
        self.assertIn("A useful preview", item.data(_PREVIEW_ROLE))
        self.assertIsInstance(self.page.conversation_list.itemDelegate(),
                              _ConversationDelegate)
        self.assertEqual(self.page.conversation_list.spacing(), 3)
        self.assertLessEqual(self.page.conversation_list.sizeHintForRow(row), 50)
        self.assertEqual(_relative_time(90, now=190), "1m ago")
        self.page._known_assistant_ids[conv["id"]] = "previous-reply"
        self.kit.conversations.append(conv["id"], "assistant", "Background reply")
        row = next(i for i in range(self.page.conversation_list.count())
                   if self.page.conversation_list.item(i).data(Qt.ItemDataRole.UserRole)
                   == conv["id"])
        item = self.page.conversation_list.item(row)
        self.assertTrue(item.data(_UNREAD_ROLE))

        self.assertGreaterEqual(self.page.conversation_list.count(), 2)
        self.page.conversation_list.setCurrentRow(0)
        next_id = self.page.conversation_list.item(1).data(Qt.ItemDataRole.UserRole)
        self.page.conversation_list.setFocus()
        QTest.keyClick(self.page.conversation_list, Qt.Key.Key_Down)
        self.assertEqual(self.page._conversation_id, next_id)

        self.page._toggle_sidebar()
        self.assertEqual(self.page._sidebar.maximumWidth(),
                         self.page._SIDEBAR_COLLAPSED_W)
        self.assertFalse(self.page.search_box.isVisible())
        self.page._toggle_sidebar()
        self.assertEqual(self.page._sidebar.minimumWidth(), 180)


if __name__ == "__main__":
    unittest.main()
