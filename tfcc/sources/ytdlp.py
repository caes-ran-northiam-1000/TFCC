"""Captions from many video sites through yt-dlp (optional library).

Only the subtitle choice and document building are tested here, using a fake
`info` dict. The yt-dlp call itself was not run in this build.
"""

from __future__ import annotations

import re
from datetime import date

from ..model import Block, Document, content_hash
from .files import parse_caption_file

FORMATS = ("vtt", "srt")


def _iso_upload(value: str) -> str:
    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", value or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def pick_subtitle(info: dict, prefer=("en", "en-US", "en-GB")) -> tuple[str, str, str, str] | None:
    """(url, ext, language, kind). Manual captions beat automatic ones, and English beats other languages."""
    for key, kind in (("subtitles", "Manual"), ("automatic_captions", "Auto-generated")):
        tracks = info.get(key) or {}
        langs = [l for l in prefer if l in tracks] + sorted(l for l in tracks if l not in prefer)
        for lang in langs:
            for ext in FORMATS:
                for fmt in tracks[lang] or []:
                    if fmt.get("ext") == ext and fmt.get("url"):
                        return fmt["url"], ext, lang, kind
    return None


def document_from_info(info: dict, get, *, source_label: str = "") -> Document:
    """`get(url) -> bytes` downloads the subtitle file. Raises ValueError if there are no captions."""
    choice = pick_subtitle(info)
    if choice is None:
        raise ValueError("this video has no subtitles or automatic captions")
    url, ext, lang, kind = choice
    text = get(url).decode("utf-8", "replace")
    parsed = parse_caption_file(text, f"captions.{ext}")
    uploader = str(info.get("uploader") or info.get("channel") or "")
    return Document(
        title=str(info.get("title") or ""),
        authors=[uploader] if uploader else [],
        source_url=str(info.get("webpage_url") or ""),
        source_type="video",
        source_name=uploader or str(info.get("extractor_key") or ""),
        retrieved=date.today().isoformat(),
        published=_iso_upload(str(info.get("upload_date") or "")),
        licence=str(info.get("license") or ""),
        language=lang,
        transcript_type=kind,
        blocks=parsed.blocks,
        raw_hash=content_hash("\n".join(b.text for b in parsed.blocks)),
        extra={"extractor": "yt-dlp", "subtitle_format": ext, "label": source_label},
    )


def fetch(url: str, *, get=None) -> Document:  # pragma: no cover - needs yt-dlp and network
    from yt_dlp import YoutubeDL  # type: ignore

    from ..web_access import default_opener

    if get is None:
        def get(u: str) -> bytes:
            status, _, body = default_opener(u, {
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                              "AppleWebKit/537.36 (KHTML, like Gecko) "
                              "Chrome/131.0 Safari/537.36",
                "Accept": "*/*",
                "Referer": "https://www.youtube.com/",
            })
            if status != 200:
                from ..web_access import TransientError
                if status == 429 or status >= 500:
                    raise TransientError(
                        f"subtitle download failed: HTTP {status}")
                raise RuntimeError(f"subtitle download failed: HTTP {status}")
            return body
    with YoutubeDL({"skip_download": True, "quiet": True, "no_warnings": True}) as ydl:
        info = ydl.extract_info(url, download=False)
    return document_from_info(info, get, source_label=url)
