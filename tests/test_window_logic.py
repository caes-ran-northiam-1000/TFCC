"""Window-level note and citation logic, run against the real app source.

The Qt window cannot be imported without PySide6. This test takes the real
method source from transcript_cleaner.py, runs it against a fake window with
real HistoryStore and tfcc_core behaviour, and checks what gets saved.
"""
import ast
import pathlib
import tempfile
import types
import unittest
from types import SimpleNamespace

try:
    from tests import _path
except ImportError:
    import _path  # noqa: F401
import tfcc_core as core

APP = pathlib.Path(_path.ROOT, "_archive", "legacy", "transcript_cleaner.py")
METHODS = ["_input_matches_current", "_update_history_note", "_record_history",
           "_clean", "_fetch"]


def _bind_methods(win):
    text = APP.read_text(encoding="utf-8")
    tree = ast.parse(text)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "TranscriptCleaner")
    chunks = []
    for f in cls.body:
        if isinstance(f, ast.FunctionDef) and f.name in METHODS:
            chunks.append(ast.get_source_segment(text, f))
    body = "class _Bound:\n" + "\n\n".join(
        "\n".join("    " + line if line else "" for line in c.splitlines()) for c in chunks)
    ns = dict(vars(core))
    ns["QDialog"] = SimpleNamespace(DialogCode=SimpleNamespace(Accepted="ACCEPTED"))
    ns["_FetchDialog"] = win.fake_dialog_factory
    exec(compile(body, str(APP), "exec"), ns)
    for name in METHODS:
        setattr(win, name, types.MethodType(ns["_Bound"].__dict__[name], win))


class Box:
    def __init__(self, text=""):
        self.text = text
    def toPlainText(self):
        return self.text
    def setPlainText(self, text):
        self.text = text
    def clear(self):
        self.text = ""


class FakeDialog:
    def __init__(self, result):
        self._result = result
        self.result_text = result["text"]
        self.page_url = result["url"]
        self.page_title = result["title"]
        self.page_meta = result["meta"]
    def exec(self):
        return "ACCEPTED" if self._result.get("accepted", True) else "REJECTED"
    def deleteLater(self):
        self.deleted = True


class FakeWindow:
    def __init__(self, store, fetch_result=None):
        self.store = store
        self.input_edit = Box()
        self.output_edit = Box()
        self.markdown_cb = SimpleNamespace(isChecked=lambda: self.md)
        self.chapters_cb = SimpleNamespace(isChecked=lambda: self.chapters)
        self.md = True
        self.chapters = True
        self._current_note = None
        self._current_citation = ""
        self._last_video_title = ""
        self._fetch_result = fetch_result
        self.status = ""
        self._output_raw = ""
        self.set_status = lambda msg, *a: setattr(self, "status", msg)
        self._refresh_notes = lambda: None
        self._refresh_folders = lambda: None

        def _set_output(text, markdown=None):
            self._output_raw = text
            self.output_edit.text = text
        self._set_output = _set_output

    def fake_dialog_factory(self, _shell):
        return FakeDialog(self._fetch_result)


def make_window(fetch_result=None):
    store = core.HistoryStore(pathlib.Path(tempfile.mkdtemp()) / "h.json")
    win = FakeWindow(store, fetch_result)
    _bind_methods(win)
    return win


def open_note(win, note):
    win._current_note = ("Inbox", note["id"])
    win._current_citation = note.get("citation", "")
    win._last_video_title = note.get("title", "")
    win.input_edit.setPlainText(note["original"])
    win.output_edit.setPlainText(note["polished"])


SPEECH = " ".join(["the quick brown fox jumps over the lazy dog"] * 3)


