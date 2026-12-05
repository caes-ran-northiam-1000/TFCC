"""The tools the AI uses to read and edit a document (the notes editor).

Qt-free on purpose: the tools talk to a tiny `DocumentModel` interface, so the same logic is used by
the real editor adapter (aikit.qt.editor_adapter) and by the pure-Python `StringDocument` in tests.

All offsets are indices into `doc.text()` - the AI-visible plain text of the document.
"""
from __future__ import annotations

import json
import re
from typing import Callable, Protocol

from .types import ToolError, ToolSpec


class DocumentModel(Protocol):
    def title(self) -> str: ...
    def text(self) -> str: ...
    def selection(self) -> tuple[int, int] | None: ...
    def caret(self) -> int: ...
    def replace_range(self, start: int, end: int, new_text: str) -> None: ...


class StringDocument:
    """In-memory DocumentModel (tests, headless use, adapters for non-Qt editors)."""

    def __init__(self, text: str = "", title: str = "Untitled", selection: tuple[int, int] | None = None,
                 caret: int | None = None):
        self._text = text
        self._title = title
        self._selection = selection
        self._caret = len(text) if caret is None else caret

    def title(self) -> str:
        return self._title

    def text(self) -> str:
        return self._text

    def selection(self):
        return self._selection

    def caret(self) -> int:
        return self._caret

    def replace_range(self, start: int, end: int, new_text: str) -> None:
        if not 0 <= start <= end <= len(self._text):
            raise ToolError("Range is outside the document.")
        self._text = self._text[:start] + new_text + self._text[end:]
        self._selection = None
        self._caret = start + len(new_text)


# ----------------------------------------------------------------------------- matching
_CLASS = {
    "'": "['\u2018\u2019]", "\u2018": "['\u2018\u2019]", "\u2019": "['\u2018\u2019]",
    '"': '["\u201c\u201d]', "\u201c": '["\u201c\u201d]', "\u201d": '["\u201c\u201d]',
    "-": "[-\u2013\u2014]", "\u2013": "[-\u2013\u2014]", "\u2014": "[-\u2013\u2014]",
    "\u00a0": r"\s",
}


def _fuzzy_pattern(query: str, case_sensitive: bool) -> re.Pattern:
    pieces = []
    for token in re.split(r"(\s+)", query.strip()):
        if not token:
            continue
        pieces.append(r"\s+" if token.isspace() else "".join(_CLASS.get(c, re.escape(c)) for c in token))
    return re.compile("".join(pieces), 0 if case_sensitive else re.I)


def find_matches(text: str, query: str, case_sensitive: bool = True) -> list[tuple[int, int, str]]:
    """Exact matches first; if none, a whitespace/quote/dash-tolerant match."""
    if not query:
        raise ToolError("The search text is empty.")
    flags = 0 if case_sensitive else re.I
    exact = [(m.start(), m.end(), "exact") for m in re.finditer(re.escape(query), text, flags)]
    if exact or not query.strip():
        return exact
    return [(m.start(), m.end(), "fuzzy") for m in _fuzzy_pattern(query, case_sensitive).finditer(text)]


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _clip(value: str, limit: int = 160) -> str:
    value = value.replace("\n", "\u21b5")
    return value if len(value) <= limit else value[: limit - 1] + "\u2026"


def _where(text: str, start: int, end: int) -> str:
    return f"line {_line_of(text, start)}: \u201c{_clip(text[max(0, start - 30):end + 30], 110)}\u201d"


def _select(matches, occurrence, text: str, what: str = "text"):
    count = len(matches)
    if count == 0:
        raise ToolError(f"The {what} was not found. Copy it exactly from the note (use find_text or "
                        "read_document to look at the current content).")
    if occurrence is None or occurrence == "":
        if count == 1:
            return [matches[0]]
        shown = "; ".join(_where(text, s, e) for s, e, _ in matches[:6])
        raise ToolError(f"{count} matches found. Pass occurrence (1-{count}, 'first', 'last' or 'all') or include "
                        f"more surrounding text so it is unique. Matches: {shown}")
    if isinstance(occurrence, str):
        value = occurrence.strip().lower()
        if value == "all":
            return list(matches)
        if value == "first":
            return [matches[0]]
        if value == "last":
            return [matches[-1]]
        try:
            occurrence = int(value)
        except ValueError:
            raise ToolError("occurrence must be a number, 'first', 'last' or 'all'.") from None
    if isinstance(occurrence, bool) or not isinstance(occurrence, int):
        raise ToolError("occurrence must be a number, 'first', 'last' or 'all'.")
    if not 1 <= occurrence <= count:
        raise ToolError(f"occurrence {occurrence} is out of range (found {count} matches).")
    return [matches[occurrence - 1]]


# ----------------------------------------------------------------------------- tools
ConfirmFn = Callable[[str, str, str], bool]  # (title, text being removed, text being added) -> allowed

_STR = {"type": "string"}


