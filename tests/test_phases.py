"""Tests for the phases added in TFCC Studio 2: model, sources, pipeline stages,
library, renderers, citations, batch, polish, and the command line."""

import json
import pathlib
import tempfile
import threading
import unittest
import zipfile

import _path  # noqa: F401
from tfcc import citations, cli, corpus, render
from tfcc.library import Library
from tfcc.model import Block, Document, content_hash, slugify
from tfcc.pipeline import (PRESETS, clean_document, dedupe_rolling, Line, retention,
                           split_sentences)
from tfcc.polish import NullModel, PolishRejected, polish_document, word_drift
from tfcc.sources import files, web, youtube
from tfcc.web_access import HttpCache, PermanentError, Robots, TransientError


def tmp():
    return pathlib.Path(tempfile.mkdtemp())


def doc(**kw):
    base = dict(title="Harald Hardrada", authors=["A. Historian"], source_url="https://example.com/a",
                source_type="web", source_name="example.com", retrieved="2026-12-03",
                published="2024-05-01", blocks=[Block("paragraph", "The king died at Stamford Bridge.")])
    base.update(kw)
    base.setdefault("raw_hash", content_hash(" ".join(b.text for b in base["blocks"])))
    return Document(**base)


# ---------------------------------------------------------------------------
class Model(unittest.TestCase):
    def test_round_trip(self):
        d = doc(tags=["viking"], blocks=[Block("heading", "Intro", level=2), Block("caption", "hi", start=3.5)])
        again = Document.from_dict(d.to_dict())
        self.assertEqual(again.blocks[1].start, 3.5)
        self.assertEqual(again.tags, ["viking"])

    def test_bad_kind_rejected(self):
        with self.assertRaises(ValueError):
            Block("poem", "x")

    def test_hash_ignores_formatting(self):
        self.assertEqual(content_hash("Hello  World"), content_hash("hello\nworld"))

    def test_slug_latin_and_non_latin(self):
        self.assertEqual(slugify("Harald Hardrada: The Last Viking!"), "harald-hardrada-the-last-viking")
        self.assertEqual(slugify("東京 の 歴史"), "東京-の-歴史")
        self.assertEqual(slugify("!!!"), "untitled")


# ---------------------------------------------------------------------------
class Pipeline(unittest.TestCase):
    def test_presets_exist(self):
        self.assertEqual(set(PRESETS), {"default", "youtube-auto", "lecture", "podcast", "article", "wikipedia", "wikipedia_auto_2", "code_auto_01", "news_auto_01", "recipe_auto_01", "procedure_auto_01"})

    def test_dedupe_removes_rolling_overlap(self):
        lines = [Line("the king marched north"), Line("marched north to York"), Line("to York and then")]
        out, removed = dedupe_rolling(lines)
        self.assertEqual(" ".join(l.text for l in out), "the king marched north to York and then")
        self.assertEqual(removed, 4)

    def test_dedupe_keeps_single_repeated_word(self):
        out, removed = dedupe_rolling([Line("they went home"), Line("home was far")])
        self.assertEqual(removed, 0)
        self.assertEqual(len(out), 2)

    def test_dedupe_drops_fully_repeated_cue(self):
        out, _ = dedupe_rolling([Line("alpha beta gamma"), Line("beta gamma")])
        self.assertEqual(len(out), 1)

    def test_dedupe_never_loses_a_distinct_word(self):
        src = ["one two three", "two three four", "three four five", "four five six"]
        out, removed = dedupe_rolling([Line(s) for s in src])
        words = " ".join(l.text for l in out).split()
        self.assertEqual(words, "one two three four five six".split())

    def test_retention_detects_loss(self):
        self.assertEqual(retention("a b c d".split(), "a b c d".split()), 1.0)
        self.assertAlmostEqual(retention("a b c d".split(), "a b".split()), 0.5)
        self.assertEqual(retention("A B".split(), "a b".split()), 1.0)  # case ignored

    def test_split_sentences_respects_abbreviations(self):
        out = split_sentences("He left at 3 p.m. for York. Then he rode on. Done.")
        self.assertIn("He left at 3 p.m. for York.", out)
        self.assertEqual(len(out), 3)

    def test_clean_document_keeps_timing_and_speakers(self):
        d = Document(source_type="file", transcript_type="Manual", blocks=[
            Block("caption", "Hello there.", start=1.0, speaker="Ann", anchor=0),
            Block("caption", "How are you.", start=3.0, speaker="Ann", anchor=1),
            Block("caption", "Fine thanks.", start=6.0, speaker="Bob", anchor=2)])
        clean_document(d, preset="default")
        paras = [b for b in d.blocks if b.kind == "paragraph"]
        self.assertEqual([p.speaker for p in paras], ["Ann", "Bob"])
        self.assertEqual(paras[0].start, 1.0)

    def test_clean_document_logs_stages_and_retention(self):
        d = Document(source_type="youtube", transcript_type="Auto-generated", blocks=[
            Block("caption", "the king marched north", start=0.0),
            Block("caption", "marched north to York", start=2.0)])
        clean_document(d, preset="youtube-auto")
        stages = [h["stage"] for h in d.history]
        self.assertIn("dedupe", stages)
        self.assertIn("retention", stages)
        self.assertTrue(d.text.startswith("The king marched north to York"))

    def test_manual_captions_not_deduped(self):
        d = Document(source_type="youtube", transcript_type="Manual", blocks=[
            Block("caption", "the king marched north"), Block("caption", "marched north to York")])
        clean_document(d, preset="youtube-auto")
        self.assertNotIn("dedupe", [h["stage"] for h in d.history])

    def test_non_caption_text_tidied(self):
        d = Document(blocks=[Block("paragraph", "Hello [music]  world"), Block("paragraph", "   ")])
        clean_document(d)
        self.assertEqual([b.text for b in d.blocks], ["Hello world"])


