"""Unit tests for YouTubeService stream URL cache TTL, invalidation, and sanitization."""

from __future__ import annotations

import pytest

from app.services.youtube import StreamInfo, UpstreamUnavailableError, YouTubeService


def test_stream_cache_hits_within_ttl_and_refreshes_after_expiry() -> None:
    now = [100.0]
    calls: list[tuple[str, str]] = []

    def fake_extract(video_id: str, mode: str) -> StreamInfo:
        calls.append((video_id, mode))
        return StreamInfo(
            url=f"https://example.invalid/{video_id}/{mode}/{len(calls)}",
            content_type="audio/mp4" if mode == "audio" else "video/mp4",
        )

    service = YouTubeService(
        cache_ttl_sec=900.0,
        clock=lambda: now[0],
        stream_extractor=fake_extract,
    )

    first = service.get_stream_info("dQw4w9WgXcQ", "audio")
    now[0] += 300.0
    second = service.get_stream_info("dQw4w9WgXcQ", "audio")
    assert first.url == second.url
    assert len(calls) == 1

    # Different mode uses separate cache entry
    video = service.get_stream_info("dQw4w9WgXcQ", "video")
    assert video.content_type == "video/mp4"
    assert len(calls) == 2

    # Advance past 15-minute TTL
    now[0] += 901.0
    refreshed = service.get_stream_info("dQw4w9WgXcQ", "audio")
    assert refreshed.url != first.url
    assert len(calls) == 3


def test_stream_cache_invalidation_and_force_refresh() -> None:
    calls = 0

    def fake_extract(video_id: str, mode: str) -> StreamInfo:
        nonlocal calls
        calls += 1
        return StreamInfo(url=f"https://example.invalid/{calls}", content_type="audio/mp4")

    service = YouTubeService(stream_extractor=fake_extract)
    one = service.get_stream_info("dQw4w9WgXcQ", "audio")
    service.invalidate_stream_cache("dQw4w9WgXcQ", "audio")
    two = service.get_stream_info("dQw4w9WgXcQ", "audio")
    three = service.get_stream_info("dQw4w9WgXcQ", "audio", force_refresh=True)

    assert one.url != two.url != three.url
    assert calls == 3


def test_upstream_error_does_not_leak_raw_urls() -> None:
    secret_url = "https://rr1---sn-test.googlevideo.com/videoplayback?sig=TOP_SECRET"

    def failing_extract(video_id: str, mode: str) -> StreamInfo:
        raise RuntimeError(f"HTTP Error 403 fetching {secret_url}")

    service = YouTubeService(stream_extractor=failing_extract)
    with pytest.raises(UpstreamUnavailableError) as exc_info:
        service.get_stream_info("dQw4w9WgXcQ", "audio")

    assert "googlevideo" not in str(exc_info.value)
    assert "TOP_SECRET" not in str(exc_info.value)
