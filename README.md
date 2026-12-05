# TFCC Studio 2

Fetch text from YouTube, web pages and files. Clean it, format it, cite it, and
collect it into a searchable library or a batch corpus.

## Quick start

```bash
python -m unittest discover -s tests -p "test_*.py"      # 274 tests, offscreen Qt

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
| `tfcc/config.py` | Settings in `~/.tfcc/config.toml`. Unknown keys are reported, not ignored. |
| `tfcc/registry.py` | Source registry. Third-party packages add sites via the `tfcc.sources` entry-point group. |
| `tfcc/quality.py` | Per-document quality report with flags (low retention, missing metadata, little punctuation). |
| `tfcc/diffview.py` | Word-level diff of raw against cleaned text: text markers or HTML. |
| `tfcc/similarity.py` | Near-duplicate detection with word shingles and Jaccard similarity. |
| `tfcc/corpus_tools.py` | Corpus stats, term frequencies, keyword-in-context, JSONL datasets. |
| `tfcc/exporters.py` | EPUB 3 and DOCX writers (standard library). |
| `tfcc/models.py` | Ollama adapter for local polish. Refuses non-localhost hosts unless allowed. |
| `tfcc/validate.py` | Markdown checks: undefined footnotes, heading jumps, empty or broken links. |
| `tfcc/sources/ytdlp.py` | Captions from video sites via yt-dlp (optional). |
| `tfcc/sources/audio.py` | Speech-to-text via faster-whisper (optional). |
| `tfcc/session.py` | Qt-free studio helpers: fetch, clean, render, cite, diff, quality, export — shared by the GUI. |
| `studio.py` | TFCC Studio desktop app (PySide6 + rama_shell_v5): editor, library, document and batch pages. |
| `tfcc_core.py` | The 1.x API, kept so the old Qt app still runs. Re-exports the pipeline. |
| `_archive/legacy/transcript_cleaner.py` | The 1.x Qt app, archived after the 2.x `studio.py` became primary. |

## Desktop app

```bash
pip install PySide6 youtube-transcript-api
python studio.py
```

TFCC Studio is a multi-page app on `rama_shell_v5` and the `tfcc` engine:

- **Studio** (home): fetch a URL/file/feed or paste text, clean it, preview the
  rendered Markdown, copy or save. Fetches are saved to the library automatically.
- **Library**: full-text search (FTS5), collection filter, recent documents in
  the drawer.
- **Document**: rendered preview, raw-vs-cleaned diff, citation in APA/MLA/Chicago,
  quality report, stage history; export as md/txt/jsonl/epub/docx or BibTeX/RIS/CSL-JSON.
- **Batch**: URL lists, feeds, sitemaps and folders through `tfcc.corpus` with
  progress, per-domain rate limits and resumable manifests.
- **Settings** (Ctrl+,): cleaning preset, citation style, batch workers/interval,
  Ollama and Whisper options, library path; buttons to open the library folder
  and import the 1.x `history.json`.
- **Command palette** (Ctrl+K): every action above is registered, and typing
  also searches library documents — Enter opens the hit.
- **Sources** page: the fetch-source registry, including third-party plugins.
- **Research Desk**: projects (collections) with a topic-coverage matrix, gap
  terms, suggested reading order and anthology export.
- **Transcript Studio**: fetch a video/page URL and inspect chapters, speakers
  and timestamps before saving or polishing.
- **Citation Manager**: pick documents and copy/export citations in bulk.
- **Corpus Lab**: library statistics, top terms, KWIC and near-duplicates.
- **Automation**: watched folders, batch templates and serve-hook status.
- Fetches queue up when one is running; raw and cleaned panes scroll together;
  the Document page has reading-size/font controls, a Timestamps tab and a
  meta line with tags, topics and diff counts; the Library page edits tags and
  folders inline and offers the review queue; first run shows a short wizard.
- Drag files or URLs onto the window to fetch them; the cleaned pane is editable.
- The Document page can **Polish…** a document with a local Ollama model.

Engine additions since 2.2:

- Summaries, key phrases, topics and entities are extracted for every stored
  document (`tfcc/summarize.py`, `tfcc/topics.py`); `python -m tfcc summarize`,
  `topics`.
- `python -m tfcc watch DIR`: clean and file new files automatically.
- `python -m tfcc review`: documents not opened recently (read history is
  recorded when documents are opened).
- `python -m tfcc dupes --semantic`: embedding-based near-duplicates via a local
  Ollama embed model.
- `python -m tfcc export-set --format anki|obsidian|epub`: export a tag,
  collection or the whole library as study decks, vaults or anthologies.
- `python -m tfcc sync export|import|info DIR`: portable library bundles.
- `python -m tfcc serve` is no longer read-only: POST `/fetch` and `/webhook`
  ingest sources; `[[hooks]]` in config.toml run commands on tagged arrivals.
- Severe quality flags file documents into the `needs-review` collection.
- Citation styles APA, MLA, Chicago, **IEEE, Vancouver, Harvard**; BibTeX/RIS/CSL-JSON now carry DOI, arXiv and ISBN identifiers when found in the source.
- `python -m tfcc serve --port 8080`: read-only JSON API (`/docs`, `/search`, `/doc/<id>`, `/cite/<id>`) over the library.
- `python -m tfcc polish <id> --diff`: word-level diff of what polish changed.
- `studio.spec`: PyInstaller bundle for the desktop app.

Engine settings for the app live in its preferences; the CLI reads
`~/.tfcc/config.toml` (`python -m tfcc config example`).

## Commands added in 2.2

- `config show | example`: current settings, or a commented example file.
- `stats`, `terms`, `kwic TERM`, `dupes`: corpus statistics, frequent words, context search, near-duplicates.
- `diff FILE [--html out]`: what cleaning removed.
- `quality FILE | --id ID`: flags worth a second look.
- `convert ID --format md|txt|jsonl|epub|docx --out FILE`: export a library document.
- `polish ID`: polish with a local Ollama model. Localhost only unless `allow_remote_models = true`.
- `validate FILE.md`: structure checks for generated Markdown.
- `audio FILE`: transcribe media without captions (needs faster-whisper).
- Feeds: `export FEED.xml` takes RSS or Atom item links as the batch input.

## Decisions I made (change any of these)

You didn't answer the five questions, so these are defaults:

- **Use:** personal and research use. Citations are generated, and missing fields are flagged.
- **Source priority:** YouTube, web and local files are all supported at the same level.
- **Citation style:** APA 7 is the default. MLA 9 and Chicago 17 are available.
- **LLM polish:** off. No model is bundled. Pass any `model(prompt, text)` callable; the CLI runs an identity model only.
- **Local models:** Ollama on localhost is the only model path. Transcripts do not leave your machine by default.
- **Platform:** the code is pure Python and should run on Windows, macOS and Linux. CI is configured for all three, but I have only run it on Linux.

## What was tested here, and what wasn't

Tested (274 tests discovered with the current suite; 3 live or platform tests skipped by default):
- Cleaning, presets, dedupe, speakers, timing, golden outputs for the sample and SRT/VTT fixtures.
- Library: dedupe, search, tags, collections, delete, legacy import, concurrent writes.
- Sources: YouTube with fake transcript and metadata APIs; web with fake HTTP (cache, robots, paywall, boilerplate); a messy saved page through the stdlib parser; the extraction chain with fake trafilatura (success, empty, error, missing) and missing readability; SRT, VTT, Markdown, plain text, docx.
- Citations: APA, MLA and Chicago output, BibTeX, RIS and CSL-JSON, and missing-field flags.
- Batch: failures don't stop the batch, retries and backoff, resume, rate limits, zip export.
- Polish: the guard rejects invented or paraphrased text.
- CLI: clean, library, cite, export, error exits.

**Written but not run here** (these need packages or services I could not reach; each has a fake-input test for its logic):
- **yt-dlp** (`sources/ytdlp.py`): the subtitle choice and document building are tested. The yt-dlp call is not.
- **faster-whisper** (`sources/audio.py`): segment conversion is tested. Transcription is not.
- **Ollama** (`models.py`): the request and the localhost guard are tested with a fake server. A real model is not.
- **ftfy** (mojibake repair in `normalise_text`): wired in if installed, not run.
- **markdown-it-py** (`validate.check_with_markdown_it`): not run; the stdlib checks are used.
- **EPUB and DOCX**: checked for well-formed XML and structure. Not opened in an e-reader or Word. Please open one of each.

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

- Caption-level deduplication is in; semantic deduplication across documents is not.
- Punctuation restoration with a local model.
- Studio polish: transcript-language picker, batch tray notifications, Qt tests.

## Testing

- `python3 -m unittest discover -s tests` — full suite (no network, no Qt needed
  for the core tests; offscreen Qt smoke tests included).
- `TFCC_LIVE=1 python3 -m unittest tests.test_live` — live network tier
  (example.com, Wikipedia, CLI round-trip). Runs weekly in CI.
- Optional deps for extra paths: `pip install trafilatura readability-lxml
  citeproc-py citeproc-py-styles faster-whisper pymupdf4llm ftfy`.
  `citeproc-py` enables `tfcc.citations.render_csl()`; without it the function
  returns None and text citations are unaffected.
