# TFCC (Text Fetch, Clean, and Cite)

TFCC captures text from YouTube, web pages, and local files; cleans and cites it; and stores documents in a searchable local library. It includes a command-line engine and a PySide6 desktop application.

## Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Quick Start](#quick-start)
- [Desktop Application](#desktop-application)
- [CLI Reference](#cli-reference)
- [Configuration](#configuration)
- [Data Storage](#data-storage)
- [Testing](#testing)
- [Building](#building)
- [Known Issues](#known-issues)
- [Architecture](#architecture)

## Overview

TFCC is a comprehensive text processing and document management system designed for researchers, students, and content creators. It provides:

- **Multi-source text capture**: YouTube transcripts, web articles, and local files
- **Intelligent cleaning**: Removes timestamps, filler words, and formatting artifacts
- **Automatic citation**: Generates citations with timestamps and source metadata
- **Local library**: SQLite-based searchable document library with tags and collections
- **Desktop workspace**: PySide6 GUI with multiple workspaces for different tasks
- **AI integration**: Built-in AI agent for text analysis and assistance

## Features

### Text Capture

- **YouTube**: Fetch video transcripts with automatic metadata extraction
- **Web**: Article extraction with trafilatura and readability-lxml support
- **Local**: Import from TXT, MD, PDF, DOCX, and other formats
- **Audio**: Transcribe audio/video files when faster-whisper is installed

### Text Processing

- **Cleaning**: Remove timestamps, speaker labels, filler words, and artifacts
- **Citation**: Generate citations with exact timestamps and source references
- **Export**: Convert to Markdown, plain text, DOCX, and other formats
- **Validation**: Check cleaned output quality and correctness

### Library Management

- **Search**: Full-text search with filters for tags, collections, and metadata
- **Collections**: Organize documents into custom collections
- **Tags**: Apply tags for flexible categorization
- **Statistics**: Analyze corpus with term frequency, KWIC, and duplicate detection
- **Automation**: Schedule subscription checks and batch operations

### AI Features

- **AI Agent**: Built-in AI assistant for text analysis and tasks
- **Polishing**: Use local Ollama models for text improvement
- **Semantic Similarity**: Find related documents using embeddings
- **Canvas**: Rich text editor with AI-powered assistance

### Desktop Workspaces

- **Home**: Quick access to recent documents and tasks
- **Library**: Browse and manage your document library
- **Viewer**: Read and annotate documents
- **AI**: AI chat and analysis workspace
- **AI Settings**: Configure AI models and parameters
- **Channels**: Manage YouTube channels and playlists
- **Transcript**: Transcript-specific tools and views
- **Citations**: View and manage citations
- **Corpus**: Corpus-wide analysis and statistics
- **Automation**: Schedule and manage automated tasks
- **Fonts**: Configure fonts and typography
- **Settings**: Application preferences

## Prerequisites

- **Python**: 3.11 or newer
- **Operating System**: macOS, Linux (Windows support may vary)
- **Optional Dependencies**:
  - `trafilatura` for article extraction
  - `readability-lxml` for improved web scraping
  - `pymupdf4llm` for PDF import
  - `pysbd` for sentence segmentation
  - `faster-whisper` for audio transcription
  - Local Ollama for AI features

## Installation

### Step 1: Clone or Download

```bash
git clone <repository-url>
cd TFCC
```

### Step 2: Create Virtual Environment

```bash
python3 -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

### Step 3: Install Dependencies

```bash
python -m pip install -r requirements.txt
```

For YouTube support and optional features:

```bash
python -m pip install -r requirements.txt
# Optional: pip install trafilatura readability-lxml pymupdf4llm pysbd faster-whisper
```

## Quick Start

### CLI Usage

```bash
# Show help
python -m tfcc --help

# Clean a transcript file
python -m tfcc clean lecture.srt --format md

# Fetch a YouTube video
python -m tfcc fetch "https://youtu.be/VIDEO_ID" --library library.db --tag history

# Generate citations
python -m tfcc cite document.md --output citations.json

# Export documents
python -m tfcc export --format md --output ./exports/
```

### Desktop Application

```bash
python studio.py
```

The desktop app launches with the Home workspace. Use the navigation sidebar to switch between workspaces.

### Configuration

The default document library is `~/.tfcc/library.db`. CLI settings are read from `~/.tfcc/config.toml`.

```bash
# Print a sample configuration
python -m tfcc config example > ~/.tfcc/config.toml
```

## Desktop Application

### Launching

```bash
python studio.py
```

### Workspaces

Studio is assembled from modules in `studio/` on the vendored `rama_shell_v5` UI shell. Workspace packages live under `workspaces/`:

| Workspace | Purpose |
|-----------|---------|
| Home | Quick access to recent documents and tasks |
| Library | Browse and manage document library |
| Viewer | Read and annotate documents |
| AI | AI chat and analysis workspace |
| AI Settings | Configure AI models and parameters |
| Channels | Manage YouTube channels and playlists |
| Transcript | Transcript-specific tools and views |
| Citations | View and manage citations |
| Corpus | Corpus-wide analysis and statistics |
| Automation | Schedule and manage automated tasks |
| Fonts | Configure fonts and typography |
| Settings | Application preferences |

### All Channels Workspace

The **All Channels** workspace resolves:
- Channel handles
- Channel/playlist URLs
- RSS feeds
- Pasted URL/ID lists
- Local folders

Into a selectable video queue with:
- Title, duration, and thumbnail metadata
- Fetching and saving progress tracking
- Resumable failures in output manifest
- Named run presets and subscriptions
- Scheduled subscription checks (while Studio is open)
- Source/date/status/playlist/collection/keyword filters
- Automatic collection/source tags
- Markdown preview
- Corpus statistics
- Manifest/citation exports

## CLI Reference

### Core Commands

| Command | Description |
|---------|-------------|
| `clean` | Clean transcript or text files |
| `fetch` | Fetch text from YouTube or web URLs |
| `cite` | Generate citations for documents |
| `export` | Export documents or library bundles |
| `library` | Search and manage documents, tags, collections |

### Analysis Commands

| Command | Description |
|---------|-------------|
| `stats` | Report corpus statistics |
| `terms` | Extract term frequencies |
| `kwic` | Key Word In Context analysis |
| `dupes` | Find duplicate documents |

### Validation Commands

| Command | Description |
|---------|-------------|
| `diff` | Compare document versions |
| `quality` | Assess cleaned output quality |
| `validate` | Validate document structure |
| `polish` | Polish text with AI models |

### Study Aids

| Command | Description |
|---------|-------------|
| `summarize` | Generate document summaries |
| `topics` | Extract topics from documents |
| `watch` | Manage reading/watch lists |
| `review` | Review and quiz on content |

### Advanced Commands

| Command | Description |
|---------|-------------|
| `convert` | Convert between formats |
| `export-set` | Export document sets |
| `sync` | Sync library with external sources |
| `serve` | Run local JSON API server |
| `audio` | Transcribe audio/video files |

## Configuration

### Configuration File Location

`~/.tfcc/config.toml`

### Example Configuration

```toml
[library]
path = "~/.tfcc/library.db"

[fetch]
youtube_api_key = ""  # Optional YouTube API key
rate_limit = 10  # Requests per second
respect_robots_txt = true

[cleaning]
remove_timestamps = true
remove_fillers = true
remove_speaker_labels = true

[export]
default_format = "md"
include_citations = true

[ai]
ollama_base_url = "http://localhost:11434"
model = "llama2"
```

### Environment Variables

- `TFCC_HOME`: Override default TFCC home directory
- `TFCC_LIBRARY`: Override default library path
- `YOUTUBE_API_KEY`: YouTube Data API key (optional)

## Data Storage

### Default Locations

- **Library**: `~/.tfcc/library.db`
- **Config**: `~/.tfcc/config.toml`
- **Documents**: Stored in SQLite database
- **Attachments**: `~/.tfcc/attachments/`
- **AI Data**: AIKit data and user configuration remain in place

### Library Schema

The library uses SQLite with tables for:
- Documents (metadata, content, citations)
- Tags (tag definitions and associations)
- Collections (document groupings)
- Channels (YouTube channel metadata)
- Subscriptions (scheduled fetch tasks)

### Data Compatibility

The refactor moved implementations without changing public launch paths:
- Library schema unchanged
- Provider integrations unchanged
- User data locations unchanged
- Existing AIKit data preserved

## Testing

### Unit Tests

```bash
python -m unittest discover -s tests -p "test_*.py"
```

### Live Network Tests (Opt-in)

```bash
TFCC_LIVE=1 python -m unittest tests.test_live
```

### Test Coverage

The test suite includes:
- Unit tests for core functionality
- GUI smoke tests
- Integration tests
- Fixture coverage

Current status: 277 tests, 3 skipped (reports OK)

## Building

### Build Desktop Bundle with PyInstaller

```bash
python -m PyInstaller studio.spec
```

The spec includes:
- Vendored shell
- Engine
- AIKit
- Components
- Workspace packages

### Build Verification

A local PyInstaller build completed successfully after the layout update.

## Known Issues

### Test Suite

- The full unit suite reports `OK` (277 tests, 3 skipped)
- The local macOS process exits with status 139 after a Qt WebEngine profile-release warning
- Repeated preference re-registration warnings appear in Studio tests

### Legacy Compatibility

- The archived 1.x Transcript Cleaner still requires `rama_shell_v4`
- It was retained for compatibility/reference
- The missing dependency was not repaired as part of the behavior-preserving refactor

## Architecture

### Project Structure

| Path | Responsibility |
|------|----------------|
| `tfcc/` | CLI, document model, sources, cleaning pipeline, library, citations, exports, automation |
| `tfcc/session.py` | Qt-free operations shared by Studio and the engine |
| `studio/` | Desktop startup, shared UI controls, workers, pages, window orchestration |
| `workspaces/<tab>/` | Workspace-owned implementations and per-tab package boundaries |
| `components/` | Shared Qt widgets and squircle controls |
| `rama_shell_v5/` | Vendored desktop shell, settings, navigation, design system |
| `aikit/` | AI agent APIs and desktop chat/settings surfaces |
| `tests/`, `golden/` | Unit, GUI smoke, integration, fixture coverage |
| `_archive/legacy/` | Superseded 1.x Transcript Cleaner |

### Key Components

#### RamaVRIECanvas

The unified canvas library containing:
- `RamaVRIECanvas`
- `RichPage`
- `RichWorkspace`
- `ShellSession`
- `StreamWorker`

#### Component Compatibility

- Existing root-level component imports forward to `components/`
- `transcript_cleaner.py` forwards to `_archive/legacy/transcript_cleaner.py`
- Legacy app entry point remains nonfunctional (requires unavailable `rama_shell_v4`)

### Launch Paths

- `studio.py` - Desktop launch path
- `python -m tfcc` - CLI entry point
- `tfcc_core.py` - Legacy core API entry point

## License

[Add license information here]

## Contributing

[Add contributing guidelines here]
