"""Focused tests for channel source planning, saved presets, filters and subscriptions."""

import pathlib
import tempfile
import unittest

import _path  # noqa: F401
from tfcc import channels
from tfcc.library import Library
from tfcc.model import Block, Document, content_hash


class ChannelPlanning(unittest.TestCase):
    def test_video_urls_ids_and_duplicates(self):
        items, kind = channels.resolve_source_details(
            "https://youtu.be/abcdefghijk, abcdefghijk",
            probe=lambda url: {"url": url, "title": "Title",
                               "duration": 30, "thumbnail": ""})
        self.assertEqual(kind, "video metadata")
        self.assertEqual([item["url"] for item in items],
                         ["https://youtu.be/abcdefghijk"])

    def test_pasted_generic_url_list_and_bare_handle(self):
        items, kind = channels.resolve_source_details(
            "https://example.test/a\nhttps://example.test/b")
        self.assertEqual(kind, "pasted URL list")
        self.assertEqual(len(items), 2)
        items, _ = channels.resolve_source_details(
            "@history", flatten=lambda _: [{"url": "https://youtu.be/abcdefghijk",
                                            "title": "History", "duration": 12,
                                            "thumbnail": ""}])
        self.assertEqual(items[0]["title"], "History")

    def test_handle_uses_flattened_playlist_metadata(self):
        items, kind = channels.resolve_source_details(
            "https://youtube.com/@history",
            flatten=lambda url: [{"url": "https://youtu.be/abcdefghijk",
                                  "title": "History", "duration": 120,
                                  "thumbnail": "https://img.test/1.jpg"}])
        self.assertEqual(kind, "yt-dlp channel/playlist")
        self.assertEqual(items[0]["duration"], 120)
        self.assertEqual(items[0]["title"], "History")

    def test_channel_falls_back_to_rss(self):
        rss = ('<feed xmlns="http://www.w3.org/2005/Atom" '
               'xmlns:yt="http://www.youtube.com/xml/schemas/2015">'
               '<entry><yt:videoId>abcdefghijk</yt:videoId></entry></feed>')
        items, kind = channels.resolve_source_details(
            "https://youtube.com/@history",
            flatten=lambda _: [],
            fetch_channel_id=lambda _: "UC123",
            fetch_rss=lambda _: rss)
        self.assertIn("via RSS", kind)
        self.assertEqual(items[0]["url"], "https://youtu.be/abcdefghijk")

    def test_rss_feed_url_expands_links(self):
        rss = ("<rss><channel><item><link>https://youtu.be/abcdefghijk</link>"
               "</item></channel></rss>")
        items, kind = channels.resolve_source_details(
            "https://example.test/videos.rss", fetch_rss=lambda _: rss)
        self.assertEqual(kind, "RSS feed")
        self.assertEqual(items[0]["url"], "https://youtu.be/abcdefghijk")

    def test_xml_sitemap_url_expands_locations(self):
        body = ("<urlset><url><loc>https://example.test/a</loc></url>"
                "<url><loc>https://example.test/b</loc></url></urlset>")
        items, kind = channels.resolve_source_details(
            "https://example.test/sitemap.xml", fetch_rss=lambda _: body)
        self.assertEqual(kind, "sitemap")
        self.assertEqual([item["url"] for item in items],
                         ["https://example.test/a", "https://example.test/b"])

    def test_local_folder_and_list_file(self):
        folder = pathlib.Path(tempfile.mkdtemp())
        (folder / "a.txt").write_text("a", encoding="utf-8")
        items, kind = channels.resolve_source_details(str(folder))
        self.assertEqual(kind, "folder/file")
        self.assertEqual(items[0]["url"], str(folder / "a.txt"))
        list_file = folder / "videos.txt"
        list_file.write_text("https://youtu.be/abcdefghijk\n", encoding="utf-8")
        self.assertEqual(channels.resolve_source(str(list_file)),
                         ["https://youtu.be/abcdefghijk"])


class ChannelState(unittest.TestCase):
    def setUp(self):
        self.lib = Library(":memory:")

    def tearDown(self):
        self.lib.close()

    def test_named_preset_roundtrip(self):
        params = {"preset": "lecture", "style": "apa", "fmt": "md",
                  "interval": 1.5, "retries": 4, "workers": 2, "collection": "History",
                  "out_dir": "/tmp/tfcc"}
        channels.save_preset(self.lib, "History", params)
        self.assertEqual(channels.list_presets(self.lib)[0]["preset"], "lecture")
        self.assertEqual(channels.list_presets(self.lib)[0]["workers"], 2)
        self.assertEqual(channels.list_presets(self.lib)[0]["name"], "History")
        channels.delete_preset(self.lib, "History")
        self.assertEqual(channels.list_presets(self.lib), [])

    def test_subscription_validation_and_roundtrip(self):
        with self.assertRaises(ValueError):
            channels.save_subscription(self.lib, "https://youtube.com/@x",
                                       interval_hours=0)
        channels.save_subscription(self.lib, "https://youtube.com/@x",
                                   interval_hours=12)
        self.assertEqual(channels.list_subscriptions(self.lib)[0]["interval_hours"], 12)
        channels.delete_subscription(self.lib, "https://youtube.com/@x")
        self.assertEqual(channels.list_subscriptions(self.lib), [])

    def test_automatic_channel_tags(self):
        self.assertEqual(channels.automatic_tags(
            source_name="History Channel", playlist="Medieval Europe",
            collection="Class Notes"),
            ["channel", "source:history-channel", "playlist:medieval-europe",
             "collection:class-notes"])

    def test_filters_cover_source_date_status_playlist_collection_and_keywords(self):
        doc = Document(
            title="History lecture", source_type="youtube",
            source_url="https://youtu.be/abcdefghijk",
            source_name="History Channel", published="2024-05-01",
            retrieved="2024-05-02", tags=["medieval"],
            blocks=[Block("caption", "A lecture about medieval history")],
            extra={"playlist": "Medieval Europe"})
        doc.raw_hash = content_hash(doc.text)
        doc_id, _ = self.lib.add(doc)
        self.lib.add_to_collection("History", doc_id)
        rows = channels.filter_documents(
            self.lib, source="History", after="2024-01-01", before="2024-12-31",
            status="failed", playlist="Europe", collection="History",
            keywords="medieval lecture",
            statuses={"https://youtu.be/abcdefghijk": "failed"})
        self.assertEqual([row["id"] for row in rows], [doc_id])
        self.assertEqual(rows[0]["playlist"], "Medieval Europe")

    def test_manifest_overview_counts_completion_and_latest_run(self):
        path = pathlib.Path(tempfile.mkdtemp()) / "manifest.json"
        manifest = __import__("tfcc.corpus", fromlist=["Manifest"]).Manifest(path)
        manifest.ensure(["a", "b"])
        manifest.update("a", status="done", finished="2026-01-02T00:00:00")
        manifest.update("b", status="failed", finished="2026-01-03T00:00:00")
        overview = channels.manifest_overview(path)
        self.assertEqual((overview["videos"], overview["done"], overview["failed"]),
                         (2, 1, 1))
        self.assertEqual(overview["completion"], 0.5)
        self.assertEqual(overview["last_run"], "2026-01-03T00:00:00")


if __name__ == "__main__":
    unittest.main()