# ---------------------------------------------------------------------------
class Sources(unittest.TestCase):
    ARTICLE = ("<html><head><title>Old</title><meta property='og:title' content='Harald Hardrada'>"
               "<meta name='author' content='A. Historian'>"
               "<meta property='article:published_time' content='2024-05-01T10:00:00+00:00'>"
               "<meta property='og:site_name' content='History Site'></head><body>"
               "<nav><a>Home</a></nav><article><h1>Harald</h1><p>{body}</p>"
               "<p>Subscribe to our newsletter today.</p><p>Read more about it.</p></article>"
               "<footer>copyright</footer></body></html>")

    def test_web_article_metadata_and_boilerplate(self):
        html = self.ARTICLE.format(body=" ".join(["word"] * 60))
        d = web.parse_html(html, "https://example.com/a", retrieved="2026-12-03")
        self.assertEqual(d.title, "Harald Hardrada")
        self.assertEqual(d.authors, ["A. Historian"])
        self.assertEqual(d.published, "2024-05-01")
        self.assertEqual(d.source_name, "History Site")
        text = d.text
        self.assertNotIn("Subscribe", text)
        self.assertNotIn("Home", text)
        self.assertNotIn("copyright", text)

    def test_web_paywall_or_empty_page_raises(self):
        with self.assertRaises(web.ExtractionError):
            web.parse_html("<html><body><p>Subscribe to read this article.</p></body></html>")

    def test_srt_speakers_and_times(self):
        srt = "1\n00:00:01,000 --> 00:00:03,000\n<v Ann>Hello there.\n\n2\n00:01:04,500 --> 00:01:06,000\nSecond cue.\n"
        d = files.parse_caption_file(srt, "lecture.srt")
        self.assertEqual([(b.start, b.speaker) for b in d.blocks], [(1.0, "Ann"), (64.5, None)])

    def test_vtt_parses(self):
        vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nWelcome.\n"
        d = files.parse_caption_file(vtt, "a.vtt")
        self.assertEqual(d.blocks[0].text, "Welcome.")

    def test_markdown_headings_and_paragraphs(self):
        d = files.parse_markdown("# Title\n\nFirst para.\nSame para.\n\n## Part\n\nSecond.\n")
        self.assertEqual([b.kind for b in d.blocks], ["heading", "paragraph", "heading", "paragraph"])
        self.assertEqual(d.blocks[1].text, "First para. Same para.")

    def test_plain_text_detects_chapter_headings(self):
        d = files.parse_plain("Chapter 1: Stamford Bridge\n\nSome words.\n")
        self.assertEqual(d.blocks[0].kind, "heading")

    def test_docx_reads_headings_and_paragraphs(self):
        p = tmp() / "doc.docx"
        W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        body = (f'<w:document xmlns:w="{W}"><w:body>'
                '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Intro</w:t></w:r></w:p>'
                '<w:p><w:r><w:t>Hello </w:t></w:r><w:r><w:t>world.</w:t></w:r></w:p>'
                '</w:body></w:document>')
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("word/document.xml", body)
        d = files.load_file(p)
        self.assertEqual([(b.kind, b.text) for b in d.blocks],
                         [("heading", "Intro"), ("paragraph", "Hello world.")])

    def test_pdf_without_library_gives_clear_message(self):
        with self.assertRaises(files.UnsupportedFormat) as cm:
            files.parse_pdf(tmp() / "x.pdf")
        self.assertIn("pymupdf4llm", str(cm.exception))

    def test_youtube_document_from_snippets(self):
        snippets = [{"text": "hi there", "start": 0.0, "duration": 1.0}, {"text": " ", "start": 1.0}]
        d = youtube.document_from_snippets("dQw4w9WgXcQ", snippets, transcript_type="Manual",
                                           language="en", title="T", author="C", retrieved="2026-12-03")
        self.assertEqual(len(d.blocks), 1)
        self.assertEqual(d.source_url, "https://youtu.be/dQw4w9WgXcQ")
        self.assertEqual(d.authors, ["C"])


