"""Personal PIN verification, HMAC-SHA256 30-day sessions, and 5-fail/15m IP lockouts."""

from __future__ import annotations

import hashlib
import hmac
import math
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from app.config import Settings
from app.db import Database

SESSION_TTL = timedelta(days=30)
LOCKOUT_DURATION = timedelta(minutes=15)
MAX_FAILED_ATTEMPTS = 5


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


@dataclass(frozen=True)
class LoginOutcome:
    authenticated: bool
    raw_token: str | None = None
    expires_at: str | None = None
    attempts_remaining: int | None = None
    locked_out: bool = False
    retry_after_sec: int = 0


class AuthService:
    """Handles constant-time PIN checks, durable sessions, and per-IP failure lockouts."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._db = db
        self._settings = settings
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def hash_token(self, raw_token: str) -> str:
        return hmac.new(
            self._settings.app_secret.encode("utf-8"),
            raw_token.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def resolve_client_key(self, peer_host: str | None, x_forwarded_for: str | None) -> str:
        candidate = peer_host or "unknown"
        if self._settings.trust_proxy_headers and x_forwarded_for:
            first_hop = x_forwarded_for.split(",")[0].strip()
            if first_hop:
                candidate = first_hop
        return candidate[:128] or "unknown"

    def attempt_login(self, pin: str, client_key: str) -> LoginOutcome:
        now = self._clock()
        now_iso = _iso(now)
        key = (client_key.strip() or "unknown")[:128]

        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT failed_attempts, locked_until FROM auth_lockouts WHERE client_key = ?",
                (key,),
            ).fetchone()

            failed_attempts = 0
            if row is not None:
                locked_until_raw = row["locked_until"]
                if locked_until_raw:
                    locked_until = _parse_iso(locked_until_raw)
                    if now < locked_until:
                        retry_sec = max(1, math.ceil((locked_until - now).total_seconds()))
                        return LoginOutcome(
                            authenticated=False,
                            locked_out=True,
                            retry_after_sec=retry_sec,
                        )
                    # Lockout expired -> reset before evaluating PIN
                    conn.execute("DELETE FROM auth_lockouts WHERE client_key = ?", (key,))
                else:
                    failed_attempts = int(row["failed_attempts"])

            pin_ok = hmac.compare_digest(
                pin.strip().encode("utf-8"),
                self._settings.app_pin.encode("utf-8"),
            )
            if pin_ok:
                conn.execute("DELETE FROM auth_lockouts WHERE client_key = ?", (key,))
                raw_token = secrets.token_urlsafe(32)
                token_hash = self.hash_token(raw_token)
                expires_at = _iso(now + SESSION_TTL)
                conn.execute(
                    "INSERT INTO auth_sessions (token_hash, created_at, expires_at) VALUES (?, ?, ?)",
                    (token_hash, now_iso, expires_at),
                )
                return LoginOutcome(
                    authenticated=True,
                    raw_token=raw_token,
                    expires_at=expires_at,
                )

            new_failures = min(MAX_FAILED_ATTEMPTS, failed_attempts + 1)
            if new_failures >= MAX_FAILED_ATTEMPTS:
                locked_until_dt = now + LOCKOUT_DURATION
                locked_until_iso = _iso(locked_until_dt)
                conn.execute(
                    """
                    INSERT INTO auth_lockouts (client_key, failed_attempts, locked_until, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(client_key) DO UPDATE SET
                        failed_attempts = excluded.failed_attempts,
                        locked_until = excluded.locked_until,
                        updated_at = excluded.updated_at
                    """,
                    (key, MAX_FAILED_ATTEMPTS, locked_until_iso, now_iso),
                )
                return LoginOutcome(
                    authenticated=False,
                    locked_out=True,
                    retry_after_sec=int(LOCKOUT_DURATION.total_seconds()),
                )

            conn.execute(
                """
                INSERT INTO auth_lockouts (client_key, failed_attempts, locked_until, updated_at)
                VALUES (?, ?, NULL, ?)
                ON CONFLICT(client_key) DO UPDATE SET
                    failed_attempts = excluded.failed_attempts,
                    locked_until = NULL,
                    updated_at = excluded.updated_at
                """,
                (key, new_failures, now_iso),
            )
            return LoginOutcome(
                authenticated=False,
                attempts_remaining=MAX_FAILED_ATTEMPTS - new_failures,
            )

    def verify_session(self, raw_token: str | None) -> str | None:
        """Return session expires_at if raw_token is valid and unexpired, else None."""
        if not raw_token:
            return None
        token_hash = self.hash_token(raw_token)
        now = self._clock()
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT expires_at FROM auth_sessions WHERE token_hash = ?",
                (token_hash,),
            ).fetchone()
            if row is None:
                return None
            expires_at = _parse_iso(row["expires_at"])
            if now >= expires_at:
                conn.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (token_hash,))
                return None
            return row["expires_at"]

    def logout(self, raw_token: str | None) -> None:
        if not raw_token:
            return
        token_hash = self.hash_token(raw_token)
        with self._db.connection() as conn:
            conn.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (token_hash,))
