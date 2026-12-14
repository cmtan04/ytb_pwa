"""Contract tests for /api/auth/status, /login, /logout, cookie attributes, and 401 gate."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_auth_status_login_logout_contract(client: TestClient) -> None:
    status_before = client.get("/api/auth/status")
    assert status_before.status_code == 200
    assert status_before.json() == {"authenticated": False, "expires_at": None}

    # Wrong PIN returns 401 with attempts_remaining and never echoes PIN
    bad = client.post("/api/auth/login", json={"pin": "999999"})
    assert bad.status_code == 401
    body = bad.json()
    assert body["code"] == "INVALID_PIN"
    assert body["attempts_remaining"] == 4
    assert "999999" not in str(body)
    assert "246810" not in str(body)

    # Valid PIN sets HttpOnly SameSite=Lax cookie
    ok = client.post("/api/auth/login", json={"pin": "246810"})
    assert ok.status_code == 200
    assert ok.json()["authenticated"] is True
    assert ok.json()["expires_at"] is not None
    set_cookie = ok.headers.get("set-cookie", "").lower()
    assert "ytm_session=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie

    status_after = client.get("/api/auth/status")
    assert status_after.status_code == 200
    assert status_after.json()["authenticated"] is True

    # Logout clears session even if called unauthenticated
    out = client.post("/api/auth/logout")
    assert out.status_code == 200
    assert out.json() == {"authenticated": False}

    status_logged_out = client.get("/api/auth/status")
    assert status_logged_out.json() == {"authenticated": False, "expires_at": None}

    unauthed_logout = client.post("/api/auth/logout")
    assert unauthed_logout.status_code == 200


def test_cookie_secure_flag_gated_by_trust_proxy_headers(tmp_path, fake_youtube) -> None:
    cfg_untrusted = Settings(
        app_pin="246810",
        app_secret="test-secret-0123456789abcdef0123456789abcdef",
        trust_proxy_headers=False,
        db_path=str(tmp_path / "untrusted.db"),
    )
    app1 = create_app(settings=cfg_untrusted, youtube_service=fake_youtube)
    with TestClient(app1) as c1:
        r1 = c1.post(
            "/api/auth/login",
            json={"pin": "246810"},
            headers={"X-Forwarded-Proto": "https"},
        )
        assert r1.status_code == 200
        assert "; secure" not in r1.headers.get("set-cookie", "").lower()

    cfg_trusted = Settings(
        app_pin="246810",
        app_secret="test-secret-0123456789abcdef0123456789abcdef",
        trust_proxy_headers=True,
        db_path=str(tmp_path / "trusted.db"),
    )
    app2 = create_app(settings=cfg_trusted, youtube_service=fake_youtube)
    with TestClient(app2) as c2:
        r2 = c2.post(
            "/api/auth/login",
            json={"pin": "246810"},
            headers={"X-Forwarded-Proto": "https"},
        )
        assert r2.status_code == 200
        assert "; secure" in r2.headers.get("set-cookie", "").lower()