# ---------------------------------------------------------------------------
class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.lib = Library(tmp() / "lib.db")

    def test_dedupe_by_content(self):
        d1 = doc()
        d2 = doc(title="Same words, other title")
        d2.raw_hash = d1.raw_hash
        i1, new1 = self.lib.add(d1)
        i2, new2 = self.lib.add(d2)
        self.assertTrue(new1)
        self.assertFalse(new2)
        self.assertEqual(i1, i2)

    def test_get_round_trip_with_tags(self):
        i, _ = self.lib.add(doc())
        self.lib.tag(i, "history", "viking")
        got = self.lib.get(i)
        self.assertEqual(got.tags, ["history", "viking"])
        self.assertEqual(got.blocks[0].text, "The king died at Stamford Bridge.")

    def test_search_and_snippet(self):
        i, _ = self.lib.add(doc())
        hits = self.lib.search("stamford bridge")
        self.assertEqual(hits[0]["id"], i)
        self.assertIn("[Stamford]", hits[0]["snippet"])
        self.assertEqual(self.lib.search("missingword"), [])

    def test_search_survives_quotes_in_query(self):
        self.lib.add(doc())
        self.assertEqual(self.lib.search('"king"')[0]["title"], "Harald Hardrada")

    def test_collections_and_filters(self):
        i, _ = self.lib.add(doc())
        self.lib.add_to_collection("Norse", i)
        self.assertEqual([r["id"] for r in self.lib.list(collection="Norse")], [i])
        self.assertEqual(self.lib.list(tag="nothing"), [])
        self.assertEqual(self.lib.collections(), ["Norse"])

    def test_delete_removes_everything(self):
        i, _ = self.lib.add(doc())
        self.lib.tag(i, "x")
        self.assertTrue(self.lib.delete(i))
        self.assertEqual(self.lib.list(), [])
        self.assertEqual(self.lib.search("king"), [])

    def test_legacy_import_is_idempotent(self):
        legacy = tmp() / "history.json"
        legacy.write_text(json.dumps({"folders": {"Inbox": [
            {"id": "1", "title": "Essay", "original": "raw transcript words",
             "polished": "## Chapter 1\n\nClean prose here.", "url": "https://youtu.be/x",
             "citation": "cite", "created": "2026-12-02T10:00:00"}]}, "active": "Inbox"}))
        self.assertEqual(self.lib.import_legacy(legacy), {"added": 1, "skipped": 0})
        self.assertEqual(self.lib.import_legacy(legacy), {"added": 0, "skipped": 1})
        self.assertEqual(self.lib.list(tag="Inbox")[0]["title"], "Essay")

    def test_concurrent_adds_are_safe(self):
        errors = []

        def work(n):
            try:
                self.lib.add(doc(raw_hash="", blocks=[Block("paragraph", f"unique text {n}")]))
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=work, args=(n,)) for n in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(self.lib.list()), 20)


