# Changelog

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
