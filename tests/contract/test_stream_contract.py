"""Contract tests for /api/search and /api/stream/{video_id} HTTP Range proxy."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.youtube import UpstreamUnavailableError


def test_search_requires_auth_validates_query_and_returns_tracks(
    client: TestClient, fake_youtube
) -> None:
    unauthed = client.get("/api/search", params={"q": "lofi"})
    assert unauthed.status_code == 401

    assert client.post("/api/auth/login", json={"pin": "246810"}).status_code == 200

    blank = client.get("/api/search", params={"q": "   "})
    assert blank.status_code == 422

    ok = client.get("/api/search", params={"q": "lofi", "limit": 2})
    assert ok.status_code == 200
    body = ok.json()
    assert body["query"] == "lofi"
    assert len(body["items"]) == 2
    assert body["items"][0]["video_id"] == "dQw4w9WgXcQ"

    fake_youtube.search_error = UpstreamUnavailableError("Upstream timeout")
    err = client.get("/api/search", params={"q": "lofi"})
    assert err.status_code == 502
    assert err.json()["code"] == "UPSTREAM_UNAVAILABLE"


def test_stream_range_proxy_auth_and_auto_refresh_on_403(
    client: TestClient, media_server
) -> None:
    # Unauthenticated request rejected
    unauthed = client.get("/api/stream/dQw4w9WgXcQ", params={"mode": "audio"})
    assert unauthed.status_code == 401

    assert client.post("/api/auth/login", json={"pin": "246810"}).status_code == 200

    # Full stream 200
    full = client.get("/api/stream/dQw4w9WgXcQ", params={"mode": "audio"})
    assert full.status_code == 200
    assert full.headers.get("accept-ranges") == "bytes"
    assert full.headers.get("content-type", "").startswith("audio/mp4")
    assert full.headers.get("cache-control") == "no-store"
    assert len(full.content) == len(media_server.payload)

    # Partial Content 206 byte range
    partial = client.get(
        "/api/stream/dQw4w9WgXcQ",
        params={"mode": "video"},
        headers={"Range": "bytes=0-1023"},
    )
    assert partial.status_code == 206
    assert partial.headers.get("content-range") == f"bytes 0-1023/{len(media_server.payload)}"
    assert partial.headers.get("content-type", "").startswith("video/mp4")
    assert partial.content == media_server.payload[:1024]

    # Simulated expired upstream URL (first 403) triggers single cache refresh + retry
    media_server.fail_first_403_for.add("/media/9bZkp7q19f0/audio")
    retried = client.get(
        "/api/stream/9bZkp7q19f0",
        params={"mode": "audio"},
        headers={"Range": "bytes=10-19"},
    )
    assert retried.status_code == 206
    assert retried.content == media_server.payload[10:20]

    # Persistent failure returns 502 without leaking upstream URL
    media_server.always_fail_for.add("/media/9bZkp7q19f0/video")
    failed = client.get("/api/stream/9bZkp7q19f0", params={"mode": "video"})
    assert failed.status_code == 502
    assert failed.json()["code"] == "MEDIA_UNAVAILABLE"
    assert media_server.base_url not in failed.text

    # Unavailable video returns 404
    missing = client.get("/api/stream/missing0000", params={"mode": "audio"})
    assert missing.status_code == 404
    assert missing.json()["code"] == "MEDIA_UNAVAILABLE"
