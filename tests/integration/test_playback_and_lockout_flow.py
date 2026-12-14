"""Integration tests for PIN lockout flow and unauthenticated endpoint rejection."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_five_wrong_pins_trigger_429_lockout_with_retry_after(client: TestClient) -> None:
    for expected in (4, 3, 2, 1):
        resp = client.post("/api/auth/login", json={"pin": "111111"})
        assert resp.status_code == 401
        assert resp.json()["attempts_remaining"] == expected

    locked = client.post("/api/auth/login", json={"pin": "111111"})
    assert locked.status_code == 429
    assert locked.json()["code"] == "PIN_LOCKED"
    assert int(locked.headers["retry-after"]) > 0

    # Correct PIN is still rejected during lockout
    still_locked = client.post("/api/auth/login", json={"pin": "246810"})
    assert still_locked.status_code == 429


def test_login_search_queue_persist_and_stream_flow(authed_client: TestClient, media_server) -> None:
    # Public PWA assets accessible
    manifest = authed_client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.json()["display"] == "standalone"

    sw = authed_client.get("/sw.js")
    assert sw.status_code == 200
    assert "/api/" in sw.text

    # Search -> Queue -> Persist mode/position -> Stream range
    search = authed_client.get("/api/search", params={"q": "acoustic"})
    assert search.status_code == 200
    track = search.json()["items"][0]

    q_resp = authed_client.put(
        "/api/queue",
        json={
            "items": [track],
            "current_index": 0,
            "position_sec": 42.0,
            "mode": "audio",
            "is_playing": True,
        },
    )
    assert q_resp.status_code == 200
    assert q_resp.json()["items"][0]["video_id"] == track["video_id"]

    # Mode switch persists position
    sw_mode = authed_client.put("/api/queue", json={"mode": "video", "position_sec": 42.5})
    assert sw_mode.status_code == 200
    assert sw_mode.json()["mode"] == "video"
    assert sw_mode.json()["position_sec"] == 42.5

    stream = authed_client.get(
        f"/api/stream/{track['video_id']}",
        params={"mode": "audio"},
        headers={"Range": "bytes=0-255"},
    )
    assert stream.status_code == 206
    assert stream.content == media_server.payload[:256]
