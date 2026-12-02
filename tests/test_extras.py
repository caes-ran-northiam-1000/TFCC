"""Tests for the second wave: config, registry, quality, diff, similarity, corpus tools,
exporters, local model adapter, validation, feeds, and the yt-dlp and audio adapters
(the latter two with fake inputs; the libraries themselves are not run)."""

import io
import json
import pathlib
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

import _path  # noqa: F401
from tfcc import cli, config, corpus, corpus_tools, diffview, exporters, quality, registry, similarity, validate
from tfcc.model import Block, Document, content_hash
from tfcc.models import OllamaModel, RemoteModelRefused
from tfcc.pipeline import clean_document, normalise_text
from tfcc.sources import audio, ytdlp
from tfcc.web_access import TransientError


def tmp():
    return pathlib.Path(tempfile.mkdtemp())


def doc(text="The king died at Stamford Bridge.", **kw):
    base = dict(title="Harald", authors=["A. Historian"], source_url="https://example.com/a",
                source_type="web", published="2024-05-01", retrieved="2026-12-03",
                blocks=[Block("paragraph", text)])
    base.update(kw)
    base.setdefault("raw_hash", content_hash(text))
    return Document(**base)


class Config(unittest.TestCase):
    def test_missing_file_gives_defaults(self):
        self.assertEqual(config.load(tmp() / "none.toml")["citation_style"], "apa")

    def test_file_overrides_defaults(self):
        p = tmp() / "c.toml"
        p.write_text('citation_style = "mla"\nworkers = 8\n', encoding="utf-8")
        s = config.load(p)
        self.assertEqual((s["citation_style"], s["workers"]), ("mla", 8))
        self.assertEqual(s["retries"], 3)

    def test_unknown_key_is_an_error(self):
        p = tmp() / "c.toml"
        p.write_text('citaton_style = "mla"\n', encoding="utf-8")
        with self.assertRaises(config.ConfigError) as cm:
            config.load(p)
        self.assertIn("citaton_style", str(cm.exception))

    def test_bad_toml_is_an_error(self):
        p = tmp() / "c.toml"
        p.write_text("workers = = 3", encoding="utf-8")
        with self.assertRaises(config.ConfigError):
            config.load(p)

    def test_example_round_trips(self):
        p = tmp() / "example.toml"
        p.write_text(config.example(), encoding="utf-8")
        self.assertEqual(config.load(p)["extractors"], config.DEFAULTS["extractors"])


class Registry(unittest.TestCase):
    def setUp(self):
        registry.reset()
        registry._SOURCES.clear()

    def tearDown(self):
        registry._SOURCES.clear()
        cli._register_builtins()

    def test_first_match_wins_and_order_is_kept(self):
        registry.register("a", lambda t: t.startswith("x"), lambda t: doc(t))
        registry.register("b", lambda t: True, lambda t: doc(t))
        self.assertEqual(registry.resolve("xyz").name, "a")
        self.assertEqual(registry.resolve("other").name, "b")

    def test_no_match_returns_none(self):
        registry.register("a", lambda t: False, lambda t: doc(t))
        self.assertIsNone(registry.resolve("anything"))

    def test_broken_matcher_is_skipped(self):
        def boom(t):
            raise RuntimeError("bad plugin")
        registry.register("bad", boom, lambda t: doc(t))
        registry.register("good", lambda t: True, lambda t: doc(t))
        self.assertEqual(registry.resolve("x").name, "good")

    def test_builtins_route_correctly(self):
        cli._register_builtins()
        self.assertEqual(registry.resolve("https://youtu.be/dQw4w9WgXcQ").name, "youtube")
        self.assertEqual(registry.resolve("https://vimeo.com/123").name, "video-host")
        self.assertEqual(registry.resolve("https://news.example/article").name, "web")
        f = tmp() / "x.txt"
        f.write_text("hi")
        self.assertEqual(registry.resolve(str(f)).name, "file")