def _schema(properties: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": properties, "required": required or []}


_OCC = {"type": "string", "description": "Which match to change: a 1-based number, 'first', 'last' or 'all'. "
                                          "Required when the text occurs more than once."}


class DocumentTools:
    """Executes AI tool calls against a DocumentModel.

    `policy`: 'never' (no confirmations) | 'destructive' (default) | 'always'.
    `confirm`: callable asked before an edit that needs approval; if it returns False the edit is skipped
    and the model is told the user declined.
    """

    def __init__(self, doc: DocumentModel, confirm: ConfirmFn | None = None, policy: str = "destructive"):
        self.doc = doc
        self.confirm = confirm
        self.policy = policy if policy in ("never", "destructive", "always") else "destructive"
        self.edits: list[dict] = []
        self._handlers = {
            "read_document": self.read_document,
            "find_text": self.find_text,
            "get_selection": self.get_selection,
            "replace_text": self.replace_text,
            "delete_text": self.delete_text,
            "insert_text": self.insert_text,
            "replace_selection": self.replace_selection,
            "delete_selection": self.delete_selection,
            "replace_document": self.replace_document,
        }

    # -- schema ----------------------------------------------------------
    def specs(self) -> list[ToolSpec]:
        return [
            ToolSpec("read_document",
                     "Read the note's current text (optionally a line range). Use it to re-check content after edits.",
                     _schema({"start_line": {"type": "integer", "description": "First line, 1-based (default 1)."},
                              "end_line": {"type": "integer", "description": "Last line, inclusive (default: end)."}})),
            ToolSpec("find_text",
                     "Find where a piece of text occurs in the note. Returns line numbers and context.",
                     _schema({"query": _STR, "case_sensitive": {"type": "boolean"},
                              "max_results": {"type": "integer"}}, ["query"])),
            ToolSpec("get_selection", "Return the text the user currently has selected in the note, if any.",
                     _schema({})),
            ToolSpec("replace_text",
                     "Replace existing text in the note with new text. old_text must match the note exactly "
                     "(whitespace and quote differences are tolerated). new_text may use Markdown.",
                     _schema({"old_text": _STR, "new_text": _STR, "occurrence": _OCC,
                              "case_sensitive": {"type": "boolean"}}, ["old_text", "new_text"])),
            ToolSpec("delete_text",
                     "Delete existing text from the note. text must match the note exactly. If the text is a whole "
                     "line, the empty line is removed too.",
                     _schema({"text": _STR, "occurrence": _OCC, "case_sensitive": {"type": "boolean"}}, ["text"])),
            ToolSpec("insert_text",
                     "Insert new text. where = 'start' | 'end' | 'cursor' | 'after' | 'before'. For 'after'/'before' "
                     "give the exact anchor text. Include newline characters yourself when you want a new paragraph.",
                     _schema({"text": _STR,
                              "where": {"type": "string", "enum": ["start", "end", "cursor", "after", "before"]},
                              "anchor": _STR, "occurrence": _OCC}, ["text", "where"])),
            ToolSpec("replace_selection", "Replace the user's current selection with new text (Markdown allowed).",
                     _schema({"new_text": _STR}, ["new_text"])),
            ToolSpec("delete_selection", "Delete the user's current selection.", _schema({})),
            ToolSpec("replace_document",
                     "Replace the ENTIRE note with new text. Destructive: use only when the user asked to rewrite "
                     "the whole note.",
                     _schema({"new_text": _STR}, ["new_text"])),
        ]

    # -- dispatch --------------------------------------------------------
    def execute(self, name: str, args: dict | None) -> str:
        handler = self._handlers.get(name)
        if handler is None:
            return json.dumps({"ok": False, "error": f"Unknown tool: {name}"})
        try:
            result = handler(**(args or {}))
        except ToolError as exc:
            result = {"ok": False, "error": str(exc)}
        except TypeError as exc:
            result = {"ok": False, "error": f"Bad arguments for {name}: {exc}"}
        except Exception as exc:  # editor-side failure: report it, never crash the run
            result = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        return json.dumps(result, ensure_ascii=False)

    # -- read tools ------------------------------------------------------
    def read_document(self, start_line: int = 1, end_line: int | None = None) -> dict:
        lines = self.doc.text().split("\n")
        start = max(1, int(start_line or 1))
        end = min(len(lines), int(end_line)) if end_line else len(lines)
        return {"ok": True, "total_lines": len(lines), "start_line": start, "end_line": end,
                "text": "\n".join(lines[start - 1:end])}

    def find_text(self, query: str, case_sensitive: bool = False, max_results: int = 20) -> dict:
        text = self.doc.text()
        matches = find_matches(text, query, bool(case_sensitive))
        shown = [{"n": i + 1, "line": _line_of(text, s), "context": _clip(text[max(0, s - 40):e + 40], 120)}
                 for i, (s, e, _m) in enumerate(matches[:max(1, int(max_results))])]
        return {"ok": True, "count": len(matches), "matches": shown}

    def get_selection(self) -> dict:
        selection = self.doc.selection()
        if not selection or selection[0] == selection[1]:
            return {"ok": True, "has_selection": False}
        text = self.doc.text()
        return {"ok": True, "has_selection": True, "text": text[selection[0]:selection[1]],
                "start_line": _line_of(text, selection[0]), "end_line": _line_of(text, selection[1])}

    # -- edit machinery --------------------------------------------------
    def _needs_confirm(self, kind: str, removed: int, count: int) -> bool:
        if self.policy == "never":
            return False
        if self.policy == "always":
            return True
        return kind in ("delete", "replace_document") or removed > 600 or (kind == "replace" and count > 5)

    def _commit(self, kind: str, ranges: list[tuple[int, int]], new_text: str, extra: dict | None = None) -> dict:
        text = self.doc.text()
        removed = "\n\u2026\n".join(text[s:e] for s, e in ranges)
        removed_chars = sum(e - s for s, e in ranges)
        if self._needs_confirm(kind, removed_chars, len(ranges)):
            if self.confirm is None:
                raise ToolError("This edit needs the user's confirmation, but no confirmation is available.")
            titles = {"delete": "Delete text?", "replace_document": "Replace the whole note?",
                      "replace": "Apply this AI edit?", "insert": "Apply this AI edit?"}
            if not self.confirm(titles.get(kind, "Apply this AI edit?"), removed[:1500], new_text[:1500]):
                raise ToolError("The user declined this edit. Nothing was changed; do not retry it unless asked.")
        begin = getattr(self.doc, "begin_edit_block", None)
        end_block = getattr(self.doc, "end_edit_block", None)
        if callable(begin):
            begin()
        try:
            for start, end in sorted(ranges, reverse=True):  # back to front keeps earlier offsets valid
                self.doc.replace_range(start, end, new_text)
        finally:
            if callable(end_block):
                end_block()
        self.edits.append({"kind": kind, "count": len(ranges), "removed": _clip(removed, 200),
                           "inserted": _clip(new_text, 200)})
        result = {"ok": True, "action": kind, "count": len(ranges), "removed_chars": removed_chars,
                  "inserted_chars": len(new_text) * len(ranges)}
        result.update(extra or {})
        return result

    # -- edit tools ------------------------------------------------------
    def replace_text(self, old_text: str, new_text: str, occurrence=None, case_sensitive: bool = True) -> dict:
        text = self.doc.text()
        chosen = _select(find_matches(text, old_text, bool(case_sensitive)), occurrence, text, "old_text")
        kind = "delete" if new_text == "" else "replace"
        return self._commit(kind, [(s, e) for s, e, _m in chosen], new_text,
                            {"match": chosen[0][2], "where": [_where(text, s, e) for s, e, _m in chosen[:3]]})

    def delete_text(self, text: str, occurrence=None, case_sensitive: bool = True) -> dict:
        doc_text = self.doc.text()
        chosen = _select(find_matches(doc_text, text, bool(case_sensitive)), occurrence, doc_text)
        ranges = []
        for start, end, _m in chosen:
            whole_line = (start == 0 or doc_text[start - 1] == "\n") and (end == len(doc_text) or doc_text[end] == "\n")
            if whole_line and end < len(doc_text):
                end += 1  # also drop the line break
            elif whole_line and start > 0:
                start -= 1
            ranges.append((start, end))
        return self._commit("delete", ranges, "",
                            {"match": chosen[0][2], "where": [_where(doc_text, s, e) for s, e, _m in chosen[:3]]})

    def insert_text(self, text: str, where: str = "end", anchor: str | None = None, occurrence=None) -> dict:
        doc_text = self.doc.text()
        if where == "end":
            pos = len(doc_text)
            if doc_text and not doc_text.endswith("\n") and not text.startswith("\n"):
                text = "\n" + text
        elif where == "start":
            pos = 0
            if doc_text and not text.endswith("\n"):
                text += "\n"
        elif where == "cursor":
            pos = max(0, min(self.doc.caret(), len(doc_text)))
        elif where in ("after", "before"):
            if not anchor:
                raise ToolError("'anchor' is required when where is 'after' or 'before'.")
            start, end, _m = _select(find_matches(doc_text, anchor, True), occurrence, doc_text, "anchor")[0]
            pos = end if where == "after" else start
        else:
            raise ToolError("where must be one of: start, end, cursor, after, before.")
        return self._commit("insert", [(pos, pos)], text, {"line": _line_of(doc_text, pos)})

    def replace_selection(self, new_text: str) -> dict:
        selection = self.doc.selection()
        if not selection or selection[0] == selection[1]:
            raise ToolError("There is no selection. Use replace_text with the exact text instead.")
        return self._commit("replace", [selection], new_text)

    def delete_selection(self) -> dict:
        selection = self.doc.selection()
        if not selection or selection[0] == selection[1]:
            raise ToolError("There is no selection. Use delete_text with the exact text instead.")
        return self._commit("delete", [selection], "")

    def replace_document(self, new_text: str) -> dict:
        return self._commit("replace_document", [(0, len(self.doc.text()))], new_text)
