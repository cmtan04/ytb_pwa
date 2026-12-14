"""Contract tests for /api/playlists* and /api/playlists/import endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.models import Track
from app.services.youtube import PlaylistExtractResult


def test_playlists_crud_play_and_import_contract(
    authed_client: TestClient, fake_youtube
) -> None:
    # Create & duplicate 409
    c = authed_client.post("/api/playlists", json={"name": "Focus"})
    assert c.status_code == 201
    pl_id = c.json()["id"]

    dup = authed_client.post("/api/playlists", json={"name": "focus"})
    assert dup.status_code == 409
    assert dup.json()["code"] == "PLAYLIST_EXISTS"

    # Empty play -> 400
    assert authed_client.post(f"/api/playlists/{pl_id}/play").status_code == 400

    # Add track -> play with out of range start_index -> 422, valid -> 200
    t = Track(video_id="dQw4w9WgXcQ", title="Focus Track", channel="Ch", duration_sec=210).model_dump()
    add = authed_client.post(f"/api/playlists/{pl_id}/tracks", json=t)
    assert add.status_code == 201
    assert len(add.json()["tracks"]) == 1

    bad_idx = authed_client.post(f"/api/playlists/{pl_id}/play", json={"start_index": 5})
    assert bad_idx.status_code == 422

    play_ok = authed_client.post(f"/api/playlists/{pl_id}/play", json={"start_index": 0})
    assert play_ok.status_code == 200
    assert play_ok.json()["is_playing"] is True
    assert play_ok.json()["items"][0]["video_id"] == "dQw4w9WgXcQ"

    # Invalid import URL -> 422 INVALID_PLAYLIST_URL
    bad_url = authed_client.post(
        "/api/playlists/import",
        json={"url": "https://evil.example.com/playlist?list=123"},
    )
    assert bad_url.status_code == 422
    assert bad_url.json()["code"] == "INVALID_PLAYLIST_URL"

    # Valid import URL -> 201 with counts & timestamps
    imp = authed_client.post(
        "/api/playlists/import",
        json={"url": "https://music.youtube.com/playlist?list=PL999", "name": "YT Chill"},
    )
    assert imp.status_code == 201
    imp_body = imp.json()
    assert imp_body["imported_count"] == 2
    assert imp_body["skipped_count"] == 1
    assert "created_at" in imp_body["playlist"]
    assert "updated_at" in imp_body["playlist"]

    # Zero playable tracks -> 502 IMPORT_FAILED
    zero_url = "https://www.youtube.com/playlist?list=PLNONE"
    fake_youtube.playlist_map[zero_url] = PlaylistExtractResult(
        title="Empty", tracks=[], skipped_count=1, skipped_reasons=["Private"]
    )
    zero_imp = authed_client.post("/api/playlists/import", json={"url": zero_url})
    assert zero_imp.status_code == 502
    assert zero_imp.json()["code"] == "IMPORT_FAILED"