class Quality(unittest.TestCase):
    def test_clean_document_has_no_flags_beyond_metadata(self):
        d = doc("The king died at Stamford Bridge. He was buried in York.")
        r = quality.assess(d)
        self.assertEqual(r.flags, [])

    def test_missing_metadata_flagged(self):
        r = quality.assess(doc(authors=[], published=""))
        self.assertIn("no author", r.flags)
        self.assertIn("no publication date", r.flags)

    def test_little_punctuation_flagged_for_captions(self):
        words = " ".join(["word"] * 30)
        d = Document(blocks=[Block("paragraph", words) for _ in range(5)])
        self.assertTrue(any("punctuation" in f for f in quality.assess(d).flags))

    def test_low_retention_flagged(self):
        d = doc()
        d.history.append({"stage": "retention", "ratio": 0.8})
        self.assertTrue(any("retention" in f for f in quality.assess(d).flags))

    def test_stdlib_extraction_flagged(self):
        d = doc(extra={"extractor": "stdlib"})
        self.assertTrue(any("built-in parser" in f for f in quality.assess(d).flags))

    def test_report_text(self):
        self.assertIn("Quality: Harald", quality.to_text(quality.assess(doc())))


class Diff(unittest.TestCase):
    def test_removed_and_kept_counts(self):
        s = diffview.summary("um the king [music] died", "the king died")
        self.assertEqual(s["removed_words"], 2)  # "um" and "[music]"
        self.assertEqual(s["kept_words"], 3)

    def test_text_markers(self):
        out = diffview.to_text("um the king", "the king")
        self.assertIn("[-um-]", out)

    def test_html_escapes_and_marks(self):
        out = diffview.to_html("<b>x</b> gone", "kept")
        self.assertNotIn("<b>x</b>", out)
        self.assertIn("&lt;b&gt;", out)
        self.assertIn("<del", out)

    def test_sound_tags_do_not_count_as_lost_content(self):
        d = Document(blocks=[Block("caption", "The king [music] died at Stamford Bridge."),
                             Block("caption", "[inaudible] He rode north.")])
        clean_document(d, preset="default")
        self.assertEqual(d.history[-1]["stage"], "retention")
        self.assertEqual(d.history[-1]["ratio"], 1.0)

    def test_identical_text_has_no_changes(self):
        self.assertEqual(diffview.summary("a b c", "a b c")["removed_words"], 0)


class Similarity(unittest.TestCase):
    def test_shingles_and_jaccard(self):
        a = similarity.shingles("one two three four five six")
        b = similarity.shingles("one two three four five seven")
        self.assertAlmostEqual(similarity.jaccard(a, b), 2 / 6)

    def test_near_duplicates_found_and_sorted(self):
        base = " ".join(f"word{i}" for i in range(40))
        near = base.replace("word5 ", "changed ")
        far = " ".join(f"other{i}" for i in range(40))
        docs = [doc(base), doc(near), doc(far)]
        pairs = similarity.near_duplicates(docs, threshold=0.5)
        self.assertEqual(len(pairs), 1)
        self.assertEqual({pairs[0][0], pairs[0][1]}, {docs[0].id, docs[1].id})

    def test_empty_inputs(self):
        self.assertEqual(similarity.jaccard(frozenset(), frozenset({"a"})), 0.0)
        self.assertEqual(similarity.near_duplicates([]), [])


