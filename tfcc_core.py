"""TFCC core: headless transcript fetch, clean and cite logic.

Nothing in this module imports Qt, so it can be tested and reused without the
GUI. The archived legacy Qt app (_archive/legacy/transcript_cleaner.py) built on it.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from pathlib import Path

from tfcc.pipeline import (  # noqa: F401  - re-exported for existing callers and tests
    GAP_MIN_WORDS,
    GAP_SECONDS,
    PARAGRAPH_HARD_WORDS,
    PARAGRAPH_WORDS,
    _ABBREVIATIONS,
    _CHAPTER_RE,
    _COUNTER_BODY,
    _COUNTER_LINE_RE,
    _CUE_INDEX_RE,
    _CUE_LINE_RE,
    _ENDS_SENTENCE_RE,
    _HMS_PREFIX_RE,
    _SENTENCE_START_RE,
    _TAG_RE,
    _TIMESTAMP_RE,
    _UNIT,
    _VTT_HEADER_RE,
    _WS_RE,
    clean_text,
    normalise_text,
    seg_fields as _seg_fields,
)


def clean_transcript(raw: str, keep_chapters: bool = True, markdown: bool = False,
                     segments=None) -> str:
    """Caption text to cleaned prose. Thin wrapper over tfcc.pipeline.clean_text."""
    return clean_text(raw, keep_chapters=keep_chapters, markdown=markdown, segments=segments)


# YouTube caption counters look like "0:000 seconds", "1:051 minute, 5 seconds".
# A spoken duration unit always follows, which is what separates them from
# ordinary times and scores ("3:1", "10:30", "John 3:16").
# Copied caption text can glue the unit to the next word ("0:099 secondsnot").
# That is only accepted at a line start, where real counters sit.
# Mid-line, the unit must not be followed by a lowercase letter, so prose such
# as "3:16 secondary school" survives.

# SRT / VTT structure: cue index numbers, cue timing lines, the WEBVTT header.
# A bare HH:MM:SS at the start of a line, e.g. "00:01:23 Hello".

# Bracketed sound cues: [music], [ Music ], [Applause], [inaudible], [Music playing softly].
# A chapter heading: "Chapter 1: Title". Requires the number and a separator,
# so prose such as "Chapter 3 is where things went wrong" is not a heading.
# A sentence break followed by a lowercase letter. The letter is a lookahead so
# that consecutive short sentences ("a. b. c") are all handled.

# Words whose trailing period does not end a sentence.

_YOUTUBE_RE = re.compile(
    r"(?:youtube\.com/(?:watch\?[^\s]*v=|shorts/|embed/|live/)|youtu\.be/)"
    r"([\w-]{11})"
)
_BARE_ID_RE = re.compile(r"^[\w-]{11}$")


class NoTranscriptError(Exception):
    """Raised when a video has no caption track at all."""


def extract_video_id(text: str) -> str | None:
    m = _YOUTUBE_RE.search(text)
    if m:
        return m.group(1)
    candidate = text.strip().split()[0] if text.strip() else ""
    return candidate if _BARE_ID_RE.match(candidate) else None


def choose_transcript(listing, preferred=("en", "en-US")):
    """Pick a caption track: manual English, then auto English, then any language.

    `listing` is a youtube_transcript_api TranscriptList (or any object with the
    same methods). Returns (transcript, kind) where kind is "Manual" or
    "Auto-generated". Call .fetch() on the transcript to get its snippets.
    """
    langs = list(preferred)
    for method, kind in (("find_transcript", "Manual"),
                         ("find_generated_transcript", "Auto-generated")):
        finder = getattr(listing, method, None)
        if finder is None:
            continue
        try:
            return finder(langs), kind
        except Exception:  # noqa: BLE001 - no track in this language; try the next
            continue
    try:
        candidates = list(listing)
    except TypeError:
        candidates = []
    if not candidates:
        raise NoTranscriptError("This video has no captions to fetch.")
    # Manual tracks before generated ones, whatever the language.
    candidates.sort(key=lambda t: bool(getattr(t, "is_generated", False)))
    best = candidates[0]
    kind = "Auto-generated" if getattr(best, "is_generated", False) else "Manual"
    return best, kind


def transcript_to_meta(snippets, video_id: str, transcript_type: str = "Unknown",
                       language: str = "") -> dict:
    """Normalise fetched snippets into the meta dict the app uses."""
    segments = []
    for snippet in snippets:
        text, start, duration = _seg_fields(snippet)
        segments.append({"text": text, "start": start, "duration": duration})
    return {
        "text": "\n".join(seg["text"] for seg in segments),
        "segments": segments,
        "transcript_type": transcript_type,
        "language": language,
        "url": f"https://youtu.be/{video_id}",
        "title": "",
        "author": "",
        "publish_date": "",
    }


def _http_get(url: str) -> bytes:
    import urllib.request

    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.read()


def fetch_oembed(video_id: str, http_get=None) -> dict:
    """Title and channel from YouTube's oEmbed endpoint.

    oEmbed has no publish date, so the date stays "Unknown" rather than being
    scraped from page HTML, which is brittle.
    """
    import urllib.parse

    query = urllib.parse.urlencode({
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "format": "json",
    })
    try:
        data = json.loads((http_get or _http_get)(f"https://www.youtube.com/oembed?{query}"))
    except Exception:  # noqa: BLE001 - metadata is optional
        return {"title": "", "author": ""}
    return {"title": str(data.get("title", "")), "author": str(data.get("author_name", ""))}


def hms(seconds: int) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def timestamp_references(segments, url: str, count: int = 6) -> list[str]:
    """Up to `count` links spread across the video, from real caption start times."""
    starts = []
    for seg in segments or []:
        _, start, _ = _seg_fields(seg)
        if start is not None:
            starts.append(int(start))
    if not starts:
        return []
    n = len(starts)
    if n <= count:
        picks = list(range(n))
    else:
        picks = sorted({round(i * (n - 1) / (count - 1)) for i in range(count)})
    sep = "&" if "?" in url else "?"
    return [f"[{hms(starts[i])}]({url}{sep}t={starts[i]})" for i in picks]


def build_citation(meta: dict, access_date: str | None = None) -> str:
    """Markdown citation block. Use citation_for_format() for plain text."""
    title = (meta.get("title") or "").strip() or "Untitled video"
    author = (meta.get("author") or "").strip() or "Unknown"
    url = meta.get("url") or ""
    date = (meta.get("publish_date") or "").strip() or "Unknown"
    year = date[:4] if re.match(r"\d{4}", date) else "n.d."
    today = access_date or datetime.now().date().isoformat()
    ttype = meta.get("transcript_type") or "Unknown"
    lang = meta.get("language") or ""
    if lang:
        ttype = f"{ttype} ({lang})"
    platform = meta.get("platform") or "YouTube"
    license_ = meta.get("license") or ("Standard YouTube License" if platform == "YouTube" else "Unknown")
    fields = [
        ("Source", title),
        ("Author/Channel", author),
        ("Platform", platform),
        ("Original URL", url),
        ("Publication Date", date),
        ("Access Date", today),
        ("Transcript Type", ttype),
        ("License", license_),
    ]
    parts = ["\n\n---\n\n" + "\n".join(
        f"{i}. **{k}:** {v}" for i, (k, v) in enumerate(fields, 1))]
    parts.append("**Citation**\n\n" + f"{author}. ({year}). *{title}*. {platform}. {url}")
    refs = timestamp_references(meta.get("segments"), url)
    if refs:
        parts.append("**Timestamp Reference**\n\n" + "\n".join(f"- {r}" for r in refs))
    return "\n\n".join(parts)


def to_plain_citation(text: str) -> str:
    """Strip Markdown from a citation block so it reads as plain text in .txt output."""
    out = []
    for line in text.split("\n"):
        if re.fullmatch(r"\s*-{3,}\s*", line):
            out.append("-" * 40)
            continue
        line = re.sub(r"^(\s*\d+\.)\s*\*\*([^*]+?):\*\*", r"\1 \2:", line)
        line = re.sub(r"^\s*-\s+", "", line)
        line = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 \2", line)
        line = re.sub(r"\*\*([^*]+)\*\*", r"\1", line)
        line = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"\1", line)
        out.append(line)
    return "\n".join(out)


def citation_for_format(citation: str, markdown: bool) -> str:
    if not citation:
        return ""
    return citation if markdown else to_plain_citation(citation)


def note_targets_input(current_original: str | None, raw_input: str) -> bool:
    """True only when the input still matches the note that was opened."""
    if current_original is None:
        return False
    return raw_input.strip() == current_original.strip()


def _slug(text: str) -> str:
    slug = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", text).strip().strip(".")
    slug = re.sub(r"\s+", "-", slug)
    return slug[:80].strip("-") or "essay"


class HistoryStore:
    """JSON-backed folder -> notes store for fetched transcripts.

    Layout: {"folders": {name: [note, ...]}, "active": folder_name}
    Each note: {id, title, created, url, original, polished}.
    """

    DEFAULT_FOLDER = "Inbox"

    def __init__(self, path: Path):
        self.path = Path(path)
        self.backup_path: Path | None = None
        self.save_error = ""      # last save problem, shown in the status bar
        self.read_only = False    # set when an unreadable file could not be moved aside
        self.data = self._load()

    def _load(self) -> dict:
        if not self.path.exists():
            return self._fresh()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("folders"), dict):
                data.setdefault("active", self.DEFAULT_FOLDER)
                if self.DEFAULT_FOLDER not in data["folders"]:
                    data["folders"][self.DEFAULT_FOLDER] = []
                return data
        except (OSError, json.JSONDecodeError):
            pass
        # Unreadable or malformed: move it aside so the next save cannot
        # overwrite saved notes. If it cannot be moved, refuse to save at all
        # rather than replace the file.
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = self.path.with_name(f"{self.path.stem}.corrupt-{stamp}.json")
        try:
            self.path.replace(backup)
        except OSError as exc:
            self.read_only = True
            self.save_error = (
                f"Notes file is unreadable and could not be moved aside ({exc}). "
                "Changes will not be saved until it is fixed."
            )
            return self._fresh()
        self.backup_path = backup
        return self._fresh()

    def _fresh(self) -> dict:
        return {"folders": {self.DEFAULT_FOLDER: []}, "active": self.DEFAULT_FOLDER}

    def _save(self) -> bool:
        """Write the store atomically. Returns False and sets save_error on failure."""
        if self.read_only:
            return False
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1),
                           encoding="utf-8")
            tmp.replace(self.path)
        except OSError as exc:
            self.save_error = f"Could not save notes: {exc}"
            return False
        self.save_error = ""
        return True

    # -- folders ---------------------------------------------------------------
    @property
    def folders(self) -> list[str]:
        return list(self.data["folders"].keys())

    @property
    def active(self) -> str:
        active = self.data.get("active", self.DEFAULT_FOLDER)
        return active if active in self.data["folders"] else self.DEFAULT_FOLDER

    def set_active(self, name: str) -> None:
        if name in self.data["folders"]:
            self.data["active"] = name
            self._save()

    def create_folder(self, name: str) -> bool:
        name = name.strip()
        if not name or name in self.data["folders"]:
            return False
        self.data["folders"][name] = []
        self._save()
        return True

    # -- notes -------------------------------------------------------------------
    def notes(self, folder: str | None = None) -> list[dict]:
        return list(self.data["folders"].get(folder or self.active, []))

    def add_note(self, folder: str, original: str, polished: str,
                 url: str = "", title: str = "", citation: str = "") -> dict:
        title = (title or "").strip() or self._title(polished or original)
        note = {
            "id": uuid.uuid4().hex,
            "title": title,
            "created": datetime.now().isoformat(timespec="seconds"),
            "url": url,
            "citation": citation,
            "original": original,
            "polished": polished,
        }
        self.data["folders"].setdefault(folder, []).insert(0, note)
        self._save()
        return note

    def update_note(self, folder: str, note_id: str, **fields) -> None:
        for note in self.data["folders"].get(folder, []):
            if note["id"] == note_id:
                note.update(fields)
                self._save()
                return

    def delete_note(self, folder: str, note_id: str) -> None:
        notes = self.data["folders"].get(folder, [])
        self.data["folders"][folder] = [n for n in notes if n["id"] != note_id]
        self._save()

    @staticmethod
    def _title(text: str) -> str:
        for line in text.splitlines():
            line = line.strip().lstrip("#").strip()
            if line:
                return line[:80]
        return "Untitled transcript"


SAMPLE = """\
Chapter 1: Stamford Bridge, 1066
0:000 secondsOn the 25th of September 1066 [music] near York, a Viking king
looked across a river and saw an English army that was
0:099 secondsnot supposed to be there. [music] His name was Harald Hardrada,
King of Norway, the most feared warrior in the northern world.
0:1717 seconds5 days earlier, he had crushed the English earls of the north.
It was a hot day and many of his men had left their mail coats behind.
1:051 minute, 5 secondsIn battle, we do not crouch behind our shields.
1:141 minute, 14 secondsThen an arrow struck him in the throat.

