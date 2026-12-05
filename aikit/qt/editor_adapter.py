"""Adapter between QTextEdit/QPlainTextEdit and the Qt-free DocumentModel protocol."""
from __future__ import annotations

from bisect import bisect_right

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit


class QtTextDocument:
    """Expose a Qt text editor as a Python-codepoint-indexed document model.

    QTextCursor positions count UTF-16 code units while Python strings count Unicode
    code points. This adapter converts between those coordinate systems so emoji and
    supplementary-plane characters do not shift AI edit ranges.
    """

    def __init__(self, editor: QTextEdit | QPlainTextEdit, title_getter=None):
        if not isinstance(editor, (QTextEdit, QPlainTextEdit)):
            raise TypeError("AIKit's built-in editor adapter supports QTextEdit and QPlainTextEdit.")
        self.editor = editor
        self.title_getter = title_getter
        self._edit_cursor: QTextCursor | None = None

    def title(self) -> str:
        if self.title_getter:
            try:
                return str(self.title_getter() or "Untitled")
            except Exception:
                pass
        return str(self.editor.property("aikit_document_title") or "Untitled")

    def text(self) -> str:
        return self.editor.toPlainText()

    @staticmethod
    def _qt_offsets(text: str) -> list[int]:
        offsets = [0]
        total = 0
        for char in text:
            total += 2 if ord(char) > 0xFFFF else 1
            offsets.append(total)
        return offsets

    def _python_to_qt(self, offset: int) -> int:
        text = self.text()
        offset = max(0, min(int(offset), len(text)))
        return self._qt_offsets(text)[offset]

    def _qt_to_python(self, offset: int) -> int:
        offsets = self._qt_offsets(self.text())
        return max(0, min(len(offsets) - 1, bisect_right(offsets, int(offset)) - 1))

    def selection(self) -> tuple[int, int] | None:
        cursor = self.editor.textCursor()
        if not cursor.hasSelection():
            return None
        return self._qt_to_python(cursor.selectionStart()), self._qt_to_python(cursor.selectionEnd())

    def caret(self) -> int:
        return self._qt_to_python(self.editor.textCursor().position())

    def set_selection(self, start: int, end: int) -> None:
        length = len(self.text())
        if not 0 <= start <= end <= length:
            raise ValueError("Selection is outside the current document.")
        cursor = QTextCursor(self.editor.document())
        cursor.setPosition(self._python_to_qt(start))
        cursor.setPosition(self._python_to_qt(end), QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)

    def begin_edit_block(self) -> None:
        self._edit_cursor = QTextCursor(self.editor.document())
        self._edit_cursor.beginEditBlock()

    def end_edit_block(self) -> None:
        if self._edit_cursor is not None:
            self._edit_cursor.endEditBlock()
            self._edit_cursor = None

    def replace_range(self, start: int, end: int, new_text: str) -> None:
        if not isinstance(new_text, str):
            raise TypeError("new_text must be a string")
        length = len(self.text())
        if not 0 <= start <= end <= length:
            raise ValueError("Text range is outside the current document.")
        cursor = self._edit_cursor or QTextCursor(self.editor.document())
        cursor.setPosition(self._python_to_qt(start))
        cursor.setPosition(self._python_to_qt(end), QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(new_text)
        self.editor.setTextCursor(cursor)

    def insert_at_caret(self, text: str) -> None:
        cursor = self.editor.textCursor()
        cursor.insertText(text)
        self.editor.setTextCursor(cursor)

    def focus(self) -> None:
        self.editor.setFocus()