class CorpusTools(unittest.TestCase):
    def setUp(self):
        self.docs = [doc("The king marched north. The king died at Stamford Bridge.", source_type="youtube",
                         language="en"),
                     doc("Stamford Bridge was a battle. Northern armies met there.", source_type="web",
                         language="en")]

    def test_stats(self):
        s = corpus_tools.corpus_stats(self.docs)
        self.assertEqual(s["documents"], 2)
        self.assertEqual(s["by_source_type"], {"youtube": 1, "web": 1})
        self.assertGreater(s["unique_words"], 5)

    def test_term_frequencies_skip_stopwords(self):
        top = dict(corpus_tools.term_frequencies(self.docs, top=50))
        self.assertIn("stamford", top)
        self.assertNotIn("the", top)

    def test_kwic_context_and_case(self):
        rows = corpus_tools.kwic(self.docs, "stamford", width=12)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["match"], "Stamford")
        self.assertTrue(rows[0]["right"].startswith("Bridge"))

    def test_kwic_whole_word_only(self):
        self.assertEqual(corpus_tools.kwic([doc("stampford")], "stamp"), [])

    def test_jsonl_one_line_per_block_with_metadata(self):
        d = doc("", blocks=[Block("heading", "Intro", level=2), Block("caption", "hi", start=3.5, speaker="Ann")])
        lines = [json.loads(l) for l in corpus_tools.to_jsonl([d]).splitlines()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1]["start"], 3.5)
        self.assertEqual(lines[1]["speaker"], "Ann")
        self.assertEqual(lines[0]["block_index"], 0)
        self.assertEqual(lines[0]["doc_id"], d.id)

    def test_jsonl_empty(self):
        self.assertEqual(corpus_tools.to_jsonl([]), "")


class Exporters(unittest.TestCase):
    def sample(self):
        return doc("unused",
                   blocks=[Block("heading", "Chapter 1", level=2),
                           Block("paragraph", "The king died & was buried."),
                           Block("paragraph", "The king died.", speaker="Ann"),
                           Block("quote", "Last of the sea kings.")],
                   language="en-GB")

    def test_epub_structure(self):
        p = exporters.to_epub(self.sample(), tmp() / "book.epub")
        with zipfile.ZipFile(p) as z:
            names = z.namelist()
            self.assertEqual(names[0], "mimetype")
            self.assertEqual(z.getinfo("mimetype").compress_type, zipfile.ZIP_STORED)
            self.assertEqual(z.read("mimetype"), b"application/epub+zip")
            for part in names:
                if part.endswith((".xml", ".opf", ".xhtml")):
                    ET.fromstring(z.read(part))  # every part must be well-formed XML
            body = z.read("OEBPS/text.xhtml").decode()
            self.assertIn("&amp;", body)
            self.assertIn("<h2>Chapter 1</h2>", body)
            self.assertIn("<dc:language>en</dc:language>".replace("dc:", "dc:"), z.read("OEBPS/content.opf").decode())

    def test_docx_structure(self):
        p = exporters.to_docx(self.sample(), tmp() / "doc.docx")
        with zipfile.ZipFile(p) as z:
            for part in z.namelist():
                ET.fromstring(z.read(part))
            xml = z.read("word/document.xml").decode()
            self.assertIn('w:val="Heading1"', xml)
            self.assertIn('w:val="Heading2"', xml)
            self.assertIn("Ann:", xml)
            self.assertIn("&amp;", xml)


class LocalModel(unittest.TestCase):
    def test_localhost_default(self):
        m = OllamaModel("llama3.2", post=lambda url, payload, timeout: {"response": "ok"})
        self.assertEqual(m("p", "t"), "ok")

    def test_remote_host_refused_by_default(self):
        with self.assertRaises(RemoteModelRefused):
            OllamaModel("m", "http://model.example.com:11434")

    def test_remote_allowed_when_asked(self):
        OllamaModel("m", "http://model.example.com:11434", allow_remote=True)

    def test_payload_is_deterministic_and_contains_text(self):
        seen = {}

        def post(url, payload, timeout):
            seen.update(url=url, payload=payload)
            return {"response": "fixed"}

        OllamaModel("m", post=post)("instruction", "the text")
        self.assertEqual(seen["payload"]["options"], {"temperature": 0})
        self.assertIn("the text", seen["payload"]["prompt"])
        self.assertTrue(seen["url"].endswith("/api/generate"))

    def test_unreachable_server_is_transient(self):
        def down(url, payload, timeout):
            raise TransientError("connection refused")

        with self.assertRaises(TransientError):
            OllamaModel("m", post=down)("p", "t")

    def test_bad_reply_is_transient(self):
        with self.assertRaises(TransientError):
            OllamaModel("m", post=lambda u, p, t: {"error": "model not found"})("p", "t")


