"""Golden-file tests: cleaned output for fixed inputs must not change unintentionally.

To accept an intentional change, regenerate the files in golden/ and review the diff.
"""
import pathlib
import unittest

import _path  # noqa: F401
import tfcc_core as core

GOLDEN = pathlib.Path(_path.ROOT, "golden")
FIXTURES = GOLDEN / "fixtures"


def read(p):
    return pathlib.Path(p).read_text(encoding="utf-8")


class Golden(unittest.TestCase):
    def check(self, actual, expected_name):
        self.assertEqual(actual + "\n", read(GOLDEN / expected_name))

    def test_sample_markdown(self):
        self.check(core.clean_transcript(core.SAMPLE, keep_chapters=True, markdown=True),
                   "sample_markdown.md")

    def test_sample_plain(self):
        self.check(core.clean_transcript(core.SAMPLE, keep_chapters=True, markdown=False),
                   "sample_plain.txt")

    def test_srt_fixture(self):
        self.check(core.clean_transcript(read(FIXTURES / "lecture.srt"), markdown=True),
                   "lecture_srt.md")

    def test_vtt_fixture(self):
        self.check(core.clean_transcript(read(FIXTURES / "lecture_vtt.vtt")),
                   "lecture_vtt.txt")

    def test_no_words_lost_in_sample(self):
        """Word-retention check: cleaning may drop only timing and tag tokens."""
        import re
        raw_words = core.SAMPLE
        raw_words = core._TAG_RE.sub(" ", raw_words)
        raw_words = core._TIMESTAMP_RE.sub(" ", raw_words)
        raw_words = core._COUNTER_LINE_RE.sub(" ", raw_words)
        out = core.clean_transcript(core.SAMPLE)
        # Case-insensitive: capitalising a sentence start is not a lost word.
        src = [w.lower() for w in re.findall(r"[A-Za-z0-9']+", raw_words)]
        dst = [w.lower() for w in re.findall(r"[A-Za-z0-9']+", out)]
        self.assertEqual(src, dst)


if __name__ == "__main__":
    unittest.main(verbosity=2)
