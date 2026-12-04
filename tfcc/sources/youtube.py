"""YouTube adapter: caption track plus oEmbed metadata, as caption blocks with start times."""

from __future__ import annotations

from datetime import date

from tfcc_core import choose_transcript, fetch_oembed
from ..model import Block, Document, content_hash
from ..pipeline import seg_fields


def document_from_snippets(video_id: str, snippets, *, transcript_type: str, language: str,
                           title: str = "", author: str = "", published: str = "",
                           retrieved: str | None = None) -> Document:
    """Build a Document from fetched snippets. Pure, so it can be tested without the network."""
    blocks: list[Block] = []
    texts: list[str] = []
    for i, snippet in enumerate(snippets):
        text, start, dur = seg_fields(snippet)
        if not text.strip():
            continue
        blocks.append(Block(kind="caption", text=text, start=start,
                            end=(start + dur if start is not None and dur else None),
                            anchor=i))
        texts.append(text)
    raw = "\n".join(texts)
    return Document(
        title=title,
        authors=[author] if author else [],
        source_url=f"https://youtu.be/{video_id}",
        source_type="youtube",
        source_name=author,
        retrieved=retrieved or date.today().isoformat(),
        published=published,
        licence="Standard YouTube License",
        language=language,
        transcript_type=transcript_type,
        blocks=blocks,
        raw_hash=content_hash(raw),
        extra={"video_id": video_id},
    )


def fetch(video_id: str, *, api=None, http_get=None) -> Document:
    """Fetch a transcript and metadata from YouTube. Needs youtube-transcript-api and network."""
    if api is None:
        from youtube_transcript_api import YouTubeTranscriptApi

        api = YouTubeTranscriptApi()
    listing = api.list(video_id)
    track, kind = choose_transcript(listing)
    language = str(getattr(track, "language_code", "") or "")
    snippets = track.fetch()
    meta = fetch_oembed(video_id, http_get=http_get)
    return document_from_snippets(
        video_id, snippets, transcript_type=kind, language=language,
        title=meta["title"], author=meta["author"],
    )
