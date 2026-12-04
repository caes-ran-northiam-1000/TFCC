# TFCC Studio — Execution Report (release candidate)

## What was implemented

Two review rounds were worked through end to end.

**v2.2.1 fixes** — timestamp round-trip (`Block.to_dict` kept dropping
`start=0.0`/`anchor=0`), `from_dict` tolerates unknown fields, FTS search limit
applied after document collapse, `registry.reset()`, curly-apostrophe term
frequencies, `.http-cache` excluded from export zips, sitemap `&amp;`
unescaping, `gap_seconds` preset honoured, `video` source type gets the dedupe
preset, `library_path` config honoured, robots.txt cached per process,
`__version__` corrected, Python floor set to 3.11 (`tomllib`).

**v2.3/v2.4 deferred items** — `retention()` is now O(n) Counter overlap;
inline caption markup stripped (VTT `<c>`/`<v>`/`<lang>`/timestamps, SRT
`{\an8}`); encoding detection (`read_text_auto` BOM/UTF-16/cp1252,
`HttpCache.get_with_meta` charset); `Block.end` populated for SRT/VTT, YouTube
(start+duration) and Whisper, carried through `join_paragraphs`; web parser
handles `<br>`, table cells and `<pre>`; all config keys resolve
(`default_preset`, `citation_style`, `output_format`, `workers`, `interval`,
`retries`, `whisper_model`, `extractors`); `fetch_any` NameError fixed and only
falls back to pasted text for non-source input; CLI `main()` catches errors
cleanly; WAL mode + `revisions` table snapshot on `update()`;
`citations.render_csl()` optional citeproc-py path; `tests/test_live.py`
network-gated tier.

**Workspaces (v2.4.0)** — Research Desk, Transcript Studio, Citation Manager,
Corpus Lab, Automation Hub pages in `studio.py`, backed by `tfcc/projects.py`
and `tfcc/automation.py` plus a library `state` KV table.

## What was verified

- Full suite: **259 tests, OK** (3 live-tier skipped without `TFCC_LIVE`).
- Live tier with `TFCC_LIVE=1`: **3/3 pass** (example.com clean
  ExtractionError, Wikipedia article >200 words, CLI clean round-trip).
- citeproc-py + citeproc-py-styles installed; `render_csl(doc, "apa")` verified
  to produce `'Jane Smith. (2024, May 1). Test Paper. https://x.com'`.
- CLI smoke: `--help`, `clean` on missing/unsupported files → clean `error:`
  messages, rc=1, no tracebacks.
- Integration probe: config precedence, `Block.end` round-trip, revision
  snapshot on `update()`, FTS collapse — all pass.

## Files changed (this phase)

`tfcc/model.py`, `library.py`, `pipeline.py`, `citations.py`, `web_access.py`,
`cli.py`, `sources/{files,youtube,audio,web}.py`, `corpus.py`,
`corpus_tools.py`, `registry.py`, `__init__.py`, `session.py`, `sync.py`,
`watch.py`, `projects.py`, `automation.py`, `summarize.py`, `topics.py`,
`similarity.py`, `exporters.py`, `serve.py`, `config.py`, `tfcc_core.py`,
`studio.py`, `tests/test_live.py`, `tests/test_workspaces.py`,
`tests/test_studio2.py`, `.github/workflows/{tests,live-weekly}.yml`,
`README.md`, `CHANGELOG.md`, `requirements.txt`.

## Dependencies

- Runtime unchanged: PySide6 + youtube-transcript-api for the GUI; everything
  else optional/degrading.
- New optional: `citeproc-py` + `citeproc-py-styles` for CSL rendering
  (verified working when installed; `render_csl` returns None otherwise).
- Python floor: **3.11+** (was documented as 3.10 but `tomllib` requires 3.11).

## Remaining limitations

- `retention()` is order-insensitive multiset overlap (faster, slightly
  different metric than the old SequenceMatcher version).
- Rotating proxies: **not required** — politeness is handled by
  `request_interval`, per-domain `DomainLimiter`, robots.txt rules and now
  `Crawl-delay` (capped at 30 s). Proxies would only be needed for bulk
  scraping at scale, which this tool deliberately does not do.
- `Block.end` is populated for caption/audio/YouTube sources; web/article
  blocks have no meaningful end time.
- citeproc-py-styles must be installed alongside citeproc-py for named styles.
- Live tier depends on external sites; Wikipedia/robots behaviour may shift.
- `help_guide` resources: none exist in the repo; usage docs live in README.

## Reproduce verification

```bash
python3 -m unittest discover -s tests            # 259 tests, 3 skipped
TFCC_LIVE=1 python3 -m unittest tests.test_live  # live tier, 3 tests
pip install citeproc-py citeproc-py-styles       # then render_csl works
python3 -m tfcc --help && python3 -m tfcc clean <file>
python3 studio.py                                 # GUI (PySide6)
```

## Release readiness

Ready as a release candidate. All reproduced defects from both reviews are
fixed or explicitly documented; the suite is green including the live tier;
docs match behaviour. Suggested version: **2.4.2**.
