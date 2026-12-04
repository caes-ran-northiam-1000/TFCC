"""Tests for the studio upgrades: summarize, topics, semantic dupes, watch,
reading history/review, export presets, sync bundles, serve POST/hooks."""

import io
import json
import pathlib
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout

import _path  # noqa: F401
from tfcc import cli, exporters, similarity, summarize, sync, topics, watch
from tfcc.library import Library
from tfcc.model import Block, Document, content_hash


def tmp():
    return pathlib.Path(tempfile.mkdtemp())


def doc(text, **kw):
    base = dict(title="Harald", authors=["A. Historian"], source_url="https://example.com/a",
                source_type="web", published="2024-05-01", retrieved="2026-12-03",
                blocks=[Block("paragraph", text)])
    base.update(kw)
    base.setdefault("raw_hash", content_hash(text))
    return Document(**base)


LONG = ("The bridge at Stamford Bridge was built in 1143 and still stands today. "
        "Harald Hardrada crossed the North Sea to claim the English throne in 1066. "
        "King Harold Godwinson defeated him at the Battle of Stamford Bridge. "
        "William the Conqueror then invaded from Normandy weeks later. "
        "The Norman Conquest reshaped England forever.")


class Summarize(unittest.TestCase):
    def test_summary_picks_sentences_in_order(self):
        sents = summarize.summarize(LONG, max_sentences=2)
        self.assertEqual(len(sents), 2)
        self.assertLess(LONG.index(sents[0]), LONG.index(sents[1]))

    def test_short_text_returns_all(self):
        self.assertEqual(summarize.summarize("One short sentence."), ["One short sentence."])

    def test_keyphrases_no_stopwords(self):
        phrases = summarize.keyphrases(LONG, top=5)
        self.assertTrue(phrases)
        self.assertFalse(any(p in ("the", "and", "of") for p in phrases))

    def test_annotate_stores_extra(self):
        d = doc(LONG)
        summarize.annotate(d)
        self.assertIn("summary", d.extra)
        self.assertIn("keyphrases", d.extra)


class Topics(unittest.TestCase):
    def test_entities_and_hashtags(self):
        text = "Stamford Bridge fell. See #history and @kingharold for more."
        found = topics.extract_entities(text)
        kinds = {e["kind"] for e in found}
        self.assertIn("entity", kinds)
        self.assertIn("hashtag", kinds)
        self.assertIn("mention", kinds)

    def test_index_topics_maps_terms_to_docs(self):
        a, b = doc(LONG, title="A"), doc("Photosynthesis powers nearly all life on Earth.", title="B")
        index = topics.index_topics([a, b])
        self.assertTrue(any(len(ids) >= 1 for ids in index.values()))


class SemanticDupes(unittest.TestCase):
    def test_cosine_pairs(self):
        docs = [doc("alpha beta gamma delta"), doc("alpha beta gamma delta"), doc("completely different words here")]

        def fake_embed(texts):
            # identical texts -> identical vectors, distinct -> orthogonal
            return [[1.0, 0.0] if "alpha" in t else [0.0, 1.0] for t in texts]

        pairs = similarity.semantic_duplicates(docs, fake_embed, threshold=0.9)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0][2], 1.0)


class Watch(unittest.TestCase):
    def test_scan_once_files_new_docs(self):
        folder = tmp()
        (folder / "a.txt").write_text("hello world transcript", encoding="utf-8")
        lib = Library(":memory:")
        report = watch.scan_once(folder, lib)
        self.assertEqual(report["added"], 1)
        # second scan: nothing new
        report2 = watch.scan_once(folder, lib)
        self.assertEqual(report2["added"], 0)
        self.assertEqual(report2["skipped"], 1)
        lib.close()

    def test_state_file_written(self):
        folder = tmp()
        (folder / "a.txt").write_text("some text", encoding="utf-8")
        lib = Library(":memory:")
        watch.scan_once(folder, lib)
        self.assertTrue((folder / watch.STATE_NAME).exists())
        lib.close()


class HistoryAndReview(unittest.TestCase):
    def test_record_and_review(self):
        lib = Library(":memory:")
        d = doc(LONG)
        lib.add(d)
        self.assertIsNone(lib.last_read(d.id))
        lib.record_read(d.id)
        self.assertIsNotNone(lib.last_read(d.id))
        # fresh doc is not in the review queue (added < days ago excluded anyway)
        lib.close()

    def test_review_queue_lists_unread_old_docs(self):
        lib = Library(":memory:")
        d = doc(LONG)
        lib.add(d)
        # artificially age the document
        lib.db.execute("UPDATE documents SET added = '2020-01-01T00:00:00'")
        lib.db.commit()
        rows = lib.review_queue(days=30)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], d.id)
        self.assertIsNone(rows[0]["last_read"])
        lib.record_read(d.id)
        self.assertEqual(lib.review_queue(days=30), [])
        lib.close()


