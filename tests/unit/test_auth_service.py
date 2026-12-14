"""Unit tests for AuthService: HMAC-SHA256 sessions, 30d expiry, 5-fail/15m lockout, proxy IP."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import Settings
from app.db import Database
from app.services.auth import AuthService


def _make_auth(tmp_path: Path, trust_proxy: bool = False):
    now = [datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)]
    cfg = Settings(
        app_pin="246810",
        app_secret="secret-key-for-unit-tests",
        trust_proxy_headers=trust_proxy,
        db_path=str(tmp_path / "auth.db"),
    )
    db = Database(cfg.db_path)
    svc = AuthService(db=db, settings=cfg, clock=lambda: now[0])
    return svc, db, now


def test_pin_login_creates_hmac_hashed_30_day_session_and_logout_revokes(tmp_path: Path) -> None:
    svc, db, now = _make_auth(tmp_path)

    res = svc.attempt_login("246810", client_key="127.0.0.1")
    assert res.authenticated is True
    assert res.raw_token is not None
    assert res.expires_at is not None

    # Token is stored as HMAC-SHA256 hex digest, never plaintext
    with db.connection() as conn:
        row = conn.execute("SELECT token_hash, expires_at FROM auth_sessions").fetchone()
    assert row is not None
    assert len(row["token_hash"]) == 64
    assert row["token_hash"] != res.raw_token

    verified = svc.verify_session(res.raw_token)
    assert verified is not None

    # Still valid at 29 days, expired at 30 days + 1 second
    now[0] += timedelta(days=29)
    assert svc.verify_session(res.raw_token) is not None
    now[0] += timedelta(days=1, seconds=1)
    assert svc.verify_session(res.raw_token) is None

    # Fresh login + logout invalidates immediately
    res2 = svc.attempt_login("246810", client_key="127.0.0.1")
    assert res2.raw_token is not None
    svc.logout(res2.raw_token)
    assert svc.verify_session(res2.raw_token) is None


def test_lockout_after_5_failures_for_15_minutes_and_auto_reset(tmp_path: Path) -> None:
    svc, _, now = _make_auth(tmp_path)

    for expected_remaining in (4, 3, 2, 1):
        res = svc.attempt_login("000000", client_key="10.0.0.5")
        assert res.authenticated is False
        assert res.locked_out is False
        assert res.attempts_remaining == expected_remaining

    # 5th consecutive failure triggers 15-minute lockout
    fifth = svc.attempt_login("000000", client_key="10.0.0.5")
    assert fifth.authenticated is False
    assert fifth.locked_out is True
    assert fifth.retry_after_sec == 900

    # Even valid PIN is blocked during lockout without extending locked_until
    now[0] += timedelta(minutes=5)
    during_lock = svc.attempt_login("246810", client_key="10.0.0.5")
    assert during_lock.authenticated is False
    assert during_lock.locked_out is True
    assert during_lock.retry_after_sec == 600

    # After 15 minutes total, lockout resets and valid PIN succeeds
    now[0] += timedelta(minutes=10)
    after_lock = svc.attempt_login("246810", client_key="10.0.0.5")
    assert after_lock.authenticated is True
    assert after_lock.raw_token is not None


def test_client_key_respects_trust_proxy_headers_flag(tmp_path: Path) -> None:
    untrusted_svc, _, _ = _make_auth(tmp_path / "a", trust_proxy=False)
    assert (
        untrusted_svc.resolve_client_key("192.168.1.10", "203.0.113.9, 10.0.0.1")
        == "192.168.1.10"
    )

    trusted_svc, _, _ = _make_auth(tmp_path / "b", trust_proxy=True)
    assert (
        trusted_svc.resolve_client_key("127.0.0.1", "203.0.113.9, 10.0.0.1")
        == "203.0.113.9"
    )
