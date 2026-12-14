"""Durable personal playlist CRUD, play-to-queue, and public YouTube playlist import."""

from __future__ import annotations

import sqlite3

from app.db import Database, utc_now_iso
from app.models import (
    PlaylistDetail,
    PlaylistImportResponse,
    PlaylistSummary,
    PlaylistTrackOut,
    QueueState,
    Track,
)
from app.services.queue import QueueService
from app.services.youtube import UpstreamUnavailableError, YouTubeService


class PlaylistNotFoundError(Exception):
    pass


class PlaylistConflictError(Exception):
    pass


class PlaylistEmptyError(Exception):
    pass


class PlaylistImportFailedError(Exception):
    pass


class PlaylistService:
    """Manages playlists and playlist_tracks in SQLite plus YouTube URL imports."""

    def __init__(
        self,
        db: Database,
        queue_service: QueueService,
        youtube_service: YouTubeService,
    ) -> None:
        self._db = db
        self._queue = queue_service
        self._yt = youtube_service

    def list_playlists(self) -> list[PlaylistSummary]:
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT p.*, COUNT(pt.id) AS track_count
                FROM playlists p
                LEFT JOIN playlist_tracks pt ON pt.playlist_id = p.id
                GROUP BY p.id
                ORDER BY p.updated_at DESC, p.id DESC
                """
            ).fetchall()
        return [self._row_to_summary(r) for r in rows]

    def create_playlist(self, name: str, source_url: str | None = None) -> PlaylistSummary:
        now = utc_now_iso()
        cleaned = name.strip()
        with self._db.connection() as conn:
            try:
                cur = conn.execute(
                    "INSERT INTO playlists (name, source_url, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    (cleaned, source_url, now, now),
                )
            except sqlite3.IntegrityError:
                raise PlaylistConflictError("Playlist name already exists") from None
            pl_id = cur.lastrowid
            row = conn.execute(
                "SELECT *, 0 AS track_count FROM playlists WHERE id = ?",
                (pl_id,),
            ).fetchone()
        return self._row_to_summary(row)

    def get_playlist(self, playlist_id: int) -> PlaylistDetail:
        with self._db.connection() as conn:
            return self._read_detail(conn, playlist_id)

    def rename_playlist(self, playlist_id: int, new_name: str) -> PlaylistSummary:
        cleaned = new_name.strip()
        now = utc_now_iso()
        with self._db.connection() as conn:
            exists = conn.execute("SELECT id FROM playlists WHERE id = ?", (playlist_id,)).fetchone()
            if exists is None:
                raise PlaylistNotFoundError("Playlist not found")
            try:
                conn.execute(
                    "UPDATE playlists SET name = ?, updated_at = ? WHERE id = ?",
                    (cleaned, now, playlist_id),
                )
            except sqlite3.IntegrityError:
                raise PlaylistConflictError("Playlist name already exists") from None
            row = conn.execute(
                """
                SELECT p.*, COUNT(pt.id) AS track_count
                FROM playlists p
                LEFT JOIN playlist_tracks pt ON pt.playlist_id = p.id
                WHERE p.id = ?
                GROUP BY p.id
                """,
                (playlist_id,),
            ).fetchone()
        return self._row_to_summary(row)

    def delete_playlist(self, playlist_id: int) -> None:
        with self._db.connection() as conn:
            cur = conn.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))
            if cur.rowcount == 0:
                raise PlaylistNotFoundError("Playlist not found")

    def add_track(self, playlist_id: int, track: Track) -> PlaylistDetail:
        now = utc_now_iso()
        with self._db.connection() as conn:
            if conn.execute("SELECT id FROM playlists WHERE id = ?", (playlist_id,)).fetchone() is None:
                raise PlaylistNotFoundError("Playlist not found")
            pos_row = conn.execute(
                "SELECT COALESCE(MAX(position), -1) + 1 AS next_pos FROM playlist_tracks WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchone()
            next_pos = int(pos_row["next_pos"])
            conn.execute(
                """
                INSERT INTO playlist_tracks (
                    playlist_id, position, video_id, title, channel, duration_sec, thumbnail_url, added_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    playlist_id,
                    next_pos,
                    track.video_id,
                    track.title,
                    track.channel,
                    track.duration_sec,
                    track.thumbnail_url,
                    now,
                ),
            )
            conn.execute("UPDATE playlists SET updated_at = ? WHERE id = ?", (now, playlist_id))
            return self._read_detail(conn, playlist_id)

    def remove_track(self, playlist_id: int, position: int) -> PlaylistDetail:
        now = utc_now_iso()
        with self._db.connection() as conn:
            if conn.execute("SELECT id FROM playlists WHERE id = ?", (playlist_id,)).fetchone() is None:
                raise PlaylistNotFoundError("Playlist not found")
            rows = conn.execute(
                "SELECT * FROM playlist_tracks WHERE playlist_id = ? ORDER BY position ASC",
                (playlist_id,),
            ).fetchall()
            if not 0 <= position < len(rows):
                raise PlaylistNotFoundError("Playlist track position not found")

            remaining = [r for idx, r in enumerate(rows) if idx != position]
            conn.execute("DELETE FROM playlist_tracks WHERE playlist_id = ?", (playlist_id,))
            for new_pos, r in enumerate(remaining):
                conn.execute(
                    """
                    INSERT INTO playlist_tracks (
                        playlist_id, position, video_id, title, channel, duration_sec, thumbnail_url, added_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        playlist_id,
                        new_pos,
                        r["video_id"],
                        r["title"],
                        r["channel"],
                        r["duration_sec"],
                        r["thumbnail_url"],
                        r["added_at"],
                    ),
                )
            conn.execute("UPDATE playlists SET updated_at = ? WHERE id = ?", (now, playlist_id))
            return self._read_detail(conn, playlist_id)

    def play_playlist(
        self, playlist_id: int, *, start_index: int = 0, shuffle: bool = False
    ) -> QueueState:
        detail = self.get_playlist(playlist_id)
        if not detail.tracks:
            raise PlaylistEmptyError("Cannot play an empty playlist")
        tracks = [
            Track(
                video_id=t.video_id,
                title=t.title,
                channel=t.channel,
                duration_sec=t.duration_sec,
                thumbnail_url=t.thumbnail_url,
            )
            for t in detail.tracks
        ]
        return self._queue.replace_with_tracks(
            tracks,
            current_index=start_index,
            shuffle=shuffle,
            is_playing=True,
        )

    def import_playlist(
        self, url: str, *, custom_name: str | None = None
    ) -> PlaylistImportResponse:
        try:
            extracted = self._yt.extract_playlist(url, max_tracks=200)
        except UpstreamUnavailableError as exc:
            raise PlaylistImportFailedError("Unable to extract YouTube playlist") from exc

        if not extracted.tracks:
            raise PlaylistImportFailedError("Playlist contains no playable tracks")

        now = utc_now_iso()
        with self._db.connection() as conn:
            if custom_name is not None:
                target_name = custom_name.strip()[:100]
                if conn.execute(
                    "SELECT id FROM playlists WHERE name = ?", (target_name,)
                ).fetchone():
                    raise PlaylistConflictError("Playlist name already exists")
            else:
                target_name = self._unique_auto_name(conn, extracted.title)

            cur = conn.execute(
                "INSERT INTO playlists (name, source_url, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (target_name, url, now, now),
            )
            pl_id = cur.lastrowid
            for pos, t in enumerate(extracted.tracks):
                conn.execute(
                    """
                    INSERT INTO playlist_tracks (
                        playlist_id, position, video_id, title, channel, duration_sec, thumbnail_url, added_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pl_id,
                        pos,
                        t.video_id,
                        t.title,
                        t.channel,
                        t.duration_sec,
                        t.thumbnail_url,
                        now,
                    ),
                )
            summary_row = conn.execute(
                """
                SELECT p.*, COUNT(pt.id) AS track_count
                FROM playlists p
                LEFT JOIN playlist_tracks pt ON pt.playlist_id = p.id
                WHERE p.id = ?
                GROUP BY p.id
                """,
                (pl_id,),
            ).fetchone()

        return PlaylistImportResponse(
            playlist=self._row_to_summary(summary_row),
            imported_count=len(extracted.tracks),
            skipped_count=extracted.skipped_count,
            skipped_reasons=extracted.skipped_reasons,
        )

    @staticmethod
    def _unique_auto_name(conn: sqlite3.Connection, base_title: str) -> str:
        base = base_title.strip()[:90] or "Imported Playlist"
        if not conn.execute("SELECT id FROM playlists WHERE name = ?", (base,)).fetchone():
            return base
        suffix = 2
        while True:
            candidate = f"{base[:90]} ({suffix})"
            if not conn.execute("SELECT id FROM playlists WHERE name = ?", (candidate,)).fetchone():
                return candidate
            suffix += 1

    def _read_detail(self, conn: sqlite3.Connection, playlist_id: int) -> PlaylistDetail:
        pl_row = conn.execute("SELECT * FROM playlists WHERE id = ?", (playlist_id,)).fetchone()
        if pl_row is None:
            raise PlaylistNotFoundError("Playlist not found")
        track_rows = conn.execute(
            "SELECT * FROM playlist_tracks WHERE playlist_id = ? ORDER BY position ASC",
            (playlist_id,),
        ).fetchall()
        tracks = [
            PlaylistTrackOut(
                position=r["position"],
                video_id=r["video_id"],
                title=r["title"],
                channel=r["channel"],
                duration_sec=r["duration_sec"],
                thumbnail_url=r["thumbnail_url"],
                added_at=r["added_at"],
            )
            for r in track_rows
        ]
        return PlaylistDetail(
            id=pl_row["id"],
            name=pl_row["name"],
            track_count=len(tracks),
            source_url=pl_row["source_url"],
            created_at=pl_row["created_at"],
            updated_at=pl_row["updated_at"],
            tracks=tracks,
        )

    @staticmethod
    def _row_to_summary(row: sqlite3.Row) -> PlaylistSummary:
        return PlaylistSummary(
            id=row["id"],
            name=row["name"],
            track_count=int(row["track_count"]),
            source_url=row["source_url"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
