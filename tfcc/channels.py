"""Channel workspace helpers backed by the existing library and batch manifest."""

from __future__ import annotations

import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date as Date
from pathlib import Path
from typing import Callable

from . import corpus
from .library import Library

SUBSCRIPTION_PREFIX = "channel-subscription:"
PRESET_PREFIX = "channel-preset:"


def automatic_tags(*, source_name: str = "", playlist: str = "",
                   collection: str = "") -> list[str]:
    """Tags added to channel documents while preserving user-defined tags."""
    tags = ["channel"]
    for prefix, value in (("source", source_name), ("playlist", playlist),
                          ("collection", collection)):
        slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
        if slug:
            tags.append(f"{prefix}:{slug}")
    return tags


def _video_url(token: str) -> str | None:
    token = token.strip().strip("<>()[]{}.,;:!?")
    if re.fullmatch(r"[\w-]{11}", token):
        return f"https://youtu.be/{token}"
    match = re.search(r"(?:v=|youtu\.be/|shorts/|live/)([\w-]{11})", token)
    return f"https://youtu.be/{match.group(1)}" if match else None


def channel_id_from_html(url: str, *, get=None) -> str | None:
    if get is None:
        from .web_access import default_opener

        status, _, body = default_opener(url, {"User-Agent": "Mozilla/5.0"})
        if status != 200:
            return None
    else:
        body = get(url)
    html = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body)
    match = (
        re.search(r'"channelId"\s*:\s*"(UC[\w-]+)"', html)
        or re.search(r"channel_id=(UC[\w-]+)", html)
        or re.search(r'"externalId"\s*:\s*"(UC[\w-]+)"', html)
    )
    return match.group(1) if match else None


def rss_video_urls(xml_text: str, limit: int = 60) -> list[str]:
    root = ET.fromstring(xml_text)
    namespace = {"a": "http://www.w3.org/2005/Atom",
                 "yt": "http://www.youtube.com/xml/schemas/2015"}
    return [
        f"https://youtu.be/{video_id}"
        for entry in root.findall("a:entry", namespace)[:limit]
        if (video_id := entry.findtext("yt:videoId", "", namespace))
    ]


def _rss_fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", "replace")


def _flatten(url: str) -> list[dict]:
    try:
        from yt_dlp import YoutubeDL  # type: ignore
    except ImportError:
        return []
    with YoutubeDL({"skip_download": True, "extract_flat": True,
                    "quiet": True, "no_warnings": True}) as ydl:
        info = ydl.extract_info(url, download=False)
    entries = (info or {}).get("entries") or []
    channel_name = str((info or {}).get("channel") or (info or {}).get("uploader") or "")
    playlist_name = str((info or {}).get("playlist_title") or (info or {}).get("title") or "")
    result = []
    for entry in entries:
        video_id = str(entry.get("id") or "")
        if not video_id:
            continue
        result.append({
            "url": f"https://youtu.be/{video_id}",
            "title": str(entry.get("title") or video_id),
            "duration": entry.get("duration"),
            "thumbnail": str(entry.get("thumbnail") or ""),
            "channel": channel_name,
            "playlist": playlist_name,
        })
    return result


def _probe_video(url: str) -> dict:
    try:
        from yt_dlp import YoutubeDL  # type: ignore
    except ImportError:
        return {"url": url, "title": url, "duration": None, "thumbnail": ""}
    with YoutubeDL({"skip_download": True, "quiet": True,
                    "no_warnings": True, "extract_flat": True}) as ydl:
        info = ydl.extract_info(url, download=False) or {}
    return {
        "url": str(info.get("webpage_url") or url),
        "title": str(info.get("title") or url),
        "duration": info.get("duration"),
        "thumbnail": str(info.get("thumbnail") or ""),
        "channel": str(info.get("channel") or info.get("uploader") or ""),
        "playlist": str(info.get("playlist_title") or ""),
    }


