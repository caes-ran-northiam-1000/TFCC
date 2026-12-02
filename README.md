# TFCC Studio 2

Fetch text from YouTube, web pages and files. Clean it, format it, cite it, and
collect it into a searchable library or a batch corpus.

## Quick start

```bash
python -m unittest discover -s tests -p "test_*.py"      # 164 tests, no network, no Qt

python -m tfcc clean lecture.srt --format md             # clean a local file
python -m tfcc fetch "https://youtu.be/ID" --library lib.db --tag history
python -m tfcc library --library lib.db search "stamford bridge"
python -m tfcc cite <id> --style apa --library lib.db    # apa | mla | chicago | bibtex | ris | csl-json
python -m tfcc export urls.txt --out corpus --zip corpus.zip --workers 4 --interval 1
```

The default library is `~/.tfcc/library.db`. Importing the 1.x history:
`python -m tfcc library import-legacy history.json`.

## Layout

| Path | What it is |
|---|---|
| `tfcc/model.py` | `Block` and `Document`: text plus provenance (source, dates, licence, transcript type, history). |
| `tfcc/pipeline.py` | Cleaning stages, presets, dedupe, sentence splitting, word-retention check. |
| `tfcc/sources/` | `youtube.py`; `article.py` (extraction chain: trafilatura, then stdlib, then readability); `web.py` (stdlib parser); `files.py` (txt, md, srt, vtt, html, docx, pdf). |
| `tfcc/library.py` | SQLite store: dedupe by content, full-text search, tags, collections, legacy import. |
| `tfcc/render.py` | Markdown with front matter, timestamp footnotes, TOC, citation; plain text; stable filenames. |
| `tfcc/citations.py` | APA, MLA, Chicago; BibTeX, RIS, CSL-JSON; missing fields flagged, not guessed. |
| `tfcc/web_access.py` | HTTP cache with ETag and Last-Modified; robots.txt rules. |
| `tfcc/corpus.py` | Batch: URL lists, sitemaps, folders; resumable manifest; per-domain rate limit; retries. |
| `tfcc/polish.py` | Optional model step with a word-drift guard. Off by default. |
| `tfcc/cli.py` | Command line for all of the above. |
| `tfcc_core.py` | The 1.x API, kept so the Qt app still runs. Re-exports the pipeline. |
| `transcript_cleaner.py` | The 1.x Qt app. Not yet moved onto `tfcc` (Phase 7). |

## Decisions I made (change any of these)

You didn't answer the five questions, so these are defaults:

- **Use:** personal and research use. Citations are generated, and missing fields are flagged.
- **Source priority:** YouTube, web and local files are all supported at the same level.
- **Citation style:** APA 7 is the default. MLA 9 and Chicago 17 are available.
- **LLM polish:** off. No model is bundled. Pass any `model(prompt, text)` callable; the CLI runs an identity model only.
- **Platform:** the code is pure Python and should run on Windows, macOS and Linux. CI is configured for all three, but I have only run it on Linux.

## What was tested here, and what wasn't

Tested (164 tests, all passing on Linux, Python 3.12):
- Cleaning, presets, dedupe, speakers, timing, golden outputs for the sample and SRT/VTT fixtures.
- Library: dedupe, search, tags, collections, delete, legacy import, concurrent writes.
- Sources: YouTube with fake transcript and metadata APIs; web with fake HTTP (cache, robots, paywall, boilerplate); a messy saved page through the stdlib parser; the extraction chain with fake trafilatura (success, empty, error, missing) and missing readability; SRT, VTT, Markdown, plain text, docx.
- Citations: APA, MLA and Chicago output, BibTeX, RIS and CSL-JSON, and missing-field flags.
- Batch: failures don't stop the batch, retries and backoff, resume, rate limits, zip export.
- Polish: the guard rejects invented or paraphrased text.
- CLI: clean, library, cite, export, error exits.

**Not tested here:**
- **Live network.** YouTube, oEmbed and web sites were not called. Only fakes were used.
- **youtube-transcript-api versions.** The code uses the documented shape. Check it against the version you install.
- **Qt app.** PySide6 is not installed here, so the app has only static checks. Phase 7 (the UI upgrades) is not started.
- **Optional libraries.** trafilatura (`from_trafilatura`), pysbd (`split_sentences`) and pymupdf4llm (`parse_pdf`) are wired in but have not been run.
- **Article extraction order:** trafilatura, then the stdlib parser, then readability-lxml. The extractor used is recorded in each document's history. Install trafilatura (`pip install trafilatura`) for best results.
- **trafilatura and readability were not run here.** The package index was unreachable, so the adapter is written against their documented APIs and tested with a fake module. Run `python -m tfcc fetch <an article URL>` once with trafilatura installed and check the output. The tested fallback path is the stdlib parser.

## Known limits

- SRT timing is not used for paragraph breaks. Only the YouTube path supplies pauses.
- A mid-sentence phrase like "a 3:16 minutes long" loses its duration phrase. This is the trade-off for removing caption counters.
- HH:MM:SS stamps are removed only at the start of a line.
- Robots: a robots.txt that cannot be reached is treated as a denial and retried later.
- Batch rate limits apply per domain, with a 1-second default. Raise `--interval` for polite crawling.

## Roadmap (not started)

- Phase 7: move the Qt app onto `tfcc`; library view, per-document diff, batch panel, command palette.
- Caption-level deduplication is in; semantic deduplication across documents is not.
- Punctuation restoration with a local model.
