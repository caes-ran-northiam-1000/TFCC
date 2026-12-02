# Changelog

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
