"""Authorized YouTube URL validation, video ID extraction, and official metadata lookup."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qs, urlparse

import httpx

from services.api.app.core.config import get_settings
from services.api.app.core.security import validate_safe_external_url


YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "www.youtube-nocookie.com",
}

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
ISO8601_DURATION_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


@dataclass
class YouTubeInspectionResult:
    valid: bool
    source_type: str
    video_id: Optional[str] = None
    playlist_id: Optional[str] = None
    title: Optional[str] = None
    channel_name: Optional[str] = None
    thumbnail_url: Optional[str] = None
    duration_seconds: float = 0.0
    direct_processing_available: bool = False
    requires_upload_fallback: bool = True
    message: str = ""


def parse_youtube_url(url: str) -> tuple[Optional[str], Optional[str], str]:
    """Extract (video_id, playlist_id, detected_source_type) from a YouTube URL."""
    cleaned = validate_safe_external_url(url, allowed_hosts=YOUTUBE_HOSTS)
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    path_parts = [p for p in parsed.path.split("/") if p]
    qs = parse_qs(parsed.query)

    playlist_id = qs.get("list", [None])[0]
    video_id: Optional[str] = None
    source_type = "youtube_video"

    if host == "youtu.be" and path_parts:
        candidate = path_parts[0]
        if VIDEO_ID_RE.match(candidate):
            video_id = candidate
    elif "shorts" in path_parts:
        idx = path_parts.index("shorts")
        if idx + 1 < len(path_parts) and VIDEO_ID_RE.match(path_parts[idx + 1]):
            video_id = path_parts[idx + 1]
            source_type = "youtube_short"
    elif "watch" in path_parts and "v" in qs:
        candidate = qs["v"][0]
        if VIDEO_ID_RE.match(candidate):
            video_id = candidate
    elif "embed" in path_parts or "live" in path_parts:
        for seg in ("embed", "live"):
            if seg in path_parts:
                idx = path_parts.index(seg)
                if idx + 1 < len(path_parts) and VIDEO_ID_RE.match(path_parts[idx + 1]):
                    video_id = path_parts[idx + 1]
    elif "playlist" in path_parts and playlist_id:
        source_type = "youtube_playlist"

    if playlist_id and not video_id:
        source_type = "youtube_playlist"

    return video_id, playlist_id, source_type


def _parse_iso_duration(iso_str: str) -> float:
    m = ISO8601_DURATION_RE.match(iso_str or "")
    if not m:
        return 0.0
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2) or 0)
    seconds = int(m.group(3) or 0)
    return float(hours * 3600 + minutes * 60 + seconds)


async def inspect_youtube_source(url: str) -> YouTubeInspectionResult:
    """Validate YouTube URL and retrieve official metadata via YouTube Data API v3 or public oEmbed."""
    video_id, playlist_id, detected_type = parse_youtube_url(url)
    if not video_id and not playlist_id:
        return YouTubeInspectionResult(
            valid=False,
            source_type=detected_type,
            message="Could not extract a valid YouTube video or playlist ID from URL.",
        )

    settings = get_settings()

    if settings.YOUTUBE_API_KEY and video_id:
        api_url = "https://www.googleapis.com/youtube/v3/videos"
        params = {
            "part": "snippet,contentDetails,status",
            "id": video_id,
            "key": settings.YOUTUBE_API_KEY,
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(api_url, params=params)
                if resp.status_code == 200:
                    data = resp.json()
                    items = data.get("items", [])
                    if not items:
                        return YouTubeInspectionResult(
                            valid=False,
                            source_type=detected_type,
                            video_id=video_id,
                            message="Video not found, private, or unavailable via YouTube Data API.",
                        )
                    item = items[0]
                    status_info = item.get("status", {})
                    content_details = item.get("contentDetails", {})
                    snippet = item.get("snippet", {})

                    if status_info.get("privacyStatus") == "private" or content_details.get("licensedContent") and not status_info.get("embeddable", True):
                        return YouTubeInspectionResult(
                            valid=False,
                            source_type=detected_type,
                            video_id=video_id,
                            message="Private or restricted video cannot be processed without authorized media upload.",
                        )

                    thumbs = snippet.get("thumbnails", {})
                    thumb_url = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url")
                    duration_sec = _parse_iso_duration(content_details.get("duration", ""))
                    return YouTubeInspectionResult(
                        valid=True,
                        source_type=detected_type,
                        video_id=video_id,
                        playlist_id=playlist_id,
                        title=snippet.get("title"),
                        channel_name=snippet.get("channelTitle"),
                        thumbnail_url=thumb_url or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
                        duration_seconds=duration_sec,
                        direct_processing_available=False,
                        requires_upload_fallback=True,
                        message=(
                            "Metadata verified via official YouTube Data API. To comply with platform terms and avoid DRM/stream restrictions, "
                            "please attach an authorized local lecture file (MP4/MKV/WebM/MOV) or authorized cloud media URL for frame extraction."
                        ),
                    )
        except httpx.HTTPError:
            pass

    # Fallback to public YouTube oEmbed metadata lookup (still strictly official metadata only)
    if video_id:
        oembed_url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={video_id}&format=json"
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(oembed_url)
                if resp.status_code == 200:
                    data = resp.json()
                    return YouTubeInspectionResult(
                        valid=True,
                        source_type=detected_type,
                        video_id=video_id,
                        playlist_id=playlist_id,
                        title=data.get("title"),
                        channel_name=data.get("author_name"),
                        thumbnail_url=data.get("thumbnail_url") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
                        duration_seconds=0.0,
                        direct_processing_available=False,
                        requires_upload_fallback=True,
                        message=(
                            "Metadata verified via YouTube oEmbed. Direct third-party stream extraction is disabled to respect platform policies; "
                            "upload your authorized lecture recording to start AI board extraction."
                        ),
                    )
        except httpx.HTTPError:
            pass

    return YouTubeInspectionResult(
        valid=True,
        source_type=detected_type,
        video_id=video_id,
        playlist_id=playlist_id,
        title=f"YouTube Lecture ({video_id or playlist_id})",
        thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg" if video_id else None,
        duration_seconds=0.0,
        direct_processing_available=False,
        requires_upload_fallback=True,
        message=(
            "YouTube ID validated offline. Configure YOUTUBE_API_KEY for full API metadata and upload an authorized video file for extraction."
        ),
    )
