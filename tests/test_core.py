import json
import pathlib
import tempfile
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest import mock

import _path  # noqa: F401  (sets sys.path)
import tfcc_core as core


class Timestamps(unittest.TestCase):
    def strip(self, s):
        return core._TIMESTAMP_RE.sub(" ", s)

    def test_real_counters_removed(self):
        for s in ["0:000 secondsOn the", "1:051 minute, 5 secondsIn battle",
                  "0:1717 seconds5 days", "1:141 minute, 14 secondsThen"]:
            self.assertNotRegex(self.strip(s), r"\d:\d", s)

    def test_scores_and_times_survive(self):
        self.assertIn("3:1", self.strip("Arsenal led 3:1"))
        out = self.strip("Meet at 10:30 in Room 5:20")
        self.assertIn("10:30", out)
        self.assertIn("5:20", out)
        self.assertIn("3:16", self.strip("John 3:16"))

    def test_secondary_is_not_eaten(self):
        self.assertIn("secondary", self.strip("3:16 secondary school"))

    def test_line_start_hms_removed_and_mid_line_kept(self):
        out = core.clean_transcript("00:01:23 Hello there\n00:01:30 world")
        self.assertNotIn("00:01", out)
        self.assertNotIn(":23", out)
        self.assertIn("Hello there", out)
        self.assertIn("10:30 in the morning", core.clean_transcript("10:30 in the morning"))


class SubtitleFiles(unittest.TestCase):
    def test_srt(self):
        srt = ("1\n00:00:01,000 --> 00:00:03,000\nWelcome to the show.\n\n"
               "2\n00:00:03,500 --> 00:00:05,000\nToday we talk history.\n")
        out = core.clean_transcript(srt)
        self.assertNotIn("-->", out)
        self.assertNotRegex(out, r"^\d+$", "cue numbers should be gone")
        self.assertIn("Welcome to the show.", out)
        self.assertIn("Today we talk history.", out)

    def test_vtt(self):
        vtt = ("WEBVTT\n\n00:00:01.000 --> 00:00:03.000 align:start\n"
               "Welcome to the show.\n")
        out = core.clean_transcript(vtt)
        self.assertNotIn("WEBVTT", out)
        self.assertNotIn("-->", out)
        self.assertEqual(out, "Welcome to the show.")


class SoundTags(unittest.TestCase):
    def test_tags_removed(self):
        for tag in ["[music]", "[ Music ]", "[Applause]", "[inaudible]",
                    "[ Laughter ]", "[Music playing softly]", "[background noise]"]:
            out = core.clean_transcript(f"we went home {tag} and slept")
            self.assertNotIn("[", out, tag)
            self.assertIn("we went home and slept", out.lower(), tag)  # first letter is now capitalised

    def test_unrelated_brackets_kept(self):
        self.assertIn("[sic]", core.clean_transcript("a spelling [sic] here"))


class Chapters(unittest.TestCase):
    def test_heading_becomes_markdown_heading(self):
        out = core.clean_transcript("Chapter 1: Stamford Bridge, 1066\nSome words.",
                                    markdown=True)
        self.assertTrue(out.startswith("## Chapter 1: Stamford Bridge, 1066"))

    def test_prose_starting_with_chapter_is_not_heading(self):
        prose = "Chapter 3 is where things went wrong for the whole team"
        out = core.clean_transcript(prose, markdown=True)
        self.assertNotIn("##", out)
        self.assertIn("Chapter 3 is where", out)

    def test_keep_chapters_false_drops_heading(self):
        out = core.clean_transcript("Chapter 2: He was not born fearless\nWords here.",
                                    keep_chapters=False)
        self.assertNotIn("Chapter 2", out)
        self.assertIn("Words here.", out)


class Paragraphs(unittest.TestCase):
    def test_breaks_at_sentence_end_after_threshold(self):
        sentence = "This is a sentence with plain words in it."  # 10 words
        text = "\n".join([sentence] * 20)  # 200 words, every line ends a sentence
        paras = core.clean_transcript(text).split("\n\n")
        self.assertGreater(len(paras), 1)
        for p in paras:
            self.assertLessEqual(len(p.split()), core.PARAGRAPH_HARD_WORDS + 10)

    def test_no_punctuation_still_breaks(self):
        text = "\n".join(["plain words with no punctuation at all here"] * 40)
        paras = core.clean_transcript(text).split("\n\n")
        self.assertGreater(len(paras), 1)

    def test_short_text_is_one_paragraph(self):
        self.assertNotIn("\n\n", core.clean_transcript("one line\nand another"))

    def test_gap_timing_breaks_paragraph_when_aligned(self):
        lines = ["alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau"] * 2
        segs = [
            {"text": lines[0], "start": 0.0, "duration": 2.0},
            {"text": lines[1], "start": 10.0, "duration": 2.0},  # 8s pause
        ]
        out = core.clean_transcript("\n".join(lines), segments=segs)
        self.assertIn("\n\n", out)

    def test_no_gap_break_without_pause(self):
        lines = ["alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau"] * 2
        segs = [
            {"text": lines[0], "start": 0.0, "duration": 2.0},
            {"text": lines[1], "start": 2.1, "duration": 2.0},
        ]
        self.assertNotIn("\n\n", core.clean_transcript("\n".join(lines), segments=segs))

    def test_misaligned_segments_are_ignored(self):
        lines = ["alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau"] * 2
        segs = [
            {"text": "something else entirely", "start": 0.0, "duration": 2.0},
            {"text": lines[1], "start": 50.0, "duration": 2.0},
        ]
        self.assertNotIn("\n\n", core.clean_transcript("\n".join(lines), segments=segs))