class Markdown(unittest.TestCase):
    def test_clean_markdown_passes(self):
        md = "# Title\n\n## Part\n\nText[^1] here.\n\n[^1]: [0:01](https://x.test?t=1)\n"
        self.assertEqual(validate.check_markdown(md), [])

    def test_undefined_and_unused_footnotes(self):
        probs = validate.check_markdown("Text[^9].\n\n[^2]: unused\n")
        self.assertTrue(any("[^9]" in p for p in probs))
        self.assertTrue(any("[^2]" in p for p in probs))

    def test_heading_jump(self):
        self.assertTrue(any("jumps" in p for p in validate.check_markdown("# A\n\n#### B\n")))

    def test_empty_link_and_unbalanced(self):
        self.assertTrue(any("empty link" in p for p in validate.check_markdown("[x]()")))
        self.assertTrue(any("brackets" in p for p in validate.check_markdown("[open")))


class Feeds(unittest.TestCase):
    def test_rss_links_in_order_without_duplicates(self):
        rss = ("<rss><channel><item><link>https://a.test/1</link></item>"
               "<item><link>https://a.test/2</link></item>"
               "<item><link>https://a.test/1</link></item></channel></rss>")
        self.assertEqual(corpus.feed_links(rss), ["https://a.test/1", "https://a.test/2"])

    def test_atom_alternate_links(self):
        atom = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
                '<link rel="alternate" href="https://b.test/x"/><link rel="edit" href="https://b.test/edit"/>'
                "</entry></feed>")
        self.assertEqual(corpus.feed_links(atom), ["https://b.test/x"])

    def test_plan_inputs_detects_feed_file(self):
        f = tmp() / "feed.xml"
        f.write_text("<rss><channel><item><link>https://c.test/1</link></item></channel></rss>")
        self.assertEqual(corpus.plan_inputs(str(f)), ["https://c.test/1"])


class YtDlp(unittest.TestCase):
    INFO = {
        "title": "Talk", "uploader": "Channel", "webpage_url": "https://vimeo.com/1",
        "upload_date": "20240501", "license": "CC-BY", "extractor_key": "Vimeo",
        "subtitles": {"fr": [{"ext": "vtt", "url": "https://s.test/fr.vtt"}]},
        "automatic_captions": {"en": [{"ext": "json3", "url": "https://s.test/en.json3"},
                                      {"ext": "vtt", "url": "https://s.test/en.vtt"}]},
    }

    def test_manual_beats_automatic(self):
        url, ext, lang, kind = ytdlp.pick_subtitle(self.INFO)
        self.assertEqual((lang, kind), ("fr", "Manual"))

    def test_automatic_english_when_no_manual(self):
        info = dict(self.INFO, subtitles={})
        url, ext, lang, kind = ytdlp.pick_subtitle(info)
        self.assertEqual((lang, ext, kind), ("en", "vtt", "Auto-generated"))

    def test_no_captions_is_value_error(self):
        with self.assertRaises(ValueError):
            ytdlp.document_from_info({"title": "x"}, get=lambda u: b"")

    def test_document_from_info_builds_metadata_and_blocks(self):
        vtt = b"WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nBonjour tout le monde.\n"
        d = ytdlp.document_from_info(self.INFO, get=lambda u: vtt)
        self.assertEqual(d.title, "Talk")
        self.assertEqual(d.authors, ["Channel"])
        self.assertEqual(d.published, "2024-05-01")
        self.assertEqual(d.language, "fr")
        self.assertEqual(d.blocks[0].start, 1.0)


