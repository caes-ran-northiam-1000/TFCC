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
from PySide6.QtGui import QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTextBrowser

from RamaVRIECanvas import RamaVRIECanvas
from RamaVRIECanvas.html import TEMPLATE
from aikit import AIKit
from components.squircle.select import ThemeManager
from components.squircle.ui import SquircleButton
from aikit.qt.chat_page import (
    _ConversationDelegate, _PREVIEW_ROLE, _UNREAD_ROLE, _relative_time,
    _suggest_response_markdown_filename,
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
        second_assistant = self.kit.conversations.append(
            conv["id"], "assistant", "Second answer")
        self.page._conversation_id = conv["id"]
        messages = self.kit.conversations.load(conv["id"])["messages"]

        markdown = self.page._transcript_markdown(messages)
        self.assertNotIn("tfcc-chat-action://", markdown)
        self.assertNotIn("copy-response", markdown)
        self.page._render(messages)
        html = self.page._markdown(messages)
        self.assertNotIn("Copy markdown", html)
        self.assertNotIn("Save .md", html)
        self.assertNotIn("Regenerate", html)
        self.assertNotIn("Read Aloud", html)
        self.assertNotIn("tfcc-chat-action://", html)
        self.assertTrue(self.page.transcript._native_action_footers)
        for assistant_message in (assistant, second_assistant):
            for action in ("copy-markdown", "save-markdown",
                           "regenerate-message", "read-aloud"):
                self.assertIsInstance(
                    self.page._message_action_buttons[
                        (assistant_message["id"], action)],
                    SquircleButton)
        self.assertEqual(self.page._message_action_buttons[
            (assistant["id"], "read-aloud")].text(), "Read Aloud")
        self.assertNotIn("AI provider settings", html)

        self.page._message_action_buttons[(user["id"], "copy-prompt")].click()
        self.assertEqual(self.app.clipboard().text(), "First prompt")
        with patch.object(self.page, "_start_prompt") as start_prompt:
            self.page._message_action_buttons[
                (assistant["id"], "regenerate-message")].click()
        start_prompt.assert_called_once_with("First prompt", append_user=False)
        remaining = self.kit.conversations.load(conv["id"])["messages"]
        self.assertEqual([(m["role"], m["text"]) for m in remaining],
                         [("user", "First prompt")])

    def test_assistant_card_actions_copy_save_and_report_cancellation(self):
        conv = self.kit.conversations.create("Markdown actions")
        self.kit.conversations.append(conv["id"], "user", "Prompt")
        assistant = self.kit.conversations.append(
            conv["id"], "assistant",
            "# Markdown Response\n\n**Markdown** response")
        self.page._conversation_id = conv["id"]

        self.page._render(self.kit.conversations.load(conv["id"])["messages"])
        self.page._message_action_buttons[(assistant["id"], "copy-markdown")].click()
        self.assertEqual(
            self.app.clipboard().text(),
            "# Markdown Response\n\n**Markdown** response")
        self.assertEqual(self.page._status_label.text(),
                         "Copied response Markdown.")

        with patch("aikit.qt.chat_page.QFileDialog.getSaveFileName",
                   return_value=("", "")) as save_dialog:
            self.page._message_action_buttons[(assistant["id"], "save-markdown")].click()
        self.assertEqual(
            pathlib.Path(save_dialog.call_args.args[2]).name,
            "markdown-response.md")
        self.assertEqual(self.page._status_label.text(), "Save cancelled.")

        path = pathlib.Path(self.tmp.name) / "answer"
        with patch("aikit.qt.chat_page.QFileDialog.getSaveFileName",
                   return_value=(str(path), "")):
            self.page._message_action_buttons[(assistant["id"], "save-markdown")].click()
        self.assertEqual(path.with_suffix(".md").read_text(encoding="utf-8"),
                         "# Markdown Response\n\n**Markdown** response")
        self.assertIn("Response saved to", self.page._status_label.text())
        with patch("aikit.qt.chat_page.QFileDialog.getSaveFileName",
                   return_value=(str(path), "")), \
                patch("builtins.open", side_effect=OSError("disk full")):
            self.page._message_action_buttons[(assistant["id"], "save-markdown")].click()
        self.assertIn("Could not save response: disk full",
                      self.page._status_label.text())

    def test_response_filename_uses_heading_or_first_sentence_and_avoids_collision(self):
        response = (
            "```markdown\n# Ignore code heading\n```\n"
            "A preface before the heading.\n"
            "# Café / Project: *Plan*?\n\nDetails.")
        self.assertEqual(
            _suggest_response_markdown_filename(response),
            "café-project-plan.md")
        self.assertEqual(
            _suggest_response_markdown_filename(
                "The **first answer**: starts here. Ignore the rest."),
            "the-first-answer-starts-here.md")
        self.assertLessEqual(
            len(pathlib.Path(_suggest_response_markdown_filename(
                "# " + "Long " * 30)).stem), 64)
        with tempfile.TemporaryDirectory() as directory:
            existing = pathlib.Path(directory) / "the-first-answer-starts-here.md"
            existing.touch()
            self.assertEqual(
                _suggest_response_markdown_filename(
                    "The first answer starts here.", pathlib.Path(directory)),
                "the-first-answer-starts-here-2.md")

    def test_regenerate_truncates_target_turn_and_sets_busy_state(self):
        conv = self.kit.conversations.create("Regenerate")
        self.kit.conversations.append(conv["id"], "user", "Prompt 1")
        self.kit.conversations.append(conv["id"], "assistant", "Answer 1")
        self.kit.conversations.append(conv["id"], "user", "Prompt 2")
        assistant = self.kit.conversations.append(
            conv["id"], "assistant", "Answer 2")
        self.page._conversation_id = conv["id"]
        self.page._render(self.kit.conversations.load(conv["id"])["messages"])

        def start_prompt(prompt, *, append_user):
            self.assertEqual(prompt, "Prompt 2")
            self.assertFalse(append_user)
            self.page._on_busy(True)

        with patch.object(self.page, "_start_prompt", side_effect=start_prompt) as start:
            button = self.page._message_action_buttons[
                (assistant["id"], "regenerate-message")]
            button.click()
        start.assert_called_once()
        messages = self.kit.conversations.load(conv["id"])["messages"]
        self.assertEqual([(m["role"], m["text"]) for m in messages],
                         [("user", "Prompt 1"), ("assistant", "Answer 1"),
                          ("user", "Prompt 2")])
        self.assertTrue(self.page._busy)
        self.assertFalse(button.isEnabled())
        self.page._on_busy(False)
        self.assertFalse(self.page._busy)
        self.assertTrue(button.isEnabled())

    def test_read_aloud_uses_native_speech_helpers_and_stop_action(self):
        conv = self.kit.conversations.create("Read aloud")
        assistant = self.kit.conversations.append(
            conv["id"], "assistant", "A **spoken** answer.")
        self.page._conversation_id = conv["id"]
        received = []
        with patch("rama_shell_v5.context_panel.is_speaking",
                   side_effect=(False, False, True, False)), \
                patch("rama_shell_v5.context_panel.speak",
                      side_effect=lambda text: received.append(text)):
            self.page._render([assistant])
            self.page._message_action_buttons[
                (assistant["id"], "read-aloud")].click()
            self.assertEqual(received, ["A spoken answer."])
            self.assertEqual(self.page._status_label.text(),
                             "Reading response aloud.")
            stop_button = self.page._message_action_buttons[
                (assistant["id"], "stop-speaking")]
            self.assertEqual(stop_button.text(), "Stop")
            with patch("rama_shell_v5.context_panel.stop_speaking") as stop:
                stop_button.click()
                stop.assert_called_once()
            self.assertEqual(self.page._status_label.text(), "Speech stopped.")
            self.assertIn((assistant["id"], "read-aloud"),
                          self.page._message_action_buttons)

    def test_edit_prompt_action_truncates_after_selected_user_message(self):
        conv = self.kit.conversations.create("Edit action")
        earlier = self.kit.conversations.append(conv["id"], "user", "Keep this")
        earlier_response = self.kit.conversations.append(
            conv["id"], "assistant", "Keep answer")
        target = self.kit.conversations.append(conv["id"], "user", "Edit this")
        self.kit.conversations.append(conv["id"], "assistant", "Discard answer")
        self.page._conversation_id = conv["id"]
        self.page._edit_message(target["id"])
        self.assertTrue(self.page._edit_panel.isVisible())
        self.page._inline_editor.setPlainText("Updated prompt")
        with patch.object(self.page, "_start_prompt") as start_prompt:
            self.page._edit_save_button.click()
        start_prompt.assert_called_once_with("Updated prompt", append_user=True)
        remaining = self.kit.conversations.load(conv["id"])["messages"]
        self.assertEqual([message["id"] for message in remaining],
                         [earlier["id"], earlier_response["id"]])

    def test_chat_theme_tracks_active_squircle_theme(self):
        manager = ThemeManager.instance()
        original_mode = manager.mode
        try:
            manager.set_mode("light")
            self.app.processEvents()
            self.assertEqual(self.page._markdown_renderer.theme, "light")
            self.assertEqual(
                self.page._markdown_palette.color(QPalette.ColorRole.Text).name(),
                self.page.palette().color(QPalette.ColorRole.Text).name())
            self.assertIn(self.page.palette().color(
                QPalette.ColorRole.Highlight).name(),
                self.page._markdown_renderer.get_css(self.page._markdown_palette))
            manager.set_mode("dark")
            self.app.processEvents()
            self.assertEqual(self.page._markdown_renderer.theme, "dark")
        finally:
            manager.set_mode(original_mode)

    def test_delete_uses_inline_confirmation_and_actions(self):
        conv = self.kit.conversations.create("Delete inline")
        self.page._conversation_id = conv["id"]
        self.page.delete_conversation()
        self.assertTrue(self.page._status_bar.isVisible())
        delete = next(button for button in self.page._status_bar.findChildren(
            type(self.page._side_toggle)) if button.text() == "Delete")
        delete.click()
        self.assertIsNone(self.kit.conversations.load(conv["id"]))
        self.assertIn("deleted", self.page._status_label.text().lower())

    def test_request_error_has_inline_try_again_action(self):
        self.page._current_prompt = "Try again"
        self.page._on_failed("Provider unavailable")
        self.assertTrue(self.page._status_bar.isVisible())
        self.assertIn("Provider unavailable", self.page._status_label.text())
        try_again = next(button for button in self.page._status_bar.findChildren(
            type(self.page._side_toggle)) if button.text() == "Try again")
        with patch.object(self.page, "_start_prompt") as start_prompt:
            try_again.click()
        start_prompt.assert_called_once_with("Try again", append_user=False)

    def test_reasoning_is_collapsible_and_tools_are_compact(self):
        messages = [{
            "id": "m-reasoning", "role": "assistant", "text": "Answer",
            "reasoning": "A private reasoning summary", "total_tokens": 10,
        }]
        html = self.page._markdown(
            messages, tool_events=[
                {"name": "Search", "phase": "start", "args": {"query": "secret"}},
                {"name": "Search", "phase": "complete", "args": {"query": "secret"}},
            ])
        self.assertIn("Show reasoning", html)
        self.assertNotIn("A private reasoning summary", html)
        self.assertIn("<details class=\"tool-event\">", html)
        self.assertNotIn("secret", html)
        self.assertNotIn("🧠", html)
        self.page._handle_message_action("toggle-reasoning", "m-reasoning")
        expanded = self.page._markdown(messages)
        self.assertIn("Hide reasoning", expanded)
        self.assertIn("A private reasoning summary", expanded)

    def test_chat_motion_hooks_cover_fade_cursor_and_sidebar(self):
        html = self.page._markdown([], pending="Writing")
        self.assertIn("streaming-cursor", html)
        self.page._render([], pending="Writing")
        self.assertIn("chat-fade-in", self.page._chat_document)
        self.assertIn("chat-cursor-blink", self.page._chat_document)
        self.page._toggle_sidebar()
        self.assertIsNotNone(self.page._sidebar_animation)
        self.assertEqual(self.page._sidebar_animation.duration(), 220)
        QTest.qWait(260)
        self.assertEqual(self.page._sidebar.maximumWidth(),
                         self.page._SIDEBAR_COLLAPSED_W)

    def test_vrie_canvas_dispatches_context_action_links(self):
        canvas = RamaVRIECanvas(engine_delay_ms=60_000)
        received = []
        canvas.actionRequested.connect(
            lambda action, message_id: received.append((action, message_id)))
        for action in ("copy-prompt", "edit-prompt", "copy-markdown",
                       "save-markdown", "regenerate-message", "read-aloud",
                       "stop-speaking"):
            canvas._handle_link(QUrl(f"tfcc-chat-action://{action}/abc123"))
        self.assertEqual(
            received,
            [(action, "abc123")
             for action in ("copy-prompt", "edit-prompt", "copy-markdown",
                            "save-markdown", "regenerate-message", "read-aloud",
                            "stop-speaking")])
        canvas._handle_rich_event("read_aloud", {"id": "message-7"})
        canvas._handle_rich_event("regenerate", {"id": "message-8"})
        self.assertEqual(received[-2:],
                         [("read-aloud", "message-7"),
                          ("regenerate-message", "message-8")])
        canvas.close()

    def test_rich_viewer_assistant_card_exposes_native_read_aloud(self):
        self.assertIn('el("button","btn","Read Aloud")', TEMPLATE)
        self.assertIn('emitPy("read_aloud",{id:this.id})', TEMPLATE)
        self.assertIn(".chat-mode .msg.assistant .mactions", TEMPLATE)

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
        self.assertTrue(canvas._chat_mode)
        self.assertIn("user-message", canvas._fed_html)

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
        QTest.qWait(260)
        self.assertEqual(self.page._sidebar.maximumWidth(),
                         self.page._SIDEBAR_COLLAPSED_W)
        self.assertFalse(self.page.search_box.isVisible())
        self.page._toggle_sidebar()
        QTest.qWait(260)
        self.assertEqual(self.page._sidebar.minimumWidth(), 180)


if __name__ == "__main__":
    unittest.main()
