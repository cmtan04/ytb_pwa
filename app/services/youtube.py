"""YouTube search, stream extraction (15m cache, no ffmpeg), and public playlist import."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable

import yt_dlp

from app.models import VIDEO_ID_RE, Track


class UpstreamUnavailableError(Exception):
    """Raised when YouTube search, extraction, or playlist import fails."""


class MediaUnavailableError(Exception):
    """Raised when a specific track cannot be played (private, removed, age/geo blocked)."""


@dataclass(frozen=True)
class StreamInfo:
    url: str
    content_type: str


@dataclass(frozen=True)
class PlaylistExtractResult:
    title: str
    tracks: list[Track]
    skipped_count: int
    skipped_reasons: list[str]


class YouTubeService:
    """Thin yt-dlp wrapper with iOS-native format selection and 15-minute stream cache."""

    def __init__(
        self,
        *,
        cache_ttl_sec: float = 900.0,
        timeout_sec: float = 10.0,
        clock: Callable[[], float] = time.monotonic,
        stream_extractor: Callable[[str, str], StreamInfo] | None = None,
    ) -> None:
        self._cache_ttl_sec = cache_ttl_sec
        self._timeout_sec = timeout_sec
        self._clock = clock
        self._stream_extractor = stream_extractor or self._default_extract_stream
        self._cache: dict[tuple[str, str], tuple[float, StreamInfo]] = {}
        self._lock = threading.Lock()

    def _base_opts(self) -> dict[str, object]:
        return {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "socket_timeout": self._timeout_sec,
            "retries": 1,
        }

    def search(self, query: str, limit: int = 20) -> list[Track]:
        opts = {
            **self._base_opts(),
            "extract_flat": "in_playlist",
            "skip_download": True,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
        except Exception as exc:
            raise UpstreamUnavailableError("YouTube search failed") from exc

        entries = (info or {}).get("entries") or []
        results: list[Track] = []
        for entry in entries:
            track = self._entry_to_track(entry)
            if track is not None:
                results.append(track)
            if len(results) >= limit:
                break
        return results

    def get_stream_info(
        self, video_id: str, mode: str = "audio", force_refresh: bool = False
    ) -> StreamInfo:
        key = (video_id, mode)
        now = self._clock()
        if not force_refresh:
            with self._lock:
                cached = self._cache.get(key)
                if cached is not None and (now - cached[0]) < self._cache_ttl_sec:
                    return cached[1]

        try:
            info = self._stream_extractor(video_id, mode)
        except (MediaUnavailableError, UpstreamUnavailableError):
            raise
        except Exception as exc:
            msg = str(exc).lower()
            if any(k in msg for k in ("unavailable", "private", "removed", "age", "copyright")):
                raise MediaUnavailableError("Requested media is unavailable") from None
            raise UpstreamUnavailableError("Failed to resolve upstream media stream") from None

        with self._lock:
            self._cache[key] = (self._clock(), info)
        return info

    def invalidate_stream_cache(self, video_id: str, mode: str | None = None) -> None:
        with self._lock:
            if mode is not None:
                self._cache.pop((video_id, mode), None)
            else:
                self._cache.pop((video_id, "audio"), None)
                self._cache.pop((video_id, "video"), None)

    def _default_extract_stream(self, video_id: str, mode: str) -> StreamInfo:
        if mode == "video":
            fmt = "best[ext=mp4][vcodec^=avc1][acodec^=mp4a]/best[ext=mp4]/best"
            default_ctype = "video/mp4"
        else:
            fmt = "bestaudio[ext=m4a]/bestaudio/best"
            default_ctype = "audio/mp4"

        opts = {
            **self._base_opts(),
            "format": fmt,
            "skip_download": True,
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)

        if not info or not info.get("url"):
            raise MediaUnavailableError("No playable progressive stream found")

        ext = (info.get("ext") or "").lower()
        if mode == "video":
            ctype = "video/mp4" if ext in {"mp4", "m4v", ""} else f"video/{ext}"
        else:
            ctype = "audio/mp4" if ext in {"m4a", "mp4", ""} else f"audio/{ext}"
        return StreamInfo(url=info["url"], content_type=ctype or default_ctype)

    def extract_playlist(self, url: str, max_tracks: int = 200) -> PlaylistExtractResult:
        opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": "in_playlist",
            "skip_download": True,
            "socket_timeout": self._timeout_sec,
            "retries": 1,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as exc:
            raise UpstreamUnavailableError("Failed to fetch YouTube playlist") from exc

        if not info:
            raise UpstreamUnavailableError("Playlist returned empty metadata")

        title = str(info.get("title") or "Imported Playlist").strip()[:100] or "Imported Playlist"
        entries = info.get("entries") or []
        tracks: list[Track] = []
        skipped_count = 0
        reasons: set[str] = set()

        for entry in entries:
            if len(tracks) >= max_tracks:
                skipped_count += 1
                reasons.add(f"Exceeded {max_tracks}-track import limit")
                continue
            track = self._entry_to_track(entry)
            if track is None:
                skipped_count += 1
                reasons.add("Private or unavailable video")
                continue
            tracks.append(track)

        return PlaylistExtractResult(
            title=title,
            tracks=tracks,
            skipped_count=skipped_count,
            skipped_reasons=sorted(reasons),
        )

    @staticmethod
    def _entry_to_track(entry: dict | None) -> Track | None:
        if not isinstance(entry, dict):
            return None
        vid = str(entry.get("id") or "").strip()
        if not VIDEO_ID_RE.fullmatch(vid):
            return None
        raw_title = str(entry.get("title") or "").strip()
        if not raw_title or raw_title in {"[Private video]", "[Deleted video]"}:
            return None
        channel = str(
            entry.get("channel") or entry.get("uploader") or "Unknown Channel"
        ).strip()[:150]
        if not channel:
            channel = "Unknown Channel"
        try:
            duration = max(0, int(entry.get("duration") or 0))
        except (TypeError, ValueError):
            duration = 0

        thumb = entry.get("thumbnail")
        if not thumb and isinstance(entry.get("thumbnails"), list) and entry["thumbnails"]:
            thumb = entry["thumbnails"][-1].get("url")
        if not thumb:
            thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        try:
            return Track(
                video_id=vid,
                title=raw_title[:300],
                channel=channel,
                duration_sec=duration,
                thumbnail_url=str(thumb)[:500] if thumb else None,
            )
        except Exception:
            return None
