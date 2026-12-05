"""Embeddable AI composer for QTextEdit and QPlainTextEdit notes editors."""
from __future__ import annotations

import hashlib

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from ..core.doc_tools import DocumentTools
from ..core.prompts import build_note_system
from ..core.tools import CompositeToolSet
from .editor_adapter import QtTextDocument
from .runtime import AgentController


class EditorAIPanel(QWidget):
    """A composer that writes prompts and replies into its attached text editor."""

    def __init__(self, kit, editor, title_getter=None, parent=None, document_id_getter=None):
        super().__init__(parent)
        self.kit = kit
        self.adapter = QtTextDocument(editor, title_getter)
        self.document_id_getter = document_id_getter
        self.controller = AgentController(kit, self)
        self._prompt = ""
        self._prompt_block = ""
        self._response = ""
        self._active_provider_id = ""
        self._active_model = ""
        self._prompt_insert_pos = None
        self._prompt_insert_length = 0
        self._conversation_id = self._make_conversation_id()
        self._busy = False

        self.setObjectName("AIKitEditorPanel")
        self.setMinimumHeight(112)
        self.setMaximumHeight(260)
        self.setStyleSheet("""
            QWidget#AIKitEditorPanel { background: transparent; border: none; }
            QLabel#AIKitStatus { color: palette(mid); }
        """)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 8, 10, 8)
        outer.setSpacing(6)
        self.status = QLabel("")
        self.status.setObjectName("AIKitStatus")
        self.status.hide()

        try:
            from rama_shell_v5._composer import Composer
            self._composer_shell = Composer(
                placeholder="Ask AI to write, explain, reorganize or edit this note…",
                tips=["Type / for commands"])
            self._composer_shell.submitted.connect(lambda text, _att: self.send())
            self.composer = self._composer_shell.prompt
            outer.addWidget(self._composer_shell)
        except Exception:
            self.composer = QPlainTextEdit()
            self.composer.setPlaceholderText("Ask AI to write, explain, reorganize or edit this note…")
            self.composer.setMaximumBlockCount(80)
            self.composer.setFixedHeight(78)
            outer.addWidget(self.composer)

        # Composer's own send/stop handle everything — no extra buttons
        shell = getattr(self, "_composer_shell", None)
        if shell is not None:
            shell.stopRequested.connect(self.controller.cancel)
        self.controller.text_delta.connect(self._on_delta)
        self.controller.run_finished.connect(self._on_finished)
        self.controller.run_failed.connect(self._on_failed)
        self.controller.busy_changed.connect(self._on_busy)

    def _make_conversation_id(self) -> str:
        try:
            identity = str(self.document_id_getter()) if self.document_id_getter else self.adapter.title()
        except Exception:
            identity = self.adapter.title()
        digest = hashlib.sha256((self.kit.app_name + ":" + identity).encode("utf-8")).hexdigest()[:18]
        return "note_" + digest

    def _open_settings(self) -> None:
        dialog = self.kit.settings_dialog(self)
        dialog.exec()

    def _confirm_edit(self, title: str, removed: str, added: str) -> bool:
        removed_view = removed[:900] + ("…" if len(removed) > 900 else "")
        added_view = added[:900] + ("…" if len(added) > 900 else "")
        details = ""
        if removed_view:
            details += f"\n\nText being removed:\n{removed_view}"
        if added_view:
            details += f"\n\nReplacement text:\n{added_view}"
        answer = QMessageBox.question(
            self, title, "The AI wants to make this document change." + details,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _insert_prompt(self, prompt: str) -> None:
        settings = self.kit.config.get("editor", {})
        self._prompt_block = ""
        self._prompt_insert_pos = None
        self._prompt_insert_length = 0
        if not settings.get("append_prompt", True):
            return
        label = settings.get("prompt_label", "**You**")
        entry = f"{label}\n{prompt}\n"
        self._prompt_block = entry.strip() if settings.get("append_prompt", True) else ""
        if not settings.get("append_prompt", True):
            self._prompt_insert_pos = None
            self._prompt_insert_length = 0
            return
        current = self.adapter.text()
        insert_at = settings.get("insert_at", "end")
        if insert_at == "cursor":
            pos = self.adapter.caret()
            before = current[:pos]
            prefix = "\n\n" if before and not before.endswith("\n\n") else ""
            inserted = prefix + entry + "\n"
        else:
            pos = len(current)
            suffix = "\n\n" if current and not current.endswith("\n\n") else ""
            inserted = suffix + entry + "\n"
        self._prompt_insert_pos = pos
        self._prompt_insert_length = len(inserted)
        self.adapter.replace_range(pos, pos, inserted)

    def _ensure_prompt_in_note(self) -> None:
        if not self._prompt_block:
            return
        current = self.adapter.text()
        if self._prompt_block not in current:
            prefix = "\n\n" if current and not current.endswith("\n\n") else ""
            self.adapter.replace_range(len(current), len(current), prefix + self._prompt_block + "\n")

    def _insert_reply(self, reply: str) -> None:
        settings = self.kit.config.get("editor", {})
        if not settings.get("append_reply", True) or not reply.strip():
            return
        label = settings.get("reply_label", "**AI**")
        current = self.adapter.text()
        position = current.rfind(self._prompt_block) + len(self._prompt_block) if self._prompt_block else len(current)
        if position <= 0:
            position = len(current)
        suffix = current[position:]
        prefix = "" if suffix.startswith("\n") else ("\n\n" if position else "")
        self.adapter.replace_range(position, position, f"{prefix}{label}\n{reply.strip()}")

    def send(self) -> None:
        if self._busy:
            return
        prompt = self.composer.toPlainText().strip()
        if not prompt:
            return
        current_conversation_id = self._make_conversation_id()
        if current_conversation_id != self._conversation_id:
            self._conversation_id = current_conversation_id
        provider_id, model = self.kit.current_engine()
        if not provider_id:
            self.status.setText("Configure a provider in Settings first")
            return
        self._prompt = prompt
        self._response = ""
        self._active_provider_id, self._active_model = provider_id, model
        note_before_prompt = self.adapter.text()
        selected_before_prompt = self.adapter.selection()
        selected_text = (note_before_prompt[selected_before_prompt[0]:selected_before_prompt[1]]
                         if selected_before_prompt else "")
        self.composer.clear()
        self._insert_prompt(prompt)
        if selected_before_prompt:
            start, end = selected_before_prompt
            if self._prompt_insert_pos is not None and self._prompt_insert_pos <= start:
                start += self._prompt_insert_length
                end += self._prompt_insert_length
            elif self._prompt_insert_pos is not None and self._prompt_insert_pos < end:
                end += self._prompt_insert_length
            self.adapter.set_selection(start, end)

        editor_cfg = self.kit.config.get("editor", {})
        tools = DocumentTools(
            self.adapter,
            confirm=self._confirm_edit,
            policy=editor_cfg.get("confirm", "destructive"),
        )
        toolset = CompositeToolSet(tools, self.kit.tools)
        note_text = self.adapter.text()
        system = build_note_system(
            self.kit.config.get("style", ""),
            self.kit.config.get("edit_scope", "light"),
            self.kit.app_name,
            self.adapter.title(),
            note_text,
            selected_text,
            int(editor_cfg.get("context_chars", 120000)),
        )
        history = self.kit.conversations.history_for_model(self._conversation_id, limit=24)
        self.kit.conversations.append(self._conversation_id, "user", prompt, context="notes")
        self._active_toolset = toolset
        self._document_tools = tools
        self.controller.start(provider_id, model, system, history, prompt, toolset)

    def _on_delta(self, delta: str) -> None:
        self._response += delta
        self.status.setText("AI is working…")

    def _on_busy(self, busy: bool) -> None:
        self._busy = busy
        getattr(self, "send_button", None) and self.send_button.setEnabled(not busy)
        getattr(self, "stop_button", None) and self.stop_button.setEnabled(busy)
        if busy:
            self.status.setText("Working in this note…")

    def _on_finished(self, result) -> None:
        if result.text:
            self._ensure_prompt_in_note()
            self._insert_reply(result.text)
            self.kit.conversations.append(self._conversation_id, "assistant", result.text,
                                          provider=self._active_provider_id, model=self._active_model, context="notes")
            self.status.setText("Changes and response added to the note")
        elif result.cancelled:
            self.status.setText("Stopped")
        else:
            self.status.setText("Finished")
        if result.cancelled and self._response:
            self.status.setText("Stopped — partial response not inserted")
        self._response = ""
        self.adapter.focus()

    def _on_failed(self, message: str) -> None:
        self.status.setText("AI request failed")
        QMessageBox.warning(self, "AI request failed", message)