# ---------------------------------------------------------------------------
class Rendering(unittest.TestCase):
    def yt(self, **kw):
        return doc(source_url="https://youtu.be/dQw4w9WgXcQ", source_type="youtube",
                   source_name="History Channel", licence="Standard YouTube License",
                   blocks=[Block("heading", "Chapter 1", level=2),
                           Block("paragraph", "The king died.", start=754.0, speaker="Ann")], **kw)

    def test_front_matter_fields(self):
        out = render.render_markdown(self.yt(tags=["viking"]), citation_style=None)
        self.assertTrue(out.startswith("---\n"))
        for key in ("title:", "source:", "published:", "retrieved:", "licence:", "tags:",
                    "word_count:", "reading_time:"):
            self.assertIn(key, out)

    def test_timestamp_footnote_links(self):
        out = render.render_markdown(self.yt(), citation_style=None)
        self.assertIn("[^1] **Ann:** The king died.", out)
        self.assertIn("[^1]: [12:34](https://youtu.be/dQw4w9WgXcQ?t=754)", out)

    def test_citation_section_present(self):
        out = render.render_markdown(doc(), citation_style="apa")
        self.assertIn("## Citation", out)

    def test_toc_only_for_long_documents(self):
        short = render.render_markdown(self.yt(), citation_style=None)
        self.assertNotIn("## Contents", short)
        long_blocks = [Block("heading", f"Part {i}", level=2) for i in range(3)] + \
                      [Block("paragraph", " ".join(["word"] * 1600))]
        out = render.render_markdown(doc(blocks=long_blocks), citation_style=None)
        self.assertIn("## Contents", out)

    def test_plain_text_has_no_markdown_syntax(self):
        out = render.render_text(self.yt(), citation_style="apa", timestamps=True, width=30)
        for token in ("**", "##", "[^", "]("):
            self.assertNotIn(token, out)
        self.assertIn("Title: Harald Hardrada", out)
        self.assertIn("[12:34] Ann: The king died.", out)

    def test_plain_text_wraps(self):
        long = doc(blocks=[Block("paragraph", " ".join(["word"] * 40))])
        for line in render.render_text(long, width=40, citation_style=None).split("\n"):
            if line.startswith("word"):
                self.assertLessEqual(len(line), 40)

    def test_stable_filename(self):
        name = render.stable_filename(self.yt(published="2024-05-01"))
        self.assertEqual(name, "2024-05-01_history-channel_harald-hardrada.md")
        undated = render.stable_filename(doc(published="", source_name=""), "txt")
        self.assertTrue(undated.startswith("2026-12-03_"))
        self.assertTrue(undated.endswith(".txt"))

    def test_stable_filename_file_source_drops_extension(self):
        d = doc(source_type="file", source_name="essay.md", published="")
        self.assertIn("_essay_", render.stable_filename(d))
        self.assertNotIn("md-", render.stable_filename(d))


# ---------------------------------------------------------------------------
class Citing(unittest.TestCase):
    def test_apa_known_fields(self):
        text, missing = citations.format_citation(doc(), "apa")
        self.assertEqual(text, "A. Historian. (2024, May 1). Harald Hardrada. example.com. https://example.com/a")
        self.assertEqual(missing, [])

    def test_missing_fields_flagged_not_guessed(self):
        text, missing = citations.format_citation(doc(authors=[], published="", source_url=""), "apa")
        self.assertIn("[author unknown]", text)
        self.assertIn("(n.d.)", text)
        self.assertEqual(set(missing), {"author", "date", "url"})

    def test_youtube_transcript_marked(self):
        d = doc(source_type="youtube", source_name="Channel", authors=[])
        text, _ = citations.format_citation(d, "apa")
        self.assertIn("[Video transcript]", text)
        self.assertIn("Channel.", text)

    def test_mla_and_chicago_shapes(self):
        mla, _ = citations.format_citation(doc(), "mla")
        self.assertIn('"Harald Hardrada."', mla)
        self.assertIn("Accessed 3 Dec. 2026.", mla)
        chi, _ = citations.format_citation(doc(), "chicago")
        self.assertIn("May 1, 2024.", chi)
        self.assertIn("Accessed December 3, 2026.", chi)

    def test_unknown_style_rejected(self):
        with self.assertRaises(ValueError):
            citations.format_citation(doc(), "not-a-style")

    def test_bibtex_escapes_and_key(self):
        out = citations.export_bibtex(doc(title="Braces {here}"))
        self.assertIn("\\{here\\}", out)
        self.assertTrue(out.startswith("@misc{"))

    def test_ris_structure(self):
        out = citations.export_ris(doc())
        self.assertTrue(out.startswith("TY  - ELEC"))
        self.assertTrue(out.endswith("ER  - "))
        self.assertIn("PY  - 2024/05/01", out)

    def test_csl_json_dates(self):
        item = citations.export_csl(doc())
        self.assertEqual(item["issued"], {"date-parts": [[2024, 5, 1]]})
        self.assertEqual(item["author"], [{"literal": "A. Historian"}])
        self.assertNotIn("issued", citations.export_csl(doc(published="")))

    def test_bibliography_sorted_and_flagged(self):
        a = doc(title="B", authors=["Zed"])
        b = doc(title="A", authors=["Amy"], published="")
        out = citations.bibliography([a, b], "apa")
        self.assertLess(out.index("Amy"), out.index("Zed"))
        self.assertIn("[missing: date]", out)


