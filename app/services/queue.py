"""Durable PlaybackQueue & QueueItem persistence and shuffle/repeat navigation."""

from __future__ import annotations

import random
import sqlite3
from typing import Callable

from app.db import Database, utc_now_iso
from app.models import QueueItemOut, QueueState, QueueUpdateRequest, Track


class QueueItemNotFoundError(Exception):
    """Raised when attempting to remove a non-existent queue position."""


class QueueValidationError(Exception):
    """Raised when queue update indices are invalid."""


class QueueService:
    """Manages singleton playback_state and ordered queue_items in SQLite."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def get_queue(self) -> QueueState:
        with self._db.connection() as conn:
            return self._read_queue(conn)

    def update_queue(self, update: QueueUpdateRequest) -> QueueState:
        with self._db.connection() as conn:
            state = self._read_queue(conn)
            item_count = len(state.items)

            if update.items is not None:
                self._replace_items(conn, update.items)
                item_count = len(update.items)

            next_index = state.current_index if update.current_index is None else update.current_index
            if item_count == 0:
                next_index = -1
            elif next_index >= item_count:
                raise QueueValidationError("current_index exceeds queue length")
            elif next_index < 0 and update.items is not None and item_count > 0:
                next_index = 0

            next_pos = state.position_sec if update.position_sec is None else update.position_sec
            next_mode = state.mode if update.mode is None else update.mode
            next_shuffle = state.shuffle if update.shuffle is None else update.shuffle
            next_repeat = state.repeat_mode if update.repeat_mode is None else update.repeat_mode
            next_playing = state.is_playing if update.is_playing is None else update.is_playing

            conn.execute(
                """
                UPDATE playback_state
                SET current_index = ?, position_sec = ?, mode = ?, shuffle = ?,
                    repeat_mode = ?, is_playing = ?, updated_at = ?
                WHERE id = 1
                """,
                (
                    next_index,
                    float(next_pos),
                    next_mode,
                    int(next_shuffle),
                    next_repeat,
                    int(next_playing),
                    utc_now_iso(),
                ),
            )
            return self._read_queue(conn)

    def replace_with_tracks(
        self,
        tracks: list[Track],
        *,
        current_index: int = 0,
        shuffle: bool | None = None,
        is_playing: bool = True,
    ) -> QueueState:
        with self._db.connection() as conn:
            state = self._read_queue(conn)
            self._replace_items(conn, tracks)
            if not tracks:
                idx = -1
            elif not 0 <= current_index < len(tracks):
                raise QueueValidationError("start_index out of range")
            else:
                idx = current_index

            next_shuffle = state.shuffle if shuffle is None else shuffle
            conn.execute(
                """
                UPDATE playback_state
                SET current_index = ?, position_sec = 0.0, shuffle = ?, is_playing = ?, updated_at = ?
                WHERE id = 1
                """,
                (idx, int(next_shuffle), int(is_playing and idx >= 0), utc_now_iso()),
            )
            return self._read_queue(conn)

    def add_item(self, track: Track, *, play_next: bool = False) -> QueueState:
        with self._db.connection() as conn:
            state = self._read_queue(conn)
            tracks = [
                Track(
                    video_id=i.video_id,
                    title=i.title,
                    channel=i.channel,
                    duration_sec=i.duration_sec,
                    thumbnail_url=i.thumbnail_url,
                )
                for i in state.items
            ]
            if play_next and state.current_index >= 0:
                insert_at = min(len(tracks), state.current_index + 1)
                tracks.insert(insert_at, track)
            else:
                tracks.append(track)

            self._replace_items(conn, tracks)
            next_index = state.current_index if state.current_index >= 0 else 0
            conn.execute(
                "UPDATE playback_state SET current_index = ?, updated_at = ? WHERE id = 1",
                (next_index, utc_now_iso()),
            )
            return self._read_queue(conn)

    def delete_item(self, position: int) -> QueueState:
        with self._db.connection() as conn:
            state = self._read_queue(conn)
            if not 0 <= position < len(state.items):
                raise QueueItemNotFoundError("Queue item position not found")

            remaining = [
                Track(
                    video_id=i.video_id,
                    title=i.title,
                    channel=i.channel,
                    duration_sec=i.duration_sec,
                    thumbnail_url=i.thumbnail_url,
                )
                for idx, i in enumerate(state.items)
                if idx != position
            ]
            self._replace_items(conn, remaining)

            if not remaining:
                next_index = -1
                next_pos = 0.0
                next_playing = 0
            else:
                next_playing = int(state.is_playing)
                if position < state.current_index:
                    next_index = state.current_index - 1
                    next_pos = state.position_sec
                elif position == state.current_index:
                    next_index = min(position, len(remaining) - 1)
                    next_pos = 0.0
                else:
                    next_index = state.current_index
                    next_pos = state.position_sec

            conn.execute(
                """
                UPDATE playback_state
                SET current_index = ?, position_sec = ?, is_playing = ?, updated_at = ?
                WHERE id = 1
                """,
                (next_index, next_pos, next_playing, utc_now_iso()),
            )
            return self._read_queue(conn)

    def advance_next(
        self, rng_choice: Callable[[list[int]], int] = random.choice
    ) -> QueueState:
        with self._db.connection() as conn:
            state = self._read_queue(conn)
            count = len(state.items)
            if count == 0:
                return state

            cur = max(0, state.current_index)
            if state.repeat_mode == "one":
                next_idx = cur
                playing = True
            elif state.shuffle and count > 1:
                candidates = [i for i in range(count) if i != cur]
                next_idx = rng_choice(candidates)
                playing = True
            elif cur + 1 < count:
                next_idx = cur + 1
                playing = True
            elif state.repeat_mode == "all":
                next_idx = 0
                playing = True
            else:
                next_idx = count - 1
                playing = False

            conn.execute(
                """
                UPDATE playback_state
                SET current_index = ?, position_sec = 0.0, is_playing = ?, updated_at = ?
                WHERE id = 1
                """,
                (next_idx, int(playing), utc_now_iso()),
            )
            return self._read_queue(conn)

    def advance_prev(self, *, force_previous: bool = True) -> QueueState:
        with self._db.connection() as conn:
            state = self._read_queue(conn)
            count = len(state.items)
            if count == 0:
                return state

            cur = max(0, state.current_index)
            if not force_previous and state.position_sec > 3.0:
                prev_idx = cur
            elif cur > 0:
                prev_idx = cur - 1
            elif state.repeat_mode == "all":
                prev_idx = count - 1
            else:
                prev_idx = 0

            conn.execute(
                """
                UPDATE playback_state
                SET current_index = ?, position_sec = 0.0, is_playing = 1, updated_at = ?
                WHERE id = 1
                """,
                (prev_idx, utc_now_iso()),
            )
            return self._read_queue(conn)

    @staticmethod
    def _replace_items(conn: sqlite3.Connection, tracks: list[Track]) -> None:
        conn.execute("DELETE FROM queue_items")
        for pos, t in enumerate(tracks):
            conn.execute(
                """
                INSERT INTO queue_items (position, video_id, title, channel, duration_sec, thumbnail_url)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (pos, t.video_id, t.title, t.channel, t.duration_sec, t.thumbnail_url),
            )

    @staticmethod
    def _read_queue(conn: sqlite3.Connection) -> QueueState:
        state_row = conn.execute("SELECT * FROM playback_state WHERE id = 1").fetchone()
        item_rows = conn.execute("SELECT * FROM queue_items ORDER BY position ASC").fetchall()
        items = [
            QueueItemOut(
                position=r["position"],
                video_id=r["video_id"],
                title=r["title"],
                channel=r["channel"],
                duration_sec=r["duration_sec"],
                thumbnail_url=r["thumbnail_url"],
            )
            for r in item_rows
        ]
        return QueueState(
            current_index=state_row["current_index"],
            position_sec=state_row["position_sec"],
            mode=state_row["mode"],
            shuffle=bool(state_row["shuffle"]),
            repeat_mode=state_row["repeat_mode"],
            is_playing=bool(state_row["is_playing"]),
            active_tv_room_id=state_row["active_tv_room_id"],
            updated_at=state_row["updated_at"],
            items=items,
        )
