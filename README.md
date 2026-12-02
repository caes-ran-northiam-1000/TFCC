# TFCC Studio

**T**ranscript **F**etch, **C**lean and **C**ite. Fetch a YouTube transcript,
reflow it into readable text, and produce a citation block.

## Layout

| File | Purpose |
|---|---|
| `tfcc_core.py` | Qt-free logic: cleaning, subtitle handling, caption selection, citations, history storage. |
| `transcript_cleaner.py` | The Qt app. Imports `tfcc_core`. |
| `tests/` | Unit, window-logic, golden-file and static tests (72). |
| `golden/` | Expected output for fixed inputs, plus SRT and VTT fixtures. |

## Running

```bash
# Tests (no Qt or network needed)
python -m unittest discover -s tests -p "test_*.py"

# App (needs PySide6, youtube-transcript-api, and rama_shell_v4)
pip install PySide6 youtube-transcript-api
RAMA_SHELL_SRC=/path/to/folder/containing/rama_shell_v4 python transcript_cleaner.py
```

`rama_shell_v4` is not part of this project. Set `RAMA_SHELL_SRC` to its folder,
or place it beside `transcript_cleaner.py`.

## Review status

Each item from the review, and where it is now.

### Correctness and data loss
| Item | Status |
|---|---|
| Corrupt `history.json` silently overwritten | Fixed. The bad file is moved to `history.corrupt-<time>.json`. If it cannot be moved, saves are refused and the reason is shown. Tested. |
| Clicking a note then pasting new text overwrote that note | Fixed. Changed input creates a new note. Clean with no open note now saves. Tested. |
| Timestamp regex deleted real content (`3:1`, `10:30`, `John 3:16`) | Fixed. Counters need a spoken unit. Tested. |
| `HH:MM:SS` and SRT/VTT output garbled | Fixed. Cue lines, cue numbers, WEBVTT header and leading `HH:MM:SS` are removed. Tested with golden fixtures. |
| Fallback comment said "any language" but used the English default | Fixed. Manual English, then auto English, then any language, with manual preferred. Tested with fake listings; see limits. |
| Citation date always `n.d.` | Fixed. Dates are not scraped; the date is `Unknown` and the year is `n.d.` (as the review suggested). |
| Citation timestamp always `[00:00:00]` | Fixed. Links are built from real caption start times. The section is left out when there are no times. Tested. |

### Output quality
| Item | Status |
|---|---|
| One wall of text per chapter | Fixed. Paragraphs break at sentence ends after 70 words, at a hard cap of 140 words, and at real pauses when timing is available. Tested. |
| Sentence capitalisation broke abbreviations | Fixed. `e.g.`, `U.S.`, `etc.`, and initials are skipped. Tested. |
| Some sound tags survived (`[inaudible]`, `[ Music ]`) | Fixed. Tested. |
| Prose starting "Chapter N" became a heading | Fixed. A heading needs a number and a separator, and is at most about 80 characters. Tested. |
| `keep_chapters` was dead | Fixed. A "Chapters" checkbox now controls it. |
| Markdown citation syntax in `.txt` output | Fixed. Output is converted to plain text. Toggling formats no longer duplicates the citation. Tested. |
| Sample typos (Hadrada, Harold, ears) | Fixed. |
| Expectation of "essay" output | Fixed. The output label and docstring now say it only reflows text. Punctuation is not restored. |

### UI and robustness
| Item | Status |
|---|---|
| Note delete has no confirmation | Fixed. Asks first. Not run (Qt). |
| Cancelling the fetch leaves the thread running; closing can crash | Fixed. The thread is not parented to the dialog, is cancelled on Cancel, and the window waits up to 15 s on close. Not run (Qt). |
| Fetch dialog left attached to the window | Fixed. The dialog is deleted after use. Not run (Qt). |
| `opacity` on the disabled button (unsupported in Qt stylesheets) | Fixed with real colours. Checked statically. |
| Delegate rebuilt documents on every paint | Fixed. Documents are cached by text, width, font and colour. Not run (Qt). |
| `setDefaultStyleSheet` had no effect on plain text | Fixed. Colour is applied to the characters. Not run (Qt). |
| `_save` had no error handling | Fixed. Errors go to the status bar; the in-memory change is kept. Tested. |
| Note IDs from the millisecond clock | Fixed with `uuid4`. Tested. |
| Animation object created on every toggle | Fixed. One animation, connected once. Not run (Qt). |
| Unused `radius` variables | Removed. |
| Fragile `sys.path` hack | Replaced with `RAMA_SHELL_SRC`. |
| Scraping YouTube HTML for metadata | Removed. oEmbed only. |

### Added while fixing
- Deleting a note now asks for confirmation.
- Toggling `.md` or Chapters re-cleans without saving a new note.
- Word-retention check on the sample (case-insensitive).

## Limits and what still needs a real run

- **Qt behaviour is not tested.** PySide6 was not available. The window logic is
  tested against the real method source with a fake window, and the Qt-only
  changes are checked by `tests/test_static.py`. Please run the app once and
  check: fetch, cancel a fetch, close during a fetch, delete a note, open and
  close the notes panel, and check the disabled Fetch button.
- **YouTube library APIs are not verified against a live install.**
  `choose_transcript` iterates the transcript list and calls `.fetch()` on a
  track. The tests use fakes that match the documented shape. Check these
  against your installed `youtube-transcript-api` version.
- **oEmbed was not called.** There is no network in the build environment.
- **SRT timing is not used for paragraph breaks.** Only the YouTube fetch path
  supplies times. `.srt` files are cleaned for text only.
- **Trade-off:** mid-sentence prose such as "a 3:16 minutes long" loses its
  duration phrase. Caption counters are the only common pattern that looks like
  this, so the rule was kept.
- **HH:MM:SS stamps are removed only at line starts.** A stamp mid-line is kept.

## Not in this pass

The second review document also contains a roadmap for the larger rework. These
are new features rather than review fixes, and were not started:

- Caption deduplication for rolling auto-captions (the review's biggest quality win)
- Sentence segmentation with pysbd or spaCy
- Punctuation restoration
- Optional LLM polish with a word-sequence guard
- YAML front matter, stable filenames, and a Markdown renderer driven by a document model
- Batch mode with a manifest, rate limits, retries and caching
- A headless CLI and UI upgrades (URL list, diff view, command palette)