# ---------------------------------------------------------------------------
class FakeWeb:
    """Serves canned responses by URL. Records every call."""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, url, headers):
        self.calls.append((url, dict(headers)))
        r = self.responses[url]
        if isinstance(r, Exception):
            raise r
        return r


class WebAccess(unittest.TestCase):
    def test_cache_stores_then_revalidates(self):
        url = "https://example.com/a"
        fake = FakeWeb({url: (200, {"etag": '"v1"'}, b"body")})
        cache = HttpCache(tmp(), opener=fake)
        self.assertEqual(cache.get(url), (b"body", False))
        fake.responses[url] = (304, {}, b"")
        self.assertEqual(cache.get(url), (b"body", True))
        self.assertEqual(fake.calls[1][1].get("If-None-Match"), '"v1"')

    def test_status_mapping(self):
        cache = HttpCache(tmp(), opener=FakeWeb({"u1": (429, {}, b""), "u2": (403, {}, b""),
                                                 "u3": (404, {}, b""), "u4": (503, {}, b"")}))
        with self.assertRaises(TransientError):
            cache.get("u1")
        with self.assertRaises(PermanentError):
            cache.get("u2")
        with self.assertRaises(PermanentError):
            cache.get("u3")
        with self.assertRaises(TransientError):
            cache.get("u4")

    def test_robots_disallow_and_allow(self):
        robots_txt = b"User-agent: *\nDisallow: /private/\n"
        fake = FakeWeb({"https://site.test/robots.txt": (200, {}, robots_txt)})
        r = Robots(opener=fake)
        self.assertFalse(r.allowed("https://site.test/private/x"))
        self.assertTrue(r.allowed("https://site.test/public/x"))
        self.assertEqual(len(fake.calls), 1, "robots.txt fetched once per site")

    def test_robots_403_denies_everything(self):
        r = Robots(opener=FakeWeb({"https://locked.test/robots.txt": (403, {}, b"")}))
        self.assertFalse(r.allowed("https://locked.test/anything"))

    def test_robots_404_allows(self):
        r = Robots(opener=FakeWeb({"https://open.test/robots.txt": (404, {}, b"")}))
        self.assertTrue(r.allowed("https://open.test/anything"))


