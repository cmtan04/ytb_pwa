"""TV pairing sessions, offline segno SVG QR generation, and WebSocket room coordination."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Any, Callable

import segno
from fastapi import WebSocket

from app.config import Settings
from app.db import Database
from app.models import QueueState
from app.services.queue import QueueService

PAIRING_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
PAIRING_TTL = timedelta(minutes=5)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class PairingCodeInvalidError(Exception):
    pass


class PairingCodeExpiredError(Exception):
    pass


class PairingAlreadyPairedError(Exception):
    pass


@dataclass(frozen=True)
class CreatedTVSession:
    room_id: str
    pairing_code: str
    qr_svg: str
    expires_at: str


@dataclass(frozen=True)
class PairedTVResult:
    room_id: str
    paired_at: str
    stream_token: str
    queue: QueueState
    replaced_room_ids: list[str]


class TVService:
    """Manages TVPairingSession lifecycle, scoped stream tokens, and active WebSockets."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        queue_service: QueueService,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._db = db
        self._settings = settings
        self._queue = queue_service
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self.tv_sockets: dict[str, set[WebSocket]] = {}
        self.remote_sockets: dict[str, set[WebSocket]] = {}
        self._live_stream_tokens: dict[str, str] = {}

    def hash_stream_token(self, raw_token: str) -> str:
        return hmac.new(
            self._settings.app_secret.encode("utf-8"),
            raw_token.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def build_qr_svg(self, pair_url: str) -> str:
        qr = segno.make(pair_url, error="m")
        svg = qr.svg_inline(scale=5, border=2)
        safe_url = escape(pair_url, quote=True)
        return svg.replace("<svg ", f'<svg data-pair-url="{safe_url}" ', 1)

    def create_session(self, origin: str) -> CreatedTVSession:
        now = self._clock()
        now_iso = _iso(now)
        expires_iso = _iso(now + PAIRING_TTL)
        room_id = str(uuid.uuid4())

        with self._db.connection() as conn:
            conn.execute(
                "UPDATE tv_sessions SET status = 'expired' WHERE status = 'pending' AND expires_at <= ?",
                (now_iso,),
            )
            active_codes = {
                r["pairing_code"]
                for r in conn.execute(
                    "SELECT pairing_code FROM tv_sessions WHERE status IN ('pending', 'paired')"
                ).fetchall()
            }
            code = "".join(secrets.choice(PAIRING_ALPHABET) for _ in range(6))
            while code in active_codes:
                code = "".join(secrets.choice(PAIRING_ALPHABET) for _ in range(6))

            conn.execute(
                """
                INSERT INTO tv_sessions (room_id, pairing_code, status, stream_token_hash, created_at, expires_at, paired_at)
                VALUES (?, ?, 'pending', NULL, ?, ?, NULL)
                """,
                (room_id, code, now_iso, expires_iso),
            )

        clean_origin = origin.rstrip("/")
        pair_url = f"{clean_origin}/?pair={code}"
        return CreatedTVSession(
            room_id=room_id,
            pairing_code=code,
            qr_svg=self.build_qr_svg(pair_url),
            expires_at=expires_iso,
        )

    def get_session(self, room_id: str) -> dict[str, Any] | None:
        now_iso = _iso(self._clock())
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM tv_sessions WHERE room_id = ?",
                (room_id,),
            ).fetchone()
            if row is None:
                return None
            if row["status"] == "pending" and now_iso >= row["expires_at"]:
                conn.execute(
                    "UPDATE tv_sessions SET status = 'expired' WHERE room_id = ?",
                    (room_id,),
                )
                row = conn.execute(
                    "SELECT * FROM tv_sessions WHERE room_id = ?",
                    (room_id,),
                ).fetchone()
            return dict(row) if row else None

    def pair_by_code(self, pairing_code: str) -> PairedTVResult:
        normalized = pairing_code.strip().upper()
        now = self._clock()
        now_iso = _iso(now)

        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM tv_sessions WHERE pairing_code = ? ORDER BY created_at DESC LIMIT 1",
                (normalized,),
            ).fetchone()
            if row is None:
                raise PairingCodeInvalidError("Pairing code not found")
            if row["status"] == "paired":
                raise PairingAlreadyPairedError("Pairing code already paired")
            if row["status"] == "expired" or now >= _parse_iso(row["expires_at"]):
                conn.execute(
                    "UPDATE tv_sessions SET status = 'expired', stream_token_hash = NULL WHERE room_id = ?",
                    (row["room_id"],),
                )
                raise PairingCodeExpiredError("Pairing code expired")

            replaced_rows = conn.execute(
                "SELECT room_id FROM tv_sessions WHERE status = 'paired' AND room_id != ?",
                (row["room_id"],),
            ).fetchall()
            replaced_ids = [r["room_id"] for r in replaced_rows]

            conn.execute(
                "UPDATE tv_sessions SET status = 'expired', stream_token_hash = NULL WHERE status = 'paired'"
            )

            raw_token = secrets.token_urlsafe(32)
            token_hash = self.hash_stream_token(raw_token)
            conn.execute(
                """
                UPDATE tv_sessions
                SET status = 'paired', stream_token_hash = ?, paired_at = ?
                WHERE room_id = ?
                """,
                (token_hash, now_iso, row["room_id"]),
            )
            conn.execute(
                "UPDATE playback_state SET active_tv_room_id = ?, updated_at = ? WHERE id = 1",
                (row["room_id"], now_iso),
            )

        for rid in replaced_ids:
            self._live_stream_tokens.pop(rid, None)
        self._live_stream_tokens[row["room_id"]] = raw_token

        queue = self._queue.get_queue()
        return PairedTVResult(
            room_id=row["room_id"],
            paired_at=now_iso,
            stream_token=raw_token,
            queue=queue,
            replaced_room_ids=replaced_ids,
        )

    def unpair_active(self) -> list[str]:
        now_iso = _iso(self._clock())
        with self._db.connection() as conn:
            rows = conn.execute("SELECT room_id FROM tv_sessions WHERE status = 'paired'").fetchall()
            room_ids = [r["room_id"] for r in rows]
            conn.execute(
                "UPDATE tv_sessions SET status = 'expired', stream_token_hash = NULL WHERE status = 'paired'"
            )
            conn.execute(
                "UPDATE playback_state SET active_tv_room_id = NULL, updated_at = ? WHERE id = 1",
                (now_iso,),
            )
        for rid in room_ids:
            self._live_stream_tokens.pop(rid, None)
        return room_ids

    def verify_stream_token(self, raw_token: str | None) -> bool:
        if not raw_token:
            return False
        token_hash = self.hash_stream_token(raw_token)
        with self._db.connection() as conn:
            row = conn.execute(
                """
                SELECT s.room_id
                FROM tv_sessions s
                JOIN playback_state p ON p.active_tv_room_id = s.room_id
                WHERE s.status = 'paired' AND s.stream_token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
            return row is not None

    def get_live_stream_token(self, room_id: str) -> str | None:
        return self._live_stream_tokens.get(room_id)

    async def send_to_tv(self, room_id: str, message: dict[str, Any]) -> None:
        sockets = list(self.tv_sockets.get(room_id, ()))
        for ws in sockets:
            try:
                await ws.send_json(message)
            except Exception:
                self.tv_sockets.get(room_id, set()).discard(ws)

    async def send_to_remotes(self, room_id: str, message: dict[str, Any]) -> None:
        sockets = list(self.remote_sockets.get(room_id, ()))
        for ws in sockets:
            try:
                await ws.send_json(message)
            except Exception:
                self.remote_sockets.get(room_id, set()).discard(ws)

    async def broadcast_queue_update(self, queue: QueueState) -> None:
        room_id = queue.active_tv_room_id
        if not room_id:
            return
        q_dict = queue.model_dump()
        await self.send_to_tv(
            room_id,
            {
                "type": "command",
                "payload": {
                    "action": "queue_update",
                    "position_sec": queue.position_sec,
                    "current_index": queue.current_index,
                    "queue": q_dict,
                },
            },
        )
        await self.send_to_remotes(
            room_id,
            {
                "type": "state_sync",
                "payload": {
                    "queue": q_dict,
                    "tv_connected": bool(self.tv_sockets.get(room_id)),
                    "pause_local": True,
                },
            },
        )
