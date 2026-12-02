"""Article extraction chain, tested on a messy saved page and with fake extractor modules."""

import pathlib
import sys
import unittest
from unittest import mock

import _path  # noqa: F401
from tfcc import cli
from tfcc.sources import article, web

FIXTURE = pathlib.Path(_path.ROOT, "golden", "fixtures", "messy_article.html")
HTML = FIXTURE.read_text(encoding="utf-8")
URL = "https://history.example/harald"


class StdlibOnMessyPage(unittest.TestCase):
    """The built-in parser, on a page with navigation, banners, sidebars and footers."""

    def setUp(self):
        self.doc = web.parse_html(HTML, url=URL, retrieved="2026-12-03")

    def test_metadata(self):
        self.assertEqual(self.doc.title, "Harald Hardrada: The Last Viking")
        self.assertEqual(self.doc.authors, ["Mara Lindqvist"])
        self.assertEqual(self.doc.published, "2024-05-01")
        self.assertEqual(self.doc.source_name, "History Site")

    def test_article_text_kept(self):
        text = self.doc.text
        self.assertIn("Harald Hardrada was a Norwegian king", text)
        self.assertIn("Stamford Bridge was fought", text)
        self.assertIn("Historians still debate", text)

    def test_headings_and_quotes_kept_with_kinds(self):
        kinds = [(b.kind, b.text) for b in self.doc.blocks if b.kind in ("heading", "quote")]
        self.assertIn(("heading", "The invasion of 1066"), kinds)
        self.assertTrue(any(k == "quote" for k, _ in kinds))

    def test_chrome_removed(self):
        text = self.doc.text
        for junk in ("cookies", "Log in", "Related articles", "Stamford Bridge explained",
                     "Advertisement", "Sign up", "newsletter", "Copyright", "Share this",
                     "Read more about", "window.ad"):
            self.assertNotIn(junk, text, junk)


def fake_trafilatura(json_meta=None, markdown=None, raises=None):
    """A stand-in module with the documented extract() signature."""
    mod = type(sys)("trafilatura")

    def extract(html, url=None, output_format="txt", **kw):
        if raises:
            raise raises
        if output_format == "json":
            return None if json_meta is None else __import__("json").dumps(json_meta)
        if output_format == "markdown":
            return markdown
        raise AssertionError(output_format)

    mod.extract = extract
    return mod


TRAF_META = {"title": "Harald Hardrada", "author": "Mara Lindqvist", "date": "2024-05-01",
             "sitename": "History Site", "text": "Plain fallback text here."}
TRAF_MD = ("# Harald Hardrada\n\nHarald Hardrada was a king who sailed far to fight in the north "
           "and died at Stamford Bridge in September 1066 after a long campaign across the sea.\n\n"
           "## The invasion of 1066\n\n"
           "- First fleet landed near York in the early autumn of that year\n"
           "- Second battle followed days later with heavy losses on both sides of the river\n\n"
           "> He was the last of the great sea kings.\n\n"
           "The battle weakened the Norwegian crown for a generation and changed the path of the north.")


class ChainTests(unittest.TestCase):
    def test_trafilatura_used_when_it_works(self):
        mod = fake_trafilatura(TRAF_META, TRAF_MD)
        with mock.patch.dict(sys.modules, {"trafilatura": mod}):
            doc = article.extract_article(HTML, URL, "2026-12-03")
        self.assertEqual(doc.extra["extractor"], "trafilatura")
        self.assertEqual(doc.title, "Harald Hardrada")
        self.assertEqual(doc.authors, ["Mara Lindqvist"])
        self.assertEqual(doc.published, "2024-05-01")
        kinds = [b.kind for b in doc.blocks]
        self.assertIn("heading", kinds)
        self.assertIn("list", kinds)
        self.assertIn("quote", kinds)
        self.assertEqual(doc.history[-1], {"stage": "extract", "extractor": "trafilatura"})

    def test_falls_back_when_trafilatura_finds_nothing(self):
        mod = fake_trafilatura(json_meta=None, markdown=None)
        with mock.patch.dict(sys.modules, {"trafilatura": mod}):
            doc = article.extract_article(HTML, URL)
        self.assertEqual(doc.extra["extractor"], "stdlib")

    def test_falls_back_when_trafilatura_raises(self):
        mod = fake_trafilatura(raises=RuntimeError("boom"))
        with mock.patch.dict(sys.modules, {"trafilatura": mod}):
            doc = article.extract_article(HTML, URL)
        self.assertEqual(doc.extra["extractor"], "stdlib")

    def test_falls_back_when_trafilatura_not_installed(self):
        with mock.patch.dict(sys.modules, {"trafilatura": None}):
            doc = article.extract_article(HTML, URL)
        self.assertEqual(doc.extra["extractor"], "stdlib")

    def test_thin_trafilatura_result_is_rejected(self):
        mod = fake_trafilatura({"title": "T", "text": "Only three words."}, "Short.")
        with mock.patch.dict(sys.modules, {"trafilatura": mod}):
            doc = article.extract_article(HTML, URL)
        self.assertEqual(doc.extra["extractor"], "stdlib")

    def test_all_extractors_failing_reports_every_reason(self):
        with mock.patch.dict(sys.modules, {"trafilatura": None, "readability": None}):
            with self.assertRaises(web.ExtractionError) as cm:
                article.extract_article("<html><body><p>Subscribe to read.</p></body></html>", URL)
        message = str(cm.exception)
        self.assertIn("trafilatura: not installed", message)
        self.assertIn("stdlib:", message)
        self.assertIn("readability: not installed", message)

    def test_unknown_extractor_name_is_reported(self):
        with self.assertRaises(web.ExtractionError) as cm:
            article.extract_article(HTML, URL, chain=("nope",))
        self.assertIn("unknown extractor", str(cm.exception))

    def test_cli_uses_the_chain(self):
        from tfcc.web_access import Robots  # noqa: F401

        fake = lambda url, headers: (404, {}, b"") if url.endswith("robots.txt") else (200, {}, HTML.encode())
        with mock.patch.dict(sys.modules, {"trafilatura": None}):
            doc = cli.load_source(URL, pathlib.Path(__import__("tempfile").mkdtemp()), opener=fake)
        self.assertEqual(doc.extra["extractor"], "stdlib")
        self.assertIn("Harald Hardrada was a Norwegian king", doc.text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