class ExportSets(unittest.TestCase):
    def test_anki_file(self):
        out = tmp() / "deck.txt"
        exporters.to_anki([doc(LONG)], out)
        text = out.read_text(encoding="utf-8")
        self.assertIn("#separator:tab", text)
        self.assertIn("Stamford Bridge", text)

    def test_obsidian_vault(self):
        folder = tmp() / "vault"
        exporters.to_obsidian([doc(LONG, tags=["history"])], folder)
        notes = list(folder.glob("*.md"))
        self.assertEqual(len(notes), 1)
        self.assertIn("tags:", notes[0].read_text(encoding="utf-8"))

    def test_epub_anthology(self):
        out = tmp() / "anth.epub"
        exporters.to_epub_anthology([doc(LONG), doc("Other text about bridges.", title="B")], out)
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
            self.assertIn("OEBPS/text.xhtml", names)
            body = z.read("OEBPS/text.xhtml").decode("utf-8")
            self.assertEqual(body.count("page-break-after"), 2)


class SyncBundle(unittest.TestCase):
    def test_export_import_roundtrip(self):
        lib1 = Library(tmp() / "one.db")
        d = doc(LONG)
        lib1.add(d)
        lib1.tag(d.id, "history")
        bundle = tmp() / "bundle"
        sync.export_bundle(lib1, bundle)
        self.assertTrue((bundle / sync.BUNDLE_DB).exists())
        self.assertTrue((bundle / sync.MANIFEST).exists())

        lib2 = Library(tmp() / "two.db")
        result = sync.import_bundle(bundle, lib2)
        self.assertEqual(result["added"], 1)
        self.assertEqual(lib2.tags_of(d.id), ["history"])
        # importing again skips duplicates
        result2 = sync.import_bundle(bundle, lib2)
        self.assertEqual(result2["added"], 0)
        self.assertEqual(result2["skipped"], 1)
        lib1.close()
        lib2.close()

    def test_bundle_info(self):
        lib = Library(tmp() / "x.db")
        bundle = sync.export_bundle(lib, tmp() / "b")
        info = sync.bundle_info(bundle)
        self.assertEqual(info["format"], "tfcc-bundle")
        lib.close()


class ServeEndpoints(unittest.TestCase):
    def _serve(self, lib):
        from tfcc import serve
        from http.server import ThreadingHTTPServer
        import threading
        server = ThreadingHTTPServer(("127.0.0.1", 0), serve.make_handler(lib))
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server, port

    def test_topics_and_review_get(self):
        lib = Library(":memory:")
        lib.add(doc(LONG))
        server, port = self._serve(lib)
        try:
            import urllib.request
            base = f"http://127.0.0.1:{port}"
            topics_json = json.loads(urllib.request.urlopen(base + "/topics").read())
            self.assertIsInstance(topics_json, dict)
            review = json.loads(urllib.request.urlopen(base + "/review").read())
            self.assertIsInstance(review, list)
        finally:
            server.shutdown()
            lib.close()

    def test_webhook_rejects_missing_source(self):
        lib = Library(":memory:")
        server, port = self._serve(lib)
        try:
            import urllib.request, urllib.error
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/webhook",
                data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
            try:
                urllib.request.urlopen(req)
                self.fail("expected 400")
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code, 400)
        finally:
            server.shutdown()
            lib.close()


class CliNewCommands(unittest.TestCase):
    def test_summarize_command(self):
        f = tmp() / "t.txt"
        f.write_text(LONG, encoding="utf-8")
        buf = io.StringIO()
        args = cli.build_parser().parse_args(["summarize", str(f)])
        with redirect_stdout(buf):
            rc = args.func(args)
        self.assertEqual(rc, 0)
        self.assertIn("Summary:", buf.getvalue())

    def test_watch_once_cli(self):
        folder = tmp()
        (folder / "n.txt").write_text("watched folder text", encoding="utf-8")
        libpath = tmp() / "lib.db"
        args = cli.build_parser().parse_args(["watch", str(folder), "--library", str(libpath), "--once"])
        rc = args.func(args)
        self.assertEqual(rc, 0)
        check = Library(libpath)
        self.assertTrue(check.list())
        check.close()


if __name__ == "__main__":
    unittest.main()
