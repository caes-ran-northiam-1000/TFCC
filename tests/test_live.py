"""Live-tier tests: real network, skipped unless TFCC_LIVE=1.

Run weekly or before releases:  TFCC_LIVE=1 python3 -m unittest tests.test_live
"""
import os
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import _path  # noqa: F401

LIVE = os.environ.get("TFCC_LIVE") == "1"


@unittest.skipUnless(LIVE, "set TFCC_LIVE=1 to run live network tests")
class Live(unittest.TestCase):
    def test_example_com_is_not_an_article(self):
        # example.com is a stub page: the fetch must succeed and extraction must
        # fail cleanly with ExtractionError, not crash.
        from tfcc.cli import load_source
        from tfcc.sources.web import ExtractionError
        with self.assertRaises(ExtractionError):
            load_source("https://example.com/")

    def test_wikipedia_article(self):
        from tfcc.cli import load_source
        doc = load_source("https://en.wikipedia.org/wiki/Transcendentalism")
        self.assertGreater(doc.word_count, 200)

    def test_cli_clean_roundtrip(self):
        import pathlib
        import tempfile
        from tfcc import cli
        with tempfile.TemporaryDirectory() as td:
            f = pathlib.Path(td) / "t.txt"
            f.write_text("Hello world. This is a test document for live checks.",
                         encoding="utf-8")
            rc = cli.main(["clean", str(f)])
            self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
