"""SQLite WAL database connection manager and idempotent schema initialization."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted as ISO-8601 with Z suffix."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS playlists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK (length(trim(name)) BETWEEN 1 AND 100),
    source_url TEXT CHECK (source_url IS NULL OR length(source_url) <= 500),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS playlist_tracks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position >= 0),
    video_id TEXT NOT NULL CHECK (length(video_id) = 11),
    title TEXT NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 300),
    channel TEXT NOT NULL CHECK (length(trim(channel)) BETWEEN 1 AND 150),
    duration_sec INTEGER NOT NULL CHECK (duration_sec >= 0),
    thumbnail_url TEXT CHECK (thumbnail_url IS NULL OR length(thumbnail_url) <= 500),
    added_at TEXT NOT NULL,
    UNIQUE (playlist_id, position)
);

CREATE TABLE IF NOT EXISTS tv_sessions (
    room_id TEXT PRIMARY KEY CHECK (length(room_id) = 36),
    pairing_code TEXT NOT NULL CHECK (length(pairing_code) = 6),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'paired', 'expired')),
    stream_token_hash TEXT CHECK (stream_token_hash IS NULL OR length(stream_token_hash) = 64),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    paired_at TEXT
);

CREATE TABLE IF NOT EXISTS playback_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    current_index INTEGER NOT NULL DEFAULT -1 CHECK (current_index >= -1),
    position_sec REAL NOT NULL DEFAULT 0.0 CHECK (position_sec >= 0.0),
    mode TEXT NOT NULL DEFAULT 'audio' CHECK (mode IN ('audio', 'video')),
    shuffle INTEGER NOT NULL DEFAULT 0 CHECK (shuffle IN (0, 1)),
    repeat_mode TEXT NOT NULL DEFAULT 'none' CHECK (repeat_mode IN ('none', 'one', 'all')),
    is_playing INTEGER NOT NULL DEFAULT 0 CHECK (is_playing IN (0, 1)),
    active_tv_room_id TEXT REFERENCES tv_sessions(room_id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS queue_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    position INTEGER NOT NULL UNIQUE CHECK (position >= 0),
    video_id TEXT NOT NULL CHECK (length(video_id) = 11),
    title TEXT NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 300),
    channel TEXT NOT NULL CHECK (length(trim(channel)) BETWEEN 1 AND 150),
    duration_sec INTEGER NOT NULL CHECK (duration_sec >= 0),
    thumbnail_url TEXT CHECK (thumbnail_url IS NULL OR length(thumbnail_url) <= 500)
);

CREATE TABLE IF NOT EXISTS auth_sessions (
    token_hash TEXT PRIMARY KEY CHECK (length(token_hash) = 64),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_lockouts (
    client_key TEXT PRIMARY KEY CHECK (length(client_key) BETWEEN 1 AND 128),
    failed_attempts INTEGER NOT NULL DEFAULT 0 CHECK (failed_attempts BETWEEN 0 AND 5),
    locked_until TEXT,
    updated_at TEXT NOT NULL
);
"""


class Database:
    """Thread-safe SQLite helper using WAL mode and per-operation transactions."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connection() as conn:
            conn.executescript(SCHEMA_SQL)
            conn.execute(
                "INSERT OR IGNORE INTO playback_state (id, updated_at) VALUES (1, ?)",
                (utc_now_iso(),),
            )
