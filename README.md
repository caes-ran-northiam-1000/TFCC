# TFCC

TFCC captures text from YouTube, web pages, and local files; cleans and cites it;
and stores documents in a searchable local library. It includes a command-line
engine and a PySide6 desktop app.

## Quick start

Python 3.11 or newer is required. Install the desktop and YouTube dependencies:

```bash
python -m pip install -r requirements.txt
```

Run the CLI or desktop app:

```bash
python -m tfcc --help
python -m tfcc clean lecture.srt --format md
python -m tfcc fetch "https://youtu.be/ID" --library library.db --tag history
python studio.py
```

The default document library is `~/.tfcc/library.db`; CLI settings are read from
`~/.tfcc/config.toml`. Use `python -m tfcc config example` to print a sample
configuration.

## Desktop workspaces

Studio is assembled by `studio.py` on the vendored `rama_shell_v5` UI shell. Its
workspace packages live under `workspaces/`, with a dedicated folder for each
tab: Home, Library, Document, Batch, Viewer, Editor, AI, AI Settings, Channels,
Sources, Research, Transcript, Citations, Corpus, Automation, Fonts, and
Settings. The editor, AI canvas, and rich viewer implementations are in their
respective workspace packages; Studio owns page registration and the shared
cross-tab workflows.

Reusable UI implementations are grouped in `components/shared/` and
`components/squircle/`. The older root-level component and workspace module
names remain as compatibility imports. `aikit/` contains the AI agent and Qt
chat/settings UI; `manas_notes/` contains the notes data layer.

| Path | Responsibility |
|---|---|
| `tfcc/` | CLI, document model, sources, cleaning pipeline, library, citations, exports, and automation |
| `tfcc/session.py` | Qt-free operations shared by Studio and the engine |
| `workspaces/<tab>/` | Workspace-owned implementations and the per-tab package boundaries |
| `components/` | Shared Qt widgets and squircle controls |
| `rama_shell_v5/` | Vendored desktop shell, settings, navigation, and design system |
| `aikit/` | AI agent APIs and desktop chat/settings surfaces |
| `manas_notes/` | Notes persistence and domain logic |
| `tests/`, `golden/` | Unit, GUI smoke, integration, and fixture coverage |
| `_archive/legacy/` | Superseded 1.x Transcript Cleaner; see the compatibility note below |

`studio.py` remains the desktop launch path. `python -m tfcc` and `tfcc_core.py`
remain the CLI and legacy core API entry points. The existing JSON conversation
and notes formats, TFCC library schema, provider integrations, and user data
locations were not changed by the layout refactor.

The **All Channels** workspace resolves channel handles, channel/playlist URLs,
RSS feeds, pasted URL/ID lists, and local folders into a selectable video queue.
It shows available title, duration, and thumbnail metadata, tracks each item
through fetching and saving, and keeps resumable failures in the output
manifest. Named run presets and subscriptions are stored in the selected TFCC
library; scheduled subscription checks run while Studio is open and skip videos
already completed in the manifest. The workspace also provides source/date/
status/playlist/collection/keyword filters, automatic collection/source tags,
Markdown preview, corpus statistics, and manifest/citation exports.

## CLI

`python -m tfcc --help` lists all commands. Common operations include:

- `clean`, `fetch`, `cite`, `export`: capture, clean, cite, and batch-export text.
- `library`: search and manage documents, tags, and collections.
- `stats`, `terms`, `kwic`, `dupes`: inspect and compare a corpus.
- `diff`, `quality`, `validate`, `polish`: review and validate cleaned output.
- `convert`, `export-set`, `sync`: export documents or portable library bundles.
- `summarize`, `topics`, `watch`, `review`: extract study aids and manage library workflows.
- `serve`: run the local JSON API.
- `audio`: transcribe audio/video when `faster-whisper` is installed.

The library uses SQLite and remains local by default. Web fetching follows
`robots.txt` and per-domain rate limits. Optional integrations include
`trafilatura` and `readability-lxml` for article extraction, `pymupdf4llm` for
PDF import, `pysbd` for sentence segmentation, and local Ollama models for
polishing or semantic similarity. Optional packages are not required for the
core CLI.

## Data and compatibility

The refactor moved implementations without changing their public launch paths:

- `RamaVRIECanvas/` is the unified canvas library. It contains
  `RamaVRIECanvas`, `RichPage`, `RichWorkspace`, `ShellSession`, and
  `StreamWorker`.
- `RamaVRIECanvas.py`, `rama_vrie.py`, `manas_editor.py`, `rich_workspace.py`,
  and the former workspace import paths remain compatibility shims.
- Existing root-level component imports forward to `components/`.
- `transcript_cleaner.py` forwards to `_archive/legacy/transcript_cleaner.py`.
  The legacy app still imports the unavailable `rama_shell_v4` package, so that
  old app entry point remains nonfunctional just as it was before the move.

TFCC library documents and configuration remain under `~/.tfcc/`. Existing
AIKit and notes data were left in place and their serialization formats were
not altered.

## Tests and desktop build

Run the same unit-test command used by CI:

```bash
python -m unittest discover -s tests -p "test_*.py"
```

Live network tests are opt-in:

```bash
TFCC_LIVE=1 python -m unittest tests.test_live
```

Build the single-folder desktop bundle with PyInstaller:

```bash
python -m PyInstaller studio.spec
```

The current spec includes the vendored shell, engine, AIKit, components,
workspaces, and notes packages. A local PyInstaller build completed successfully
after the layout update.

## Known issues observed during verification

- The full unit suite reports `OK` (277 tests, 3 skipped) but the local macOS
  process then exits with status 139 after a Qt WebEngine profile-release
  warning. Repeated preference re-registration warnings also appear in Studio
  tests.
- The archived 1.x Transcript Cleaner still requires `rama_shell_v4`; it was
  retained for compatibility/reference and this missing dependency was not
  repaired as part of the behavior-preserving refactor.
