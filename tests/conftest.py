"""Shared offline test fixtures: temp SQLite DB, fake YouTubeService, mock Range HTTP server."""

from __future__ import annotations

import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.models import Track
from app.services.youtube import (
    MediaUnavailableError,
    PlaylistExtractResult,
    StreamInfo,
    UpstreamUnavailableError,
)


class MockRangeMediaServer:
    """Local HTTP server supporting byte-range requests and simulated 403 expiry."""

    def __init__(self, payload: bytes | None = None) -> None:
        self.payload = payload or (b"0123456789ABCDEF" * 4096)  # 64 KiB
        self.fail_first_403_for: set[str] = set()
        self.always_fail_for: set[str] = set()
        self.request_log: list[tuple[str, str | None]] = []

        parent = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                range_hdr = self.headers.get("Range")
                parent.request_log.append((self.path, range_hdr))

                path_only = self.path.split("?")[0]
                if path_only in parent.always_fail_for:
                    self.send_response(403)
                    self.end_headers()
                    return

                if path_only in parent.fail_first_403_for:
                    parent.fail_first_403_for.remove(path_only)
                    self.send_response(403)
                    self.end_headers()
                    return

                total = len(parent.payload)
                ctype = "video/mp4" if "/video" in path_only else "audio/mp4"

                if range_hdr and range_hdr.startswith("bytes="):
                    match = re.match(r"bytes=(\d+)-(\d*)", range_hdr)
                    if not match:
                        self.send_response(416)
                        self.end_headers()
                        return
                    start = int(match.group(1))
                    end = int(match.group(2)) if match.group(2) else total - 1
                    end = min(end, total - 1)
                    if start > end or start >= total:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{total}")
                        self.end_headers()
                        return
                    chunk = parent.payload[start : end + 1]
                    self.send_response(206)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
                    self.send_header("Content-Length", str(len(chunk)))
                    self.end_headers()
                    self.wfile.write(chunk)
                    return

                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(total))
                self.end_headers()
                self.wfile.write(parent.payload)

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2.0)


class FakeYouTubeService:
    """Deterministic in-memory YouTube service for unit/contract/integration tests."""

    def __init__(self, media_server: MockRangeMediaServer) -> None:
        self.media_server = media_server
        self.versions: dict[tuple[str, str], int] = {}
        self.search_error: Exception | None = None
        self.playlist_map: dict[str, PlaylistExtractResult] = {}
        self.playlist_error: Exception | None = None

    def search(self, query: str, limit: int = 20) -> list[Track]:
        if self.search_error is not None:
            raise self.search_error
        items = [
            Track(
                video_id="dQw4w9WgXcQ",
                title=f"{query} Track One",
                channel="Channel One",
                duration_sec=212,
                thumbnail_url="https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
            ),
            Track(
                video_id="9bZkp7q19f0",
                title=f"{query} Track Two",
                channel="Channel Two",
                duration_sec=185,
                thumbnail_url="https://i.ytimg.com/vi/9bZkp7q19f0/hqdefault.jpg",
            ),
        ]
        return items[:limit]

    def get_stream_info(
        self, video_id: str, mode: str = "audio", force_refresh: bool = False
    ) -> StreamInfo:
        if video_id == "missing0000":
            raise MediaUnavailableError("Track is unavailable")
        if video_id == "upstreamerr":
            raise UpstreamUnavailableError("Upstream extraction failed")
        key = (video_id, mode)
        if force_refresh or key not in self.versions:
            self.versions[key] = self.versions.get(key, 0) + 1
        version = self.versions[key]
        ctype = "video/mp4" if mode == "video" else "audio/mp4"
        return StreamInfo(
            url=f"{self.media_server.base_url}/media/{video_id}/{mode}?v={version}",
            content_type=ctype,
        )

    def invalidate_stream_cache(self, video_id: str, mode: str | None = None) -> None:
        modes = [mode] if mode else ["audio", "video"]
        for m in modes:
            self.versions[(video_id, m)] = self.versions.get((video_id, m), 0) + 1

    def extract_playlist(self, url: str, max_tracks: int = 200) -> PlaylistExtractResult:
        if self.playlist_error is not None:
            raise self.playlist_error
        if url in self.playlist_map:
            res = self.playlist_map[url]
            kept = res.tracks[:max_tracks]
            extra_skipped = max(0, len(res.tracks) - len(kept))
            reasons = list(res.skipped_reasons)
            if extra_skipped:
                reasons.append(f"Exceeded {max_tracks}-track import limit")
            return PlaylistExtractResult(
                title=res.title,
                tracks=kept,
                skipped_count=res.skipped_count + extra_skipped,
                skipped_reasons=reasons,
            )
        return PlaylistExtractResult(
            title="Imported YouTube Mix",
            tracks=[
                Track(
                    video_id="dQw4w9WgXcQ",
                    title="Imported Song 1",
                    channel="Artist A",
                    duration_sec=200,
                    thumbnail_url="https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                ),
                Track(
                    video_id="9bZkp7q19f0",
                    title="Imported Song 2",
                    channel="Artist B",
                    duration_sec=240,
                    thumbnail_url="https://i.ytimg.com/vi/9bZkp7q19f0/hqdefault.jpg",
                ),
            ],
            skipped_count=1,
            skipped_reasons=["Private or unavailable video"],
        )


@pytest.fixture
def media_server() -> Iterator[MockRangeMediaServer]:
    srv = MockRangeMediaServer()
    try:
        yield srv
    finally:
        srv.close()


@pytest.fixture
def fake_youtube(media_server: MockRangeMediaServer) -> FakeYouTubeService:
    return FakeYouTubeService(media_server)


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        app_pin="246810",
        app_secret="test-secret-0123456789abcdef0123456789abcdef",
        trust_proxy_headers=False,
        db_path=str(tmp_path / "test_ytmusic.db"),
        host="127.0.0.1",
        port=8000,
    )


@pytest.fixture
def app_instance(test_settings: Settings, fake_youtube: FakeYouTubeService):
    from app.main import create_app

    return create_app(settings=test_settings, youtube_service=fake_youtube)


@pytest.fixture
def client(app_instance) -> Iterator[TestClient]:
    with TestClient(app_instance) as test_client:
        yield test_client


@pytest.fixture
def authed_client(client: TestClient) -> TestClient:
    resp = client.post("/api/auth/login", json={"pin": "246810"})
    assert resp.status_code == 200
    return client
