"""Canonical Pydantic schemas matching data-model.md and HTTP/WS contracts."""

from __future__ import annotations

import re
from typing import Literal
from urllib.parse import parse_qs, urlparse

from pydantic import BaseModel, Field, field_validator

VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
PAIRING_CODE_RE = re.compile(r"^[A-HJ-NP-Z2-9]{6}$")
ALLOWED_PLAYLIST_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
}


def validate_http_url(value: str | None, max_len: int = 500) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_len:
        raise ValueError(f"URL exceeds {max_len} characters")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("URL must use http or https scheme")
    return cleaned


def validate_youtube_playlist_url(value: str) -> str:
    cleaned = value.strip()
    if not cleaned or len(cleaned) > 500:
        raise ValueError("Invalid playlist URL length")
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in ALLOWED_PLAYLIST_HOSTS:
        raise ValueError("Playlist URL must use https:// on an allowed YouTube domain")
    params = parse_qs(parsed.query)
    list_ids = params.get("list") or []
    if not list_ids or not list_ids[0].strip():
        raise ValueError("Playlist URL must include a non-empty list parameter")
    return cleaned


class Track(BaseModel):
    video_id: str
    title: str
    channel: str
    duration_sec: int = Field(ge=0)
    thumbnail_url: str | None = None
    is_available: bool = True

    @field_validator("video_id")
    @classmethod
    def _check_video_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not VIDEO_ID_RE.fullmatch(cleaned):
            raise ValueError("Invalid YouTube video_id")
        return cleaned

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not 1 <= len(cleaned) <= 300:
            raise ValueError("title must be 1..300 characters")
        return cleaned

    @field_validator("channel")
    @classmethod
    def _check_channel(cls, value: str) -> str:
        cleaned = value.strip()
        if not 1 <= len(cleaned) <= 150:
            raise ValueError("channel must be 1..150 characters")
        return cleaned

    @field_validator("thumbnail_url")
    @classmethod
    def _check_thumbnail(cls, value: str | None) -> str | None:
        return validate_http_url(value, max_len=500)


class SearchResponse(BaseModel):
    query: str
    items: list[Track]


class AuthLoginRequest(BaseModel):
    pin: str = Field(min_length=1, max_length=64)


class AuthStatusResponse(BaseModel):
    authenticated: bool
    expires_at: str | None = None


class QueueItemOut(BaseModel):
    position: int = Field(ge=0)
    video_id: str
    title: str
    channel: str
    duration_sec: int = Field(ge=0)
    thumbnail_url: str | None = None


class QueueState(BaseModel):
    current_index: int = Field(ge=-1)
    position_sec: float = Field(ge=0.0)
    mode: Literal["audio", "video"] = "audio"
    shuffle: bool = False
    repeat_mode: Literal["none", "one", "all"] = "none"
    is_playing: bool = False
    active_tv_room_id: str | None = None
    updated_at: str
    items: list[QueueItemOut]


class QueueUpdateRequest(BaseModel):
    items: list[Track] | None = None
    current_index: int | None = Field(default=None, ge=-1)
    position_sec: float | None = Field(default=None, ge=0.0)
    mode: Literal["audio", "video"] | None = None
    shuffle: bool | None = None
    repeat_mode: Literal["none", "one", "all"] | None = None
    is_playing: bool | None = None


class QueueAddItemRequest(Track):
    play_next: bool = False


class PlaylistSummary(BaseModel):
    id: int
    name: str
    track_count: int = Field(ge=0)
    source_url: str | None = None
    created_at: str
    updated_at: str


class PlaylistTrackOut(BaseModel):
    position: int = Field(ge=0)
    video_id: str
    title: str
    channel: str
    duration_sec: int = Field(ge=0)
    thumbnail_url: str | None = None
    added_at: str


class PlaylistDetail(PlaylistSummary):
    tracks: list[PlaylistTrackOut]


class PlaylistCreateRequest(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not 1 <= len(cleaned) <= 100:
            raise ValueError("Playlist name must be 1..100 characters")
        return cleaned


class PlaylistRenameRequest(PlaylistCreateRequest):
    pass


class PlaylistPlayRequest(BaseModel):
    start_index: int = Field(default=0, ge=0)
    shuffle: bool = False


class PlaylistImportRequest(BaseModel):
    url: str
    name: str | None = None

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: str) -> str:
        return value.strip()

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) > 100:
            raise ValueError("Playlist name must be 1..100 characters")
        return cleaned


class PlaylistImportResponse(BaseModel):
    playlist: PlaylistSummary
    imported_count: int = Field(ge=0)
    skipped_count: int = Field(ge=0)
    skipped_reasons: list[str]


class TVSessionCreateResponse(BaseModel):
    room_id: str
    pairing_code: str
    qr_svg: str
    expires_at: str


class TVPairRequest(BaseModel):
    pairing_code: str

    @field_validator("pairing_code")
    @classmethod
    def _check_code(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not PAIRING_CODE_RE.fullmatch(cleaned):
            raise ValueError("Invalid pairing code format")
        return cleaned


class TVPairResponse(BaseModel):
    room_id: str
    paired_at: str
    pause_local: bool = True
    queue: QueueState


class ErrorResponse(BaseModel):
    detail: str
    code: str