class OpenedNoteSafety(unittest.TestCase):
    def setUp(self):
        self.win = make_window()
        self.note = self.win.store.add_note("Inbox", "original A", "polished A")
        open_note(self.win, self.note)

    def notes(self):
        return self.win.store.notes("Inbox")

    def test_unchanged_input_updates_opened_note(self):
        self.win._clean()
        self.assertEqual(len(self.notes()), 1)
        self.assertIn("original A".split()[0], self.notes()[0]["polished"].lower())

    def test_new_text_after_opening_creates_new_note(self):
        self.win.input_edit.setPlainText("brand new transcript here")
        self.win._clean()
        self.assertEqual(len(self.notes()), 2)
        old = next(n for n in self.notes() if n["id"] == self.note["id"])
        self.assertEqual(old["polished"], "polished A")
        self.assertEqual(old["original"], "original A")
        new = next(n for n in self.notes() if n["id"] != self.note["id"])
        self.assertIn("brand new transcript here", new["polished"].lower())

    def test_clean_without_open_note_saves_result(self):
        self.win._current_note = None
        self.win.input_edit.setPlainText("fresh paste")
        self.win._clean()
        self.assertEqual(len(self.notes()), 2)

    def test_format_toggle_does_not_create_note(self):
        self.win._current_note = None
        self.win.input_edit.setPlainText("fresh paste")
        self.win._clean(record=False)
        self.assertEqual(len(self.notes()), 1)

    def test_stale_citation_not_appended_to_pasted_text(self):
        self.win._current_citation = "**Citation** stale"
        self.win._current_note = None
        self.win.input_edit.setPlainText("unrelated paste")
        self.win._clean(record=False)
        self.assertNotIn("stale", self.win.output_edit.toPlainText())


class FetchFlow(unittest.TestCase):
    def fetched(self, text=SPEECH, segments=None):
        meta = {"title": "Harald Hardrada", "author": "History", "publish_date": "",
                "transcript_type": "Auto-generated", "language": "en",
                "url": "https://youtu.be/dQw4w9WgXcQ",
                "segments": segments or [{"text": t, "start": float(i * 2), "duration": 2.0}
                                         for i, t in enumerate(text.split(" "))]}
        return {"text": text, "url": meta["url"], "title": "Harald Hardrada", "meta": meta}

    def test_fetch_saves_exactly_one_note_with_citation(self):
        win = make_window(self.fetched())
        win._fetch()
        notes = win.store.notes("Inbox")
        self.assertEqual(len(notes), 1)
        self.assertIn("**Citation**", notes[0]["citation"])
        self.assertIn("Citation", notes[0]["polished"])
        self.assertEqual(win._current_note, ("Inbox", notes[0]["id"]))

    def test_plain_output_has_no_markdown_citation(self):
        win = make_window(self.fetched())
        win.md = False
        win._fetch()
        out = win.output_edit.toPlainText()
        self.assertNotIn("**", out)
        self.assertIn("Source: Harald Hardrada", out)

    def test_toggle_after_fetch_does_not_duplicate_citation(self):
        win = make_window(self.fetched())
        win._fetch()
        win.md = False
        win._clean(record=False)
        win.md = True
        win._clean(record=False)
        win.md = False
        win._clean(record=False)
        out = win.output_edit.toPlainText()
        self.assertEqual(out.count("Source: Harald Hardrada"), 1)
        self.assertEqual(len(win.store.notes("Inbox")), 1)
        saved = win.store.notes("Inbox")[0]["polished"]
        self.assertEqual(saved.count("Source: Harald Hardrada"), 1)

    def test_cancelled_fetch_changes_nothing(self):
        win = make_window({"text": "", "url": "", "title": "", "meta": {},
                           "accepted": False})
        win._fetch()
        self.assertEqual(win.store.notes("Inbox"), [])
        self.assertEqual(win.output_edit.toPlainText(), "")

    def test_fetched_segments_break_paragraphs_at_pauses(self):
        words = " ".join(["word"] * 16)  # 16 words per caption line
        lines = [words, words]
        segs = [{"text": lines[0], "start": 0.0, "duration": 2.0},
                {"text": lines[1], "start": 20.0, "duration": 2.0}]  # 16s pause
        win = make_window(self.fetched(text="\n".join(lines), segments=segs))
        win._fetch()
        self.assertIn("\n\n", win.output_edit.toPlainText())

    def test_chapters_toggle_respected(self):
        text = "Chapter 1: Stamford Bridge\nSome spoken words here."
        win = make_window(self.fetched(text=text))
        win.chapters = False
        win._fetch()
        self.assertNotIn("Chapter 1", win.output_edit.toPlainText())


if __name__ == "__main__":
    unittest.main(verbosity=2)