def resolve_source_details(
    source: str,
    *,
    flatten: Callable[[str], list[dict]] | None = None,
    fetch_channel_id: Callable[[str], str | None] | None = None,
    fetch_rss: Callable[[str], str] | None = None,
    probe: Callable[[str], dict] | None = None,
) -> tuple[list[dict], str]:
    """Resolve video IDs/URLs, channels, playlists, RSS, pasted lists, and local inputs.

    Network-dependent resolvers are injectable so source planning is deterministic
    in tests. Unknown URLs remain valid single inputs for generic batch fetching.
    """
    source = source.strip()
    if not source:
        return [], "empty source"
    flatten = flatten or _flatten
    fetch_channel_id = fetch_channel_id or channel_id_from_html
    fetch_rss = fetch_rss or _rss_fetch

    if source.startswith("@") and re.fullmatch(r"@[\w.-]+", source):
        source = "https://www.youtube.com/" + source
    tokens = [token for token in re.split(r"[\s,;]+", source) if token]
    direct = [url for token in tokens if (url := _video_url(token))]
    if direct:
        unique = list(dict.fromkeys(direct))
        probe = probe or _probe_video
        if len(unique) == 1:
            try:
                return [probe(unique[0])], "video metadata"
            except Exception:  # noqa: BLE001 - metadata is optional for resolution
                pass
        return ([{"url": url, "title": url, "duration": None, "thumbnail": ""}
                 for url in unique], "pasted video list")

    pasted_urls = [token for token in tokens
                   if token.startswith(("http://", "https://"))]
    if len(pasted_urls) > 1:
        return ([{"url": url, "title": url, "duration": None, "thumbnail": ""}
                 for url in dict.fromkeys(pasted_urls)], "pasted URL list")
    if source.lstrip().startswith(("<rss", "<feed")):
        return ([{"url": url, "title": url, "duration": None, "thumbnail": ""}
                 for url in corpus.feed_links(source)], "pasted RSS feed")

    if source.startswith(("http://", "https://")):
        lowered = source.lower()
        is_feed = any(key in lowered for key in
                      ("feeds/videos.xml", ".rss", ".atom", "/feed", "/rss", "feed="))
        is_xml = lowered.split("?", 1)[0].endswith(".xml")
        if is_feed or is_xml:
            body = fetch_rss(source)
            links = corpus.feed_links(body)
            method = "RSS feed"
            if not links and is_xml:
                links = [html.unescape(url) for url in
                         re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", body)]
                method = "sitemap"
            return ([{"url": url, "title": url, "duration": None, "thumbnail": ""}
                     for url in links], method)
        is_channel = any(path in lowered for path in
                         ("/channel/", "/@", "/c/", "/user/"))
        is_playlist = "list=" in lowered or "/playlist" in lowered
        if is_channel or is_playlist:
            entries = flatten(source)
            if entries:
                return entries, "yt-dlp channel/playlist"
            if is_channel:
                channel_id = fetch_channel_id(source)
                if channel_id:
                    feed = (fetch_rss(
                        f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"))
                    urls = rss_video_urls(feed)
                    return ([{"url": url, "title": url, "duration": None,
                              "thumbnail": ""} for url in urls],
                            f"channel {channel_id} via RSS")
            return [], "channel/playlist could not be resolved"
        return [{"url": source, "title": source, "duration": None, "thumbnail": ""}], "URL"

    path = Path(source).expanduser()
    if path.exists():
        return ([{"url": item, "title": item, "duration": None, "thumbnail": ""}
                 for item in corpus.plan_inputs(str(path))], "folder/file")

    # Pasted lists can mix bare IDs and complete video URLs.
    parsed = [url for token in tokens if (url := _video_url(token))]
    if parsed:
        return ([{"url": url, "title": url, "duration": None, "thumbnail": ""}
                 for url in dict.fromkeys(parsed)], "pasted video list")
    return [], "unsupported source"


def resolve_source(source: str, **kwargs) -> list[str]:
    """Compatibility-friendly URL-only resolver."""
    items, _ = resolve_source_details(source, **kwargs)
    return [item["url"] for item in items]


def save_preset(lib: Library, name: str, params: dict) -> None:
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("preset name cannot be empty")
    required = ("preset", "style", "fmt", "interval", "retries",
                "workers", "collection", "out_dir")
    missing = [key for key in required if key not in params]
    if missing:
        raise ValueError(f"preset is missing fields: {', '.join(missing)}")
    lib.kv_set(PRESET_PREFIX + clean_name,
               json.dumps({key: params[key] for key in required}, ensure_ascii=False))


def list_presets(lib: Library) -> list[dict]:
    presets = []
    for key, raw in lib.kv_all(PRESET_PREFIX).items():
        try:
            preset = json.loads(raw)
        except json.JSONDecodeError:
            continue
        preset["name"] = key[len(PRESET_PREFIX):]
        presets.append(preset)
    return presets


def delete_preset(lib: Library, name: str) -> None:
    lib.kv_delete(PRESET_PREFIX + name)


def save_subscription(lib: Library, source: str, *, name: str = "",
                      interval_hours: int = 24, manifest: str = "",
                      out_dir: str = "") -> None:
    source = source.strip()
    if not source:
        raise ValueError("subscription source cannot be empty")
    if interval_hours < 1:
        raise ValueError("subscription interval must be at least one hour")
    config = {"source": source, "name": name.strip() or source,
              "interval_hours": interval_hours, "manifest": manifest,
              "out_dir": out_dir}
    lib.kv_set(SUBSCRIPTION_PREFIX + source, json.dumps(config, ensure_ascii=False))


def list_subscriptions(lib: Library) -> list[dict]:
    subscriptions = []
    for key, raw in lib.kv_all(SUBSCRIPTION_PREFIX).items():
        try:
            item = json.loads(raw)
        except json.JSONDecodeError:
            continue
        item["source"] = key[len(SUBSCRIPTION_PREFIX):]
        subscriptions.append(item)
    return subscriptions


def delete_subscription(lib: Library, source: str) -> None:
    lib.kv_delete(SUBSCRIPTION_PREFIX + source)


def filter_documents(
    lib: Library,
    *,
    source: str = "",
    after: str = "",
    before: str = "",
    status: str = "",
    playlist: str = "",
    collection: str = "",
    keywords: str = "",
    statuses: dict[str, str] | None = None,
) -> list[dict]:
    """Filter saved documents without changing their serialized/public formats."""
    statuses = statuses or {}
    if after:
        Date.fromisoformat(after)
    if before:
        Date.fromisoformat(before)
    rows = lib.list(collection=collection or None)
    result = []
    for row in rows:
        doc = lib.get(row["id"])
        url = doc.source_url or ""
        date = doc.published or doc.retrieved or ""
        item_status = statuses.get(url, "saved")
        playlist_name = str(doc.extra.get("playlist") or doc.extra.get("playlist_title") or "")
        if source and source.casefold() not in (
                (doc.source_name or "") + " " + url).casefold():
            continue
        if after and (not date or date < after):
            continue
        if before and (not date or date > before):
            continue
        if status and status != item_status:
            continue
        if playlist and playlist.casefold() not in playlist_name.casefold():
            continue
        text = f"{doc.title} {doc.text} {' '.join(doc.tags)}".casefold()
        if keywords and any(word.casefold() not in text for word in keywords.split()):
            continue
        result.append({**row, "source_name": doc.source_name, "status": item_status,
                       "playlist": playlist_name, "tags": list(doc.tags)})
    return result


def manifest_overview(path: str | Path) -> dict:
    """Counts and latest completed timestamp for a channel manifest."""
    manifest = corpus.Manifest(path)
    counts = manifest.counts()
    finished = [entry.finished for entry in manifest.entries.values() if entry.finished]
    return {"videos": len(manifest.entries), "done": counts.get("done", 0),
            "failed": counts.get("failed", 0), "pending": counts.get("pending", 0),
            "completion": (counts.get("done", 0) / len(manifest.entries)
                           if manifest.entries else 0.0),
            "last_run": max(finished, default="")}
