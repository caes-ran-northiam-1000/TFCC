# Changelog

## 2.4.2 — deferred review items

- `retention()` is O(n) (Counter overlap, was quadratic SequenceMatcher).
- Inline caption markup stripped: VTT `<c>`/`<v>`/`<lang>`/timestamps, SRT
  `{\an8}` overrides.
- Encoding: `read_text_auto` (BOM/UTF-16/cp1252) for local files;
  `HttpCache.get_with_meta` returns the declared charset.
- `Block.end` populated for SRT/VTT cues, YouTube (start+duration) and Whisper
  segments; `join_paragraphs` carries paragraph end times.
- web parser: `<br>` no longer glues words, table cells (`td`/`th`) become
  blocks, `<pre>` keeps line breaks.
- Config keys wired: `default_preset`, `citation_style`, `output_format`,
  `workers`, `interval`, `retries`, `whisper_model`, `extractors` are now
  resolved from config.toml across clean/fetch/cite/convert/export/audio/library.
- `fetch_any` no longer NameErrors and only falls back to pasted text for
  non-URL/path input; CLI `main()` catches errors without raw tracebacks.
- Library uses WAL mode; `update()` snapshots the previous version into a new
  `revisions` table (`revisions_of()`).
- `citations.render_csl()` renders via optional citeproc-py, degrading to None.
- `tests/test_live.py`: network-gated live tier (`TFCC_LIVE=1`).

## 2.4.1 — review fixes

- `Block.to_dict` keeps `start=0.0` and `anchor=0` (first timestamp no longer lost
  on a library round trip); `from_dict` tolerates unknown fields.
- `library.search` applies its limit after collapsing blocks to documents.
- `registry.reset()` actually clears registrations.
- `term_frequencies` handles curly apostrophes (don’t, isn’t).
- `export_zip` skips hidden files/dirs (`.http-cache` no longer bundled);
  sitemap `<loc>` URLs are HTML-unescaped.
- `gap_seconds` preset is honoured; `video` source type gets the dedupe preset.
- `_ymd` rejects impossible dates; BibTeX joins authors with "and"; `_site`
  returns "YouTube" for YouTube docs; boilerplate filter no longer eats
  paragraphs that merely mention "cookie".
- CLI uses `library_path` from config; robots.txt is fetched once per process
  instead of per page; `__version__` is 2.4.0; Python floor is 3.11 (tomllib).

## 2.4.0 — workspaces
## 2.4.0 — workspaces

Five new pages in the Studio app, plus their backends:

- **Research Desk** (`tfcc/projects.py`): projects are collections; topic-by-
  document coverage matrix, gap terms (covered by <2 docs), suggested reading
  order, EPUB anthology export.
- **Transcript Studio**: media-first page — fetch a video/page URL, see
  chapters, per-speaker block counts, timestamps; save, polish or open.
- **Citation Manager**: checkbox document picker, bulk APA/MLA/Chicago or
  BibTeX/RIS/CSL-JSON copy/export.
- **Corpus Lab**: corpus stats, top terms, KWIC search and near-duplicate
  report over the whole library (`corpus_tools`, `similarity`).
- **Automation Hub** (`tfcc/automation.py`): watched folders (library `state`
  table), scan-on-demand, batch setting templates that load into the Batch
  page, and a read-out of configured serve hooks.
- `Library` gains a `state` key-value table (`kv_get/kv_set/kv_all/kv_delete`).

## 2.3.0

- Summaries and topics: `tfcc summarize`, `tfcc topics`; every stored document is
  annotated with an extractive summary, key phrases, topics and entities
  (`tfcc/summarize.py`, `tfcc/topics.py`).
- Semantic duplicate detection: `tfcc dupes --semantic` embeds documents with a
  local Ollama model (`tfcc.models.OllamaEmbedder`, `similarity.semantic_duplicates`).
- Quality gating: severe flags (low retention, empty doc) file the document into
  the `needs-review` collection on ingest — CLI, batch and the app.
- Watch folder: `tfcc watch DIR` cleans and files new files, resumable via
  `.tfcc-watch.json`; also available as a Studio action.
- Reading history: `record_read`/`review_queue` in the library; `tfcc review`,
  a Review queue button and menu in the app.
- Export presets: `tfcc export-set` writes Anki decks, Obsidian vaults and EPUB
  anthologies (`exporters.to_anki`, `to_obsidian`, `to_epub_anthology`).
- Sync bundles: `tfcc sync export|import|info` backs up and merges whole
  libraries including tags, collections and read history (`tfcc/sync.py`).
- API + automation: `tfcc serve` gains POST `/fetch` and `/webhook`, GET
  `/topics` and `/review`, document reads are recorded on GET `/doc/<id>`, and
  `[[hooks]]` in config.toml run commands when tagged documents arrive.
