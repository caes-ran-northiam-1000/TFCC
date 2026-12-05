"""Offscreen smoke tests for studio.py (TFCC Studio GUI).

Run with QT_QPA_PLATFORM=offscreen so no display is needed. These exercise the
window, pages, library round-trip, notes panel and squircle widgets without
network access.
"""
import os
import pathlib
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent))
sys.path.insert(0, str(_HERE))

from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QAbstractScrollArea,
    QScrollArea,
)

import _path  # noqa: E402,F401
import studio  # noqa: E402
from components.rama_ta_translucent_sbar import (  # noqa: E402
    RamaTranslucentScrollBar,
)

from tfcc import session  # noqa: E402


def _app():
    app = QApplication.instance() or QApplication([])
    return app


class StudioShell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _app()

    def setUp(self):
        self.win = studio.StudioWindow(memory=True)
        self.win.show()
        tmp = pathlib.Path(tempfile.mkdtemp()) / "lib.db"
        self.win.prefs.set("tfcc.library_path", str(tmp))
        self.win._reload_library()

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()

    def test_pages_and_actions_registered(self):
        pages = {k for k in self.win._pages}
        self.assertIn("main", pages)
        ids = {i.id for i in self.win.actions.all()}
        self.assertIn("studio.fetch", ids)
        self.assertIn("studio.clean", ids)
        doc_page = self.win.findChild(studio._DocumentPage)
        self.assertIsNotNone(doc_page)
        channel_page = self.win.findChild(studio._ChannelPage)
        self.assertIsNotNone(channel_page)
        self.assertEqual(channel_page.dashboard.columnCount(), 7)
        self.assertIsNotNone(channel_page.retry_failed_btn)
        channel_scroll = channel_page.findChild(QScrollArea)
        self.assertIsNotNone(channel_scroll)
        self.assertTrue(channel_scroll.widgetResizable())
        scroll_areas = self.win.findChildren(QAbstractScrollArea)
        self.assertTrue(scroll_areas)
        self.assertTrue(all(
            not isinstance(area.verticalScrollBar(), RamaTranslucentScrollBar)
            and not isinstance(area.horizontalScrollBar(), RamaTranslucentScrollBar)
            for area in scroll_areas))
        self.assertGreaterEqual(channel_page.results.minimumHeight(), 120)

    def test_channel_queue_selection_and_saved_preset(self):
        from tfcc.model import Document

        channel = self.win.findChild(studio._ChannelPage)
        url = "https://youtu.be/abcdefghijk"
        self.assertEqual(studio._ChannelWorker._current_item_for(
            Document(source_url=url)), url)
        channel._populate_queue(
            [{"url": url, "title": "Lecture", "duration": 125, "thumbnail": ""}],
            "https://youtube.com/@history")
        self.assertEqual(channel.dashboard.item(0, 2).text(), "Lecture")
        self.assertEqual(channel.dashboard.item(0, 3).text(), "2:05")
        self.assertEqual(channel.dashboard.item(0, 4).text(), "queued")
        channel.dashboard.item(0, 0).setCheckState(
            studio.Qt.CheckState.Unchecked)
        self.assertFalse(channel._queue[0]["selected"])
        channel.preset_name_edit.setText("test preset")
        channel._save_preset()
        self.assertEqual(
            self.win.library().kv_get("channel-preset:test preset") is not None,
            True)

    def test_clean_paste_and_add_to_library(self):
        self.win.editor.raw_edit.setPlainText(
            "Chapter 1: Test\n0:00 secondsHello there world.\n")
        self.win._on_clean_editor()
        self.assertTrue(self.win.editor.out_raw.strip())
        self.win._on_add_to_library()
        rows = self.win.library().list()
        self.assertEqual(len(rows), 1)
        self.assertIn("pasted", rows[0]["title"])

    def test_notes_panel_lists_manas_notes(self):
        from manas_notes import LocalStore, Note
        store = LocalStore(tempfile.mkdtemp())
        self.win._manas_store = store
        store.save_note(Note(title="Manas note", content_html="<p>hello</p>"))
        self.win.editor.refresh_notes()
        texts = [self.win.editor.notes_list.item(i).text()
                 for i in range(self.win.editor.notes_list.count())]
        self.assertIn("＋  Create a new note", texts)
        self.assertIn("Manas note", texts)

    def test_create_new_note_from_panel(self):
        from manas_notes import LocalStore, Note
        store = LocalStore(tempfile.mkdtemp())
        self.win._manas_store = store
        self.win.manas_editor.store = store
        store.save_note(Note(title="Existing", content_html="<p>x</p>"))
        self.win._new_manas_note()
        ed = self.win.manas_editor
        self.assertIsNotNone(ed.note)
        self.assertEqual(ed.note.title, "Untitled")
        self.assertIn("Untitled", [n.title for n in store.load_notes()])

    def test_manas_autosave_persists_edits(self):
        from manas_notes import LocalStore, Note
        store = LocalStore(tempfile.mkdtemp())
        self.win._manas_store = store
        self.win.manas_editor.store = store
        note = Note(title="Draft", content_html="<p>old</p>")
        store.save_note(note)
        self.win.manas_editor.set_all_notes(store.load_notes())
        self.win.manas_editor.set_note(note)
        self.win.manas_editor.editor.load_html("<p>brand new body</p>")
        self.win.manas_editor._autosave_save()
        saved = store.get_note(note.id)
        self.assertIn("brand new body", saved.content_html)

    def test_note_click_loads_editor_not_page(self):
        lib = self.win.library()
        doc = session.clean_in_place(session.paste_document("loadable content here " * 10))
        lib.add(doc)
        self.win._load_note(doc.id)
        self.assertIn("loadable", self.win.editor.raw_edit.toPlainText().lower())
        self.assertEqual(self.win.current_page, "main")

    def test_document_page_tabs(self):
        lib = self.win.library()
        doc = session.clean_in_place(session.paste_document("document body text " * 20))
        lib.add(doc)
        doc_id = lib.list()[0]["id"]
        doc_page = self.win.findChild(studio._DocumentPage)
        self.assertTrue(doc_page.show_document(doc_id))
        self.assertIn("document", doc_page.preview.toPlainText().lower())
        self.assertIn("words", doc_page.quality_view.toPlainText())

    def test_squircle_widgets_present(self):
        combos = self.win.findChildren(studio._SquircleCombo)
        self.assertGreaterEqual(len(combos), 6)


if __name__ == "__main__":
    unittest.main()
