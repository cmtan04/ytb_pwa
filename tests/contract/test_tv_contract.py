"""Contract tests for /api/tv/sessions, /pair, /unpair, and scoped tv_token stream auth."""

from __future__ import annotations

import re

from fastapi.testclient import TestClient

from app.models import PAIRING_CODE_RE


def test_tv_session_creation_pairing_conflicts_and_scoped_stream_token(
    client: TestClient, media_server
) -> None:
    # /tv page and session creation are public (no PIN)
    tv_html = client.get("/tv")
    assert tv_html.status_code == 200

    sess_resp = client.post("/api/tv/sessions")
    assert sess_resp.status_code == 201
    sess = sess_resp.json()
    assert len(sess["room_id"]) == 36
    assert PAIRING_CODE_RE.fullmatch(sess["pairing_code"])
    assert "<svg" in sess["qr_svg"]
    assert f"/?pair={sess['pairing_code']}" in sess["qr_svg"]

    # Unauthenticated controller cannot pair or unpair
    assert client.post("/api/tv/pair", json={"pairing_code": sess["pairing_code"]}).status_code == 401
    assert client.post("/api/tv/unpair").status_code == 401

    # Authenticate controller
    assert client.post("/api/auth/login", json={"pin": "246810"}).status_code == 200

    # Unknown code returns 404
    bad_pair = client.post("/api/tv/pair", json={"pairing_code": "ZZZZZZ"})
    assert bad_pair.status_code == 404
    assert bad_pair.json()["code"] == "PAIRING_CODE_INVALID"

    # Valid pairing (case-insensitive) succeeds with pause_local=true
    pair_ok = client.post("/api/tv/pair", json={"pairing_code": sess["pairing_code"].lower()})
    assert pair_ok.status_code == 200
    body = pair_ok.json()
    assert body["room_id"] == sess["room_id"]
    assert body["pause_local"] is True
    assert "queue" in body

    # Re-pairing same code returns 409 PAIRING_CODE_ALREADY_PAIRED
    dup_pair = client.post("/api/tv/pair", json={"pairing_code": sess["pairing_code"]})
    assert dup_pair.status_code == 409
    assert dup_pair.json()["code"] == "PAIRING_CODE_ALREADY_PAIRED"

    # Unpair is idempotent
    assert client.post("/api/tv/unpair").json() == {"unpaired": True}
    assert client.post("/api/tv/unpair").json() == {"unpaired": True}


def test_tv_stream_token_only_works_while_paired(client: TestClient, media_server) -> None:
    sess = client.post("/api/tv/sessions").json()
    room_id = sess["room_id"]
    code = sess["pairing_code"]

    # Connect /ws/tv before pairing -> receives pairing_pending, no stream_token
    with client.websocket_connect(f"/ws/tv/{room_id}") as tv_ws:
        pending_msg = tv_ws.receive_json()
        assert pending_msg["type"] == "pairing_pending"

        # Login controller in another client session & pair
        assert client.post("/api/auth/login", json={"pin": "246810"}).status_code == 200
        assert client.post("/api/tv/pair", json={"pairing_code": code}).status_code == 200

        paired_msg = tv_ws.receive_json()
        assert paired_msg["type"] == "paired"
        stream_token = paired_msg["payload"]["stream_token"]
        assert stream_token

        # Unauthenticated client can stream ONLY with valid tv_token
        with TestClient(client.app) as tv_http:
            ok = tv_http.get(
                "/api/stream/dQw4w9WgXcQ",
                params={"mode": "video", "tv_token": stream_token},
                headers={"Range": "bytes=0-127"},
            )
            assert ok.status_code == 206
            assert len(ok.content) == 128

            # Unpair invalidates stream_token immediately
            assert client.post("/api/tv/unpair").status_code == 200
            unpaired_msg = tv_ws.receive_json()
            assert unpaired_msg["type"] == "unpaired"

            revoked = tv_http.get(
                "/api/stream/dQw4w9WgXcQ",
                params={"mode": "video", "tv_token": stream_token},
            )
            assert revoked.status_code == 401