class Capitalisation(unittest.TestCase):
    def test_abbreviations_not_capitalised(self):
        self.assertIn("e.g. the", core.clean_transcript("such as e.g. the thing"))
        self.assertIn("U.S. and", core.clean_transcript("in the U.S. and beyond"))
        self.assertIn("etc. and", core.clean_transcript("cats, dogs, etc. and more"))

    def test_real_sentence_starts_capitalised(self):
        self.assertIn("He left. Then", core.clean_transcript("He left. then came back"))

    def test_initial_not_capitalised(self):
        self.assertIn("J. the", core.clean_transcript("signed by J. the king"))


class Normalisation(unittest.TestCase):
    def test_nbsp_and_zero_width_removed(self):
        self.assertEqual(core.normalise_text("a\u00a0b\u200bc"), "a bc")

    def test_nfc(self):
        self.assertEqual(core.normalise_text("e\u0301"), "\u00e9")


class Video(unittest.TestCase):
    def test_ids(self):
        for s in ["https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                  "https://youtu.be/dQw4w9WgXcQ",
                  "https://www.youtube.com/shorts/dQw4w9WgXcQ",
                  "dQw4w9WgXcQ"]:
            self.assertEqual(core.extract_video_id(s), "dQw4w9WgXcQ", s)

    def test_rejects_non_ids(self):
        self.assertIsNone(core.extract_video_id("not a video"))
        self.assertIsNone(core.extract_video_id(""))


class FakeTrack:
    def __init__(self, code, generated, snippets=None, fails=False):
        self.language_code = code
        self.is_generated = generated
        self._snippets = snippets or []
        self._fails = fails

    def fetch(self):
        return self._snippets


class FakeListing:
    def __init__(self, tracks):
        self._tracks = tracks

    def _find(self, codes, generated):
        for t in self._tracks:
            if t.is_generated == generated and t.language_code in codes:
                return t
        raise LookupError("no track")

    def find_transcript(self, codes):
        return self._find(codes, False)

    def find_generated_transcript(self, codes):
        return self._find(codes, True)

    def __iter__(self):
        return iter(self._tracks)


class TranscriptChoice(unittest.TestCase):
    def test_manual_english_preferred(self):
        t, kind = core.choose_transcript(FakeListing([
            FakeTrack("en", True), FakeTrack("en", False)]))
        self.assertEqual(kind, "Manual")
        self.assertFalse(t.is_generated)

    def test_auto_english_when_no_manual(self):
        t, kind = core.choose_transcript(FakeListing([FakeTrack("en", True)]))
        self.assertEqual(kind, "Auto-generated")

    def test_falls_back_to_any_language(self):
        # The original fallback called the library default, which is English only.
        t, kind = core.choose_transcript(FakeListing([
            FakeTrack("fr", True), FakeTrack("de", False)]))
        self.assertEqual(t.language_code, "de")
        self.assertEqual(kind, "Manual")

    def test_no_tracks_raises(self):
        with self.assertRaises(core.NoTranscriptError):
            core.choose_transcript(FakeListing([]))

    def test_iteration_failure_raises_cleanly(self):
        class Broken:
            def find_transcript(self, codes): raise LookupError
            def find_generated_transcript(self, codes): raise LookupError
        with self.assertRaises(core.NoTranscriptError):
            core.choose_transcript(Broken())


class Snippets(unittest.TestCase):
    def test_objects_and_dicts(self):
        objs = [SimpleNamespace(text="hi", start=1.0, duration=2.0)]
        dicts = [{"text": "hi", "start": 1.0, "duration": 2.0}]
        a = core.transcript_to_meta(objs, "dQw4w9WgXcQ")
        b = core.transcript_to_meta(dicts, "dQw4w9WgXcQ")
        self.assertEqual(a["segments"], b["segments"])
        self.assertEqual(a["text"], "hi")
        self.assertEqual(a["url"], "https://youtu.be/dQw4w9WgXcQ")


class Oembed(unittest.TestCase):
    def test_title_and_author(self):
        payload = json.dumps({"title": "A Talk", "author_name": "Channel"}).encode()
        meta = core.fetch_oembed("dQw4w9WgXcQ", http_get=lambda url: payload)
        self.assertEqual(meta, {"title": "A Talk", "author": "Channel"})

    def test_failure_gives_empty_fields(self):
        def boom(url): raise OSError("offline")
        self.assertEqual(core.fetch_oembed("dQw4w9WgXcQ", http_get=boom),
                         {"title": "", "author": ""})

    def test_requests_the_watch_url(self):
        seen = []
        core.fetch_oembed("dQw4w9WgXcQ", http_get=lambda u: seen.append(u) or b"{}")
        self.assertIn("watch%3Fv%3DdQw4w9WgXcQ", seen[0])


