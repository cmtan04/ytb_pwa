"""WebSocket integration tests for /ws/tv/{room_id}, /ws/remote/{room_id}, TTL, and sync."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.models import Track


def test_ws_rejects_unauthed_remote_and_unknown_or_expired_rooms(client: TestClient) -> None:
    # Unknown room on /ws/tv rejected with 4404
    with pytest.raises(WebSocketDisconnect) as exc_tv:
        with client.websocket_connect("/ws/tv/00000000-0000-0000-0000-000000000000"):
            pass
    assert exc_tv.value.code == 4404

    sess = client.post("/api/tv/sessions").json()
    room_id = sess["room_id"]

    # Unauthenticated /ws/remote rejected with 4401
    with pytest.raises(WebSocketDisconnect) as exc_remote:
        with client.websocket_connect(f"/ws/remote/{room_id}"):
            pass
    assert exc_remote.value.code == 4401

    # Expired pairing code returns 410 PAIRING_CODE_EXPIRED
    past_iso = (datetime.now(timezone.utc) - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with client.app.state.db.connection() as conn:
        conn.execute("UPDATE tv_sessions SET expires_at = ? WHERE room_id = ?", (past_iso, room_id))

    assert client.post("/api/auth/login", json={"pin": "246810"}).status_code == 200
    expired = client.post("/api/tv/pair", json={"pairing_code": sess["pairing_code"]})
    assert expired.status_code == 410
    assert expired.json()["code"] == "PAIRING_CODE_EXPIRED"


def test_tv_remote_sync_commands_track_ended_and_rest_queue_broadcast(client: TestClient) -> None:
    assert client.post("/api/auth/login", json={"pin": "246810"}).status_code == 200
    tracks = [
        Track(video_id="dQw4w9WgXcQ", title="One", channel="Ch1", duration_sec=100).model_dump(),
        Track(video_id="9bZkp7q19f0", title="Two", channel="Ch2", duration_sec=200).model_dump(),
    ]
    client.put("/api/queue", json={"items": tracks, "current_index": 0, "is_playing": False})

    sess = client.post("/api/tv/sessions").json()
    room_id = sess["room_id"]

    with client.websocket_connect(f"/ws/tv/{room_id}") as tv_ws:
        assert tv_ws.receive_json()["type"] == "pairing_pending"
        pair_resp = client.post("/api/tv/pair", json={"pairing_code": sess["pairing_code"]})
        assert pair_resp.status_code == 200
        paired = tv_ws.receive_json()
        assert paired["type"] == "paired"

        with client.websocket_connect(f"/ws/remote/{room_id}") as remote_ws:
            init_sync = remote_ws.receive_json()
            assert init_sync["type"] == "state_sync"
            assert init_sync["payload"]["pause_local"] is True

            # Remote sends play -> /tv gets command play, remote gets state_sync
            remote_ws.send_json({"type": "play", "payload": {"position_sec": 12.0}})
            tv_cmd = tv_ws.receive_json()
            assert tv_cmd["type"] == "command"
            assert tv_cmd["payload"]["action"] == "play"
            rem_sync = remote_ws.receive_json()
            assert rem_sync["type"] == "state_sync"
            assert rem_sync["payload"]["queue"]["is_playing"] is True

            # /tv reports tv_state -> remote receives tv_state
            tv_ws.send_json(
                {
                    "type": "tv_state",
                    "payload": {"position_sec": 25.0, "is_playing": True, "current_index": 0},
                }
            )
            tv_progress = remote_ws.receive_json()
            assert tv_progress["type"] == "tv_state"
            assert tv_progress["payload"]["position_sec"] == 25.0

            # /tv sends track_ended -> advances to index 1
            tv_ws.send_json({"type": "track_ended", "payload": {"current_index": 0}})
            next_cmd = tv_ws.receive_json()
            assert next_cmd["type"] == "command"
            assert next_cmd["payload"]["action"] == "load_track"
            assert next_cmd["payload"]["current_index"] == 1
            rem_next = remote_ws.receive_json()
            assert rem_next["type"] == "state_sync"
            assert rem_next["payload"]["queue"]["current_index"] == 1

            # Invalid remote command payload returns structured error instead of crashing WS
            remote_ws.send_json({"type": "seek", "payload": {"position_sec": "not-a-number"}})
            err_msg = remote_ws.receive_json()
            assert err_msg["type"] == "error"
            assert err_msg["payload"]["code"] == "INVALID_COMMAND"

            # REST PUT /api/queue broadcasts queue_update to /tv
            client.put("/api/queue", json={"repeat_mode": "all"})
            q_cmd = tv_ws.receive_json()
            assert q_cmd["type"] == "command"
            assert q_cmd["payload"]["action"] == "queue_update"
            assert q_cmd["payload"]["queue"]["repeat_mode"] == "all"