class Batch(unittest.TestCase):
    def setUp(self):
        self.dir = tmp()

    def manifest(self):
        return corpus.Manifest(self.dir / "out" / "manifest.json")

    def test_plan_inputs_variants(self):
        urls = self.dir / "urls.txt"
        urls.write_text("# comment\nhttps://a.test/1\n\nhttps://a.test/2\n")
        self.assertEqual(corpus.plan_inputs(str(urls)), ["https://a.test/1", "https://a.test/2"])
        sm = self.dir / "sitemap.xml"
        sm.write_text("<urlset><url><loc>https://a.test/x</loc></url></urlset>")
        self.assertEqual(corpus.plan_inputs(str(sm)), ["https://a.test/x"])
        folder = self.dir / "docs"
        folder.mkdir()
        (folder / "a.txt").write_text("hi")
        self.assertEqual(len(corpus.plan_inputs(str(folder))), 1)

    def test_failures_do_not_stop_batch_and_are_reported(self):
        def fetcher(item):
            if "bad" in item:
                raise PermanentError("HTTP 403: access denied")
            return doc(source_url=item, raw_hash=content_hash(item),
                       blocks=[Block("paragraph", f"text for {item}")])

        inputs = ["https://x.test/good1", "https://x.test/bad", "https://x.test/good2"]
        m = self.manifest()
        report = corpus.run_batch(inputs, manifest=m, fetcher=fetcher, out_dir=self.dir / "out",
                                  workers=1, interval=0, sleep=lambda s: None)
        self.assertEqual((report.done, report.failed), (2, 1))
        index = (self.dir / "out" / "index.md").read_text()
        self.assertIn("access denied", index)
        self.assertIn("## Documents", index)

    def test_on_saved_runs_after_output_and_manifest_are_committed(self):
        item = "https://x.test/saved"
        out = self.dir / "out"
        manifest = self.manifest()
        observed = []

        def on_saved(saved_item, saved_doc):
            entry = manifest.entries[saved_item]
            observed.append((saved_item, saved_doc.title,
                             (out / entry.output).exists(), entry.status))

        report = corpus.run_batch(
            [item], manifest=manifest,
            fetcher=lambda value: doc(
                source_url=value, raw_hash=content_hash(value),
                blocks=[Block("paragraph", "saved transcript")]),
            out_dir=out, workers=1, interval=0, on_saved=on_saved,
            sleep=lambda _seconds: None)
        self.assertEqual(report.done, 1)
        self.assertEqual(observed, [(item, "Harald Hardrada", True, "done")])

    def test_transient_errors_retry_with_backoff(self):
        attempts = {"n": 0}
        sleeps = []

        def flaky(item):
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise TransientError("timeout")
            return doc(raw_hash=content_hash(item), blocks=[Block("paragraph", "ok words here")])

        m = self.manifest()
        report = corpus.run_batch(["https://x.test/a"], manifest=m, fetcher=flaky,
                                  out_dir=self.dir / "out", workers=1, interval=0,
                                  retries=3, backoff=2.0, sleep=sleeps.append)
        self.assertEqual(report.done, 1)
        self.assertEqual(attempts["n"], 3)
        self.assertEqual(sleeps, [2.0, 4.0])

    def test_gives_up_after_retries(self):
        def always(item):
            raise TransientError("503")

        m = self.manifest()
        report = corpus.run_batch(["https://x.test/a"], manifest=m, fetcher=always,
                                  out_dir=self.dir / "out", workers=1, interval=0,
                                  retries=2, sleep=lambda s: None)
        self.assertEqual(report.failed, 1)
        self.assertIn("gave up after 3 attempts", report.failures[0][1])

    def test_resume_skips_done_items(self):
        calls = []

        def fetcher(item):
            calls.append(item)
            return doc(raw_hash=content_hash(item), blocks=[Block("paragraph", "words")])

        inputs = ["https://x.test/a", "https://x.test/b"]
        out = self.dir / "out"
        corpus.run_batch(inputs[:1], manifest=self.manifest(), fetcher=fetcher, out_dir=out,
                         workers=1, interval=0, sleep=lambda s: None)
        report = corpus.run_batch(inputs, manifest=self.manifest(), fetcher=fetcher, out_dir=out,
                                  workers=1, interval=0, sleep=lambda s: None)
        self.assertEqual(calls, ["https://x.test/a", "https://x.test/b"])
        self.assertEqual(report.skipped, 1)

    def test_corrupt_manifest_moved_aside(self):
        out = self.dir / "out"
        out.mkdir()
        (out / "manifest.json").write_text("{broken")
        m = corpus.Manifest(out / "manifest.json")
        self.assertEqual(m.entries, {})
        self.assertTrue(list(out.glob("manifest.corrupt-*.json")))

    def test_rate_limit_spaces_same_domain(self):
        now = [0.0]
        sleeps = []
        lim = corpus.DomainLimiter(2.0, clock=lambda: now[0], sleep=lambda s: (sleeps.append(s), now.__setitem__(0, now[0] + s)))
        lim.wait("a.test")
        lim.wait("a.test")
        lim.wait("a.test")
        self.assertEqual(sleeps, [2.0, 2.0])
        lim.wait("b.test")
        self.assertEqual(sleeps, [2.0, 2.0])  # other domain not delayed

    def test_zip_export_contains_outputs(self):
        m = self.manifest()
        corpus.run_batch(["https://x.test/a"], manifest=m,
                         fetcher=lambda i: doc(raw_hash=content_hash(i), blocks=[Block("paragraph", "words")]),
                         out_dir=self.dir / "out", workers=1, interval=0, sleep=lambda s: None)
        z = corpus.export_zip(self.dir / "out", self.dir / "corpus.zip")
        with zipfile.ZipFile(z) as zf:
            names = zf.namelist()
        self.assertIn("index.md", names)
        self.assertTrue(any(n.endswith(".md") and n != "index.md" for n in names))