class Citations(unittest.TestCase):
    META = {
        "title": "Harald Hardrada", "author": "History Channel",
        "url": "https://youtu.be/dQw4w9WgXcQ", "publish_date": "",
        "transcript_type": "Auto-generated", "language": "en",
        "segments": [{"start": float(s), "text": "x", "duration": 1.0}
                     for s in range(0, 900, 30)],
    }

    def test_publish_date_unknown_gives_nd(self):
        out = core.build_citation(self.META, access_date="2026-12-03")
        self.assertIn("Publication Date:** Unknown", out)
        self.assertIn("(n.d.)", out)

    def test_iso_date_gives_year(self):
        out = core.build_citation({**self.META, "publish_date": "2024-05-01"})
        self.assertIn("(2024)", out)

    def test_timestamp_references_are_real(self):
        out = core.build_citation(self.META)
        self.assertIn("[0:00](https://youtu.be/dQw4w9WgXcQ?t=0)", out)
        self.assertIn("?t=870", out)  # last caption start in the fixture
        self.assertNotIn("00:00:00", out)  # the old hardcoded reference

    def test_no_segments_no_timestamp_section(self):
        out = core.build_citation({**self.META, "segments": []})
        self.assertNotIn("Timestamp Reference", out)

    def test_plain_text_has_no_markdown(self):
        plain = core.citation_for_format(core.build_citation(self.META), markdown=False)
        for token in ["**", "](", "# ", "*Harald"]:
            self.assertNotIn(token, plain)
        self.assertIn("Source: Harald Hardrada", plain)
        self.assertIn("https://youtu.be/dQw4w9WgXcQ?t=0", plain)

    def test_markdown_kept_when_requested(self):
        self.assertIn("**Source:**", core.citation_for_format(core.build_citation(self.META), True))

    def test_empty_citation(self):
        self.assertEqual(core.citation_for_format("", False), "")


class HistoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = pathlib.Path(tempfile.mkdtemp())
        self.path = self.dir / "history.json"

    def test_corrupt_file_moved_aside_and_kept(self):
        original = '{"folders": {"Inbox": [{"title": "Essay", "original": "saved'
        self.path.write_text(original, encoding="utf-8")
        store = core.HistoryStore(self.path)
        store.create_folder("Work")
        backups = list(self.dir.glob("history.corrupt-*.json"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), original)
        self.assertIsNotNone(store.backup_path)
        self.assertFalse(store.read_only)

    def test_refuses_to_overwrite_if_backup_fails(self):
        original = '{"folders": {"Inbox": [{"title": "Essay"'
        self.path.write_text(original, encoding="utf-8")
        with mock.patch.object(pathlib.Path, "replace", side_effect=OSError("locked")):
            store = core.HistoryStore(self.path)
            self.assertTrue(store.read_only)
            self.assertIn("could not be moved aside", store.save_error)
            self.assertFalse(store.create_folder("Work") and store._save())
        self.assertEqual(self.path.read_text(encoding="utf-8"), original)

    def test_save_failure_reported_not_raised(self):
        store = core.HistoryStore(self.path)
        with mock.patch.object(pathlib.Path, "write_text", side_effect=PermissionError("denied")):
            self.assertTrue(store.create_folder("Work"))  # in-memory change still applied
        self.assertIn("denied", store.save_error)
        store.create_folder("Other")  # a later successful save clears the error
        self.assertEqual(store.save_error, "")

    def test_valid_file_loads_without_backup(self):
        good = {"folders": {"Inbox": [{"id": "1", "title": "Essay"}]}, "active": "Inbox"}
        self.path.write_text(json.dumps(good), encoding="utf-8")
        store = core.HistoryStore(self.path)
        self.assertEqual(store.notes("Inbox")[0]["title"], "Essay")
        self.assertEqual(list(self.dir.glob("*.corrupt-*.json")), [])

    def test_missing_file_starts_fresh(self):
        self.assertEqual(core.HistoryStore(self.dir / "new.json").folders, ["Inbox"])

    def test_note_ids_do_not_collide(self):
        store = core.HistoryStore(self.path)
        ids = {store.add_note("Inbox", f"t{i}", "p")["id"] for i in range(500)}
        self.assertEqual(len(ids), 500)

    def test_note_targets_input(self):
        self.assertTrue(core.note_targets_input("essay", "  essay\n"))
        self.assertFalse(core.note_targets_input("essay", "other"))
        self.assertFalse(core.note_targets_input(None, "anything"))


class SampleText(unittest.TestCase):
    def test_typos_fixed(self):
        self.assertIn("Harald Hardrada", core.SAMPLE)
        self.assertIn("English earls", core.SAMPLE)
        self.assertNotIn("Hadrada", core.SAMPLE.replace("Hardrada", ""))
        self.assertNotIn("English ears", core.SAMPLE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