- Studio UI: command palette searches documents (Ctrl+K), fetch queue with
  pending list, synchronized raw/cleaned scrolling, tag and folder editing in
  the Library page, j/k list navigation, reading typography controls, a
  Timestamps tab, per-document meta line (tags/topics/diff counts), a Sources
  page listing registry plugins, first-run onboarding, and toast notifications
  for polish and batch events.

## 2.2.0

- Config file (`~/.tfcc/config.toml`) with validation.
- Source registry with entry-point plugins; built-in routing for YouTube, video hosts, web and files.
- Quality report, diff view (text and HTML), near-duplicate detection, corpus stats, term frequencies, KWIC, JSONL export.
- EPUB 3 and DOCX export (standard library).
- Local model polish via Ollama, localhost-only by default.
- Markdown structure validation.
- yt-dlp and faster-whisper adapters (written, not run here).
- RSS and Atom feeds as batch inputs.
- Optional ftfy mojibake repair.
- Fixed: retention counted deliberate sound-tag removal as lost content; KWIC kept a leading space.

## 2.1.0

- Article extraction chain in `tfcc/sources/article.py`: trafilatura, then the stdlib parser, then readability-lxml. Each attempt is recorded in the document history.
- Trafilatura adapter keeps metadata (title, author, date, site) and Markdown structure (headings, lists, quotes). Written against its documented API; not run in this build.
- Removed the incomplete `from_trafilatura` stub from `web.py`.
- Messy-page fixture (`golden/fixtures/messy_article.html`) and chain tests.
- The CLI's web path now uses the chain.

## 2.0.0

Phases 0 to 6, 8 and 9 of the studio plan, plus the review fixes from 1.x.

- **Core (`tfcc/`)**: `Document` and `Block` model with provenance and content hashing.
- **Cleaning pipeline**: presets (`default`, `youtube-auto`, `lecture`, `podcast`, `article`),
  rolling-caption deduplication, speaker labels, stage log, word-retention check.
- **Sources**: YouTube (caption track plus oEmbed), web articles (standard library parser),
  local files (txt, md, srt, vtt, html, docx; pdf with an optional library).
- **Library**: SQLite with dedupe by content, full-text search, tags, collections,
  idempotent import of the 1.x `history.json`. Thread-safe.
- **Rendering**: Markdown with YAML front matter, timestamp footnotes, optional table
  of contents, citation section; plain text with optional wrap; stable filenames.
- **Citations**: APA 7, MLA 9, Chicago 17; BibTeX, RIS, CSL-JSON; missing fields flagged.
- **Batch**: URL lists, sitemaps and folders; resumable manifest; per-domain rate limit;
  retries with backoff for transient errors only; HTTP cache with ETag and Last-Modified;
  robots.txt; index.md with failures; zip export.
- **Polish**: optional model step with a word-drift guard. Off by default; no model bundled.
- **CLI**: `python -m tfcc clean | fetch | cite | export | library`.
- **Phase 0**: requirements, CI workflow, .gitignore.

Not in this release: the Qt UI upgrades (Phase 7), the Qt app still uses the 1.x
`tfcc_core` entry points, trafilatura and pymupdf paths (untested here), and a
live YouTube or web run.

## 1.x

Review fixes: corrupt history backup, note-overwrite guard, timestamp regex,
SRT/VTT handling, fallback languages, oEmbed metadata, thread lifetime, save errors,
delegate caching, delete confirmation.

## Unreleased — VRIE workspace, engine presets, Editor tab

- VRIE (Viewer) permanent workspace tab: pre-warmed rich viewer, view-only,
  TFCC context panel, eye buttons on Library/notes rows, dynamic right-pane
  "Recents" (14-day, searchable, card rows) that restores per-workspace.
- Cleaned-compartment edits sync live; "Update" button propagates edits to
  library/Viewer/Document with loading animation.
- New engine presets via Rama formatter cores: `wikipedia_auto_2`
  (tfcc/wiki_engine.py), `code_auto_01` (code_engine.py), `news_auto_01`
  (news_engine.py), `recipe_auto_01` (recipe_engine.py),
  `procedure_auto_01` (procedure_engine.py).
- New "Editor" workspace tab: ManasEditor rich notes editor with notes list
  in the right pane (Rama shell card styling, search, font-aware).
- Cosmetic: squircle cards, dark-gray labels, shell-font binding, chromeless
  recents rows, equal raw/cleaned compartments, independent scrolling.
- Fixed WebEngine segfault: per-widget event filters replace app-wide
  installEventFilter in hover_tips/tool_tips.