# ---------------------------------------------------------------------------
class Polish(unittest.TestCase):
    def test_identity_model_passes(self):
        out = polish_document(doc(), NullModel())
        self.assertEqual(out.blocks[0].text, doc().blocks[0].text)
        self.assertEqual(out.history[-1]["model"], "null")

    def test_punctuation_only_change_accepted(self):
        model = lambda prompt, text: text[0].upper() + text[1:] + "."
        out = polish_document(doc(blocks=[Block("paragraph", "the king died")]), model)
        self.assertEqual(out.blocks[0].text, "The king died.")
        self.assertEqual(out.history[-1]["blocks_changed"], 1)

    def test_invented_words_rejected(self):
        model = lambda prompt, text: text + " and then he rode to London with a great army"
        with self.assertRaises(PolishRejected):
            polish_document(doc(blocks=[Block("paragraph", "the king died at a river " * 3)]), model)

    def test_paraphrase_rejected(self):
        model = lambda prompt, text: "A monarch perished somewhere far away from home"
        with self.assertRaises(PolishRejected):
            polish_document(doc(), model)

    def test_empty_output_rejected(self):
        with self.assertRaises(PolishRejected):
            polish_document(doc(), lambda p, t: "   ")

    def test_word_drift_bounds(self):
        self.assertEqual(word_drift("a b c", "A, B. C!"), 0.0)
        self.assertEqual(word_drift("a b", "x y"), 1.0)

    def test_original_document_not_mutated(self):
        original = doc(blocks=[Block("paragraph", "the king died")])
        polish_document(original, lambda p, t: "The king died.")
        self.assertEqual(original.blocks[0].text, "the king died")


# ---------------------------------------------------------------------------
class CommandLine(unittest.TestCase):
    def setUp(self):
        self.dir = tmp()
        self.note = self.dir / "notes.txt"
        self.note.write_text("Chapter 1: Stamford Bridge\n\nThe king marched north. He fought at Stamford Bridge.\n")
        self.db = str(self.dir / "lib.db")

    def run_cli(self, *argv):
        import contextlib
        import io

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main(list(argv))
        return code, buf.getvalue()

    def test_clean_to_file(self):
        out = self.dir / "clean.md"
        code, _ = self.run_cli("clean", str(self.note), "--out", str(out))
        self.assertEqual(code, 0)
        self.assertIn("## Chapter 1", out.read_text())

    def test_library_add_search_cite(self):
        self.assertEqual(self.run_cli("library", "--library", self.db, "add", str(self.note))[0], 0)
        _, found = self.run_cli("library", "--library", self.db, "search", "stamford")
        self.assertIn("notes", found)
        doc_id = Library(self.db).list()[0]["id"]
        _, cite = self.run_cli("cite", doc_id, "--style", "apa", "--library", self.db)
        self.assertIn("notes", cite)
        _, bib = self.run_cli("cite", doc_id, "--style", "bibtex", "--library", self.db)
        self.assertTrue(bib.startswith("@misc{"))

    def test_cite_unknown_id_fails_cleanly(self):
        code, _ = self.run_cli("cite", "nope", "--library", self.db)
        self.assertEqual(code, 1)

    def test_batch_export_from_folder(self):
        folder = self.dir / "inbox"
        folder.mkdir()
        (folder / "a.txt").write_text("First paragraph words.\n")
        (folder / "b.md").write_text("# B\n\nSecond.\n")
        out = self.dir / "corpus"
        code, text = self.run_cli("export", str(folder), "--out", str(out), "--interval", "0",
                                  "--workers", "2", "--zip", str(self.dir / "c.zip"))
        self.assertEqual(code, 0)
        self.assertIn("done 2", text)
        self.assertTrue((out / "index.md").exists())
        self.assertTrue((self.dir / "c.zip").exists())

    def test_polish_flag_runs_null_model(self):
        code, _ = self.run_cli("fetch", str(self.note), "--polish", "--format", "txt")
        self.assertEqual(code, 0)

    def test_fetch_failure_has_nonzero_exit(self):
        code, _ = self.run_cli("fetch", str(self.dir / "missing.docx"))
        self.assertNotEqual(code, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