class Audio(unittest.TestCase):
    def test_segments_become_timed_captions(self):
        segs = [SimpleNamespace(start=0.0, end=2.0, text=" Hello there. "),
                {"start": 2.5, "end": 4.0, "text": "   "},
                SimpleNamespace(start=4.0, end=6.0, text="General Kenobi.")]
        d = audio.segments_to_document(segs, title="talk", source="/x/talk.mp3", language="en",
                                       model_name="faster-whisper base")
        self.assertEqual([b.text for b in d.blocks], ["Hello there.", "General Kenobi."])
        self.assertEqual(d.blocks[1].start, 4.0)
        self.assertEqual(d.source_name, "talk.mp3")
        self.assertEqual(d.transcript_type, "Generated (faster-whisper base)")

    def test_transcribe_without_library_is_clear(self):
        import sys

        with mock.patch.dict(sys.modules, {"faster_whisper": None}):
            with self.assertRaises(ImportError):
                audio.transcribe("x.mp3")


class Normalise(unittest.TestCase):
    def test_normalise_still_works_without_ftfy(self):
        self.assertEqual(normalise_text("a\u00a0b"), "a b")


class CommandLineExtras(unittest.TestCase):
    def run_cli(self, *argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main(list(argv))
        return code, buf.getvalue()

    def setUp(self):
        self.dir = tmp()
        self.db = str(self.dir / "lib.db")
        self.note = self.dir / "notes.txt"
        self.note.write_text("Chapter 1: Stamford Bridge\n\nThe king marched north. He died at Stamford Bridge.\n")
        cli.main(["library", "--library", self.db, "add", str(self.note)])

    def test_stats_and_terms(self):
        code, out = self.run_cli("stats", "--library", self.db)
        self.assertEqual(code, 0)
        self.assertIn("documents: 1", out)
        code, out = self.run_cli("terms", "--library", self.db, "--top", "3")
        self.assertIn("stamford", out)

    def test_kwic(self):
        code, out = self.run_cli("kwic", "stamford", "--library", self.db, "--width", "10")
        self.assertIn("[Stamford]", out)

    def test_quality_on_file(self):
        code, out = self.run_cli("quality", str(self.note))
        self.assertIn("Quality:", out)

    def test_diff_html_written(self):
        out = self.dir / "d.html"
        code, _ = self.run_cli("diff", str(self.note), "--html", str(out))
        self.assertEqual(code, 0)
        self.assertIn("<body", out.read_text())

    def test_convert_epub_and_jsonl(self):
        doc_id = corpus_tools and __import__("tfcc.library", fromlist=["Library"]).Library(self.db).list()[0]["id"]
        epub = self.dir / "b.epub"
        self.assertEqual(self.run_cli("convert", doc_id, "--format", "epub", "--out", str(epub), "--library", self.db)[0], 0)
        self.assertTrue(zipfile.is_zipfile(epub))
        code, out = self.run_cli("convert", doc_id, "--format", "jsonl", "--library", self.db)
        self.assertTrue(out.strip().startswith("{"))

    def test_validate_command(self):
        f = self.dir / "x.md"
        f.write_text("# A\n\n#### B\n")
        code, out = self.run_cli("validate", str(f))
        self.assertEqual(code, 2)
        self.assertIn("jumps", out)

    def test_config_example_and_bad_file(self):
        code, out = self.run_cli("config", "example")
        self.assertIn("citation_style", out)
        bad = self.dir / "bad.toml"
        bad.write_text('nope = 1\n')
        code, _ = self.run_cli("config", "show", "--file", str(bad))
        self.assertEqual(code, 1)

    def test_polish_refuses_remote_without_permission(self):
        cfg = self.dir / "c.toml"
        cfg.write_text('ollama_url = "http://model.example.com:11434"\n')
        doc_id = __import__("tfcc.library", fromlist=["Library"]).Library(self.db).list()[0]["id"]
        code, _ = self.run_cli("polish", doc_id, "--library", self.db, "--config", str(cfg))
        self.assertEqual(code, 1)

    def test_load_source_unknown_input(self):
        with self.assertRaises(Exception):
            cli.load_source("definitely not a source")


if __name__ == "__main__":
    unittest.main(verbosity=2)