Chapter 2: He was not born fearless
1:251 minute, 25 secondsHe was not born fearless. At 15, he had fought in his
first battle, seen his brother killed, and fled, wounded into hiding.
1:331 minute, 33 secondsHe spent more than 30 years after that in exile and in
war from Russia to Constantinople to Sicily.
1:411 minute, 41 seconds[music] until fear had very little left to work on.
"""


# ---------------------------------------------------------------------------
# Master ingest: process info from anywhere, cite what is available
# ---------------------------------------------------------------------------
def _preset_for(doc) -> str:
    return {"youtube": "youtube-auto", "web": "article"}.get(
        getattr(doc, "source_type", ""), "default")


def _meta_from_doc(meta: dict, doc, fallback_url: str) -> dict:
    meta.update({
        "title": doc.title or meta.get("title", ""),
        "author": doc.source_name or meta.get("author", ""),
        "publish_date": doc.published or meta.get("publish_date", ""),
        "transcript_type": doc.source_type or "Unknown",
        "platform": {"youtube": "YouTube", "web": "Web", "file": "File"}.get(
            doc.source_type, (doc.source_type or "Document").replace("_", " ").title()),
        "url": doc.source_url or fallback_url,
        "language": doc.extra.get("language", meta.get("language", "")) if hasattr(doc, "extra") else "",
    })
    return meta


def fetch_any(source: str, cache_dir=None, max_items: int = 10) -> dict:
    """Fetch + clean text from anywhere: URLs, YouTube, files, feeds, sitemaps, raw text.

    Returns the same meta dict shape the GUI uses (text, title, author,
    publish_date, transcript_type, url, platform, segments).
    """
    from tfcc import corpus
    from tfcc.cli import load_source
    from tfcc.pipeline import clean_document

    src = (source or "").strip()
    meta = {"text": "", "title": "", "author": "", "publish_date": "",
            "transcript_type": "Unknown", "url": src, "platform": "",
            "language": "", "segments": []}

    def _one(item: str):
        doc = load_source(item, cache_dir=cache_dir)
        clean_document(doc, preset=_preset_for(doc))
        return doc

    # Multi-item sources: URL lists, RSS/Atom feeds, sitemaps, folders.
    feedish = bool(re.search(r"(feed|rss|atom|sitemap|\.xml(\?|$)|\.txt$)", src, re.I))
    try:
        inputs = corpus.plan_inputs(src)
    except Exception:
        inputs = []
    if inputs and (len(inputs) > 1 or feedish):
        docs = [_one(i) for i in inputs[:max_items]]
        meta["text"] = "\n\n".join(d.text for d in docs if d.text)
        meta["transcript_type"] = f"collection ({len(docs)} items)"
        meta["platform"] = "Web"
        if docs:
            _meta_from_doc(meta, docs[0], src)
            meta["transcript_type"] = f"collection ({len(docs)} items)"
        meta["title"] = meta.get("title") or f"{len(docs)} items from {src}"
        return meta

    # Single source: web page, video host, or local file.
    try:
        doc = _one(src)
    except Exception as exc:
        # Only fall back to pasted text when the input is not URL- or path-shaped;
        # a real fetch failure should surface, not silently become "text".
        looks_like_source = bool(re.match(r"^[a-z]+://", src)) or Path(src).exists() \
            or Path(src).suffix.lower() in (".txt", ".md", ".srt", ".vtt", ".html", ".htm",
                                            ".docx", ".pdf", ".xml")
        if looks_like_source:
            meta["error"] = f"{type(exc).__name__}: {exc}"
            return meta
        meta["text"] = src
        meta["transcript_type"] = "Pasted text"
        meta["platform"] = "Text"
        meta["title"] = src.splitlines()[0][:80] if src.splitlines() else "Pasted text"
        return meta

    meta["text"] = doc.text
    return _meta_from_doc(meta, doc, src)
