"""Compatibility launcher for the archived TFCC 1.x Transcript Cleaner."""

import sys

from _archive.legacy import transcript_cleaner as _legacy


if __name__ == "__main__":
    raise SystemExit(_legacy.run(_legacy.TranscriptCleaner))

sys.modules[__name__] = _legacy
