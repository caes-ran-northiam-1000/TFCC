"""Full fetch paths with injected network and API fakes (no real network)."""

import json
import pathlib
import tempfile
import unittest
from types import SimpleNamespace

import _path  # noqa: F401
from tfcc import cli
from tfcc.sources import youtube
from tfcc.web_access import PermanentError


ARTICLE = ("<html><head><title>Old</title><meta property='og:title' content='Harald Hardrada'>"
           "<meta name='author' content='A. Historian'></head><body><article><h1>Harald</h1>"
           "<p>{body}</p><p>Subscribe to our newsletter today.</p></article></body></html>")


class FakeWeb:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def __call__(self, url, headers):
        self.calls.append(url)
        if url not in self.pages:
            return 404, {}, b""
        status, body = self.pages[url]
        return status, {}, body


class FakeTrack:
    def __init__(self, code, generated, snippets):
        self.language_code = code
        self.is_generated = generated
        self._snippets = snippets

    def fetch(self):
        return self._snippets


class FakeListing:
    def __init__(self, tracks):
        self._tracks = tracks

    def find_transcript(self, codes):
        for t in self._tracks:
            if not t.is_generated and t.language_code in codes:
                return t
        raise LookupError

    def find_generated_transcript(self, codes):
        for t in self._tracks:
            if t.is_generated and t.language_code in codes:
                return t
        raise LookupError

    def __iter__(self):
        return iter(self._tracks)


class FakeApi:
    def __init__(self, tracks):
        self.tracks = tracks

    def list(self, video_id):
        return FakeListing(self.tracks)


class WebEndToEnd(unittest.TestCase):
    def test_article_fetched_cached_and_parsed(self):
        url = "https://example.com/harald"
        html = ARTICLE.format(body=" ".join(["word"] * 60)).encode()
        fake = FakeWeb({"https://example.com/robots.txt": (404, b""), url: (200, html)})
        cache_dir = pathlib.Path(tempfile.mkdtemp())
        doc = cli.load_source(url, cache_dir, opener=fake)
        self.assertEqual(doc.title, "Harald Hardrada")
        self.assertEqual(doc.authors, ["A. Historian"])
        self.assertNotIn("Subscribe", doc.text)
        self.assertEqual(doc.source_type, "web")

    def test_robots_denial_stops_the_fetch(self):
        url = "https://example.com/private/x"
        fake = FakeWeb({"https://example.com/robots.txt": (200, b"User-agent: *\nDisallow: /private/\n"),
                        url: (200, b"<html></html>")})
        with self.assertRaises(PermanentError) as cm:
            cli.load_source(url, pathlib.Path(tempfile.mkdtemp()), opener=fake)
        self.assertIn("robots", str(cm.exception))
        self.assertNotIn(url, fake.calls, "the page itself must not be requested")


class YouTubeEndToEnd(unittest.TestCase):
    def test_manual_english_preferred_and_metadata_attached(self):
        manual = FakeTrack("en", False, [SimpleNamespace(text="Hello there", start=0.0, duration=2.0)])
        auto = FakeTrack("en", True, [SimpleNamespace(text="auto words", start=0.0, duration=2.0)])
        oembed = json.dumps({"title": "A Talk", "author_name": "Channel"}).encode()
        doc = youtube.fetch("dQw4w9WgXcQ", api=FakeApi([auto, manual]),
                            http_get=lambda url: oembed)
        self.assertEqual(doc.transcript_type, "Manual")
        self.assertEqual(doc.title, "A Talk")
        self.assertEqual(doc.authors, ["Channel"])
        self.assertEqual(doc.blocks[0].text, "Hello there")

    def test_non_english_fallback_used_when_no_english(self):
        german = FakeTrack("de", False, [SimpleNamespace(text="Hallo", start=0.0, duration=1.0)])
        doc = youtube.fetch("dQw4w9WgXcQ", api=FakeApi([german]), http_get=lambda url: b"{}")
        self.assertEqual(doc.language, "de")
        self.assertEqual(doc.blocks[0].text, "Hallo")

    def test_video_without_captions_raises(self):
        from tfcc_core import NoTranscriptError

        with self.assertRaises(NoTranscriptError):
            youtube.fetch("dQw4w9WgXcQ", api=FakeApi([]), http_get=lambda url: b"{}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
