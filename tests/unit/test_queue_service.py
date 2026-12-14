"""Unit tests for QueueService: durable CRUD, position compaction, shuffle/repeat navigation."""

from __future__ import annotations

from pathlib import Path

from app.db import Database
from app.models import QueueUpdateRequest, Track
from app.services.queue import QueueService


def _track(idx: int) -> Track:
    vid = f"track00000{idx}"[:11]
    return Track(
        video_id=vid,
        title=f"Song {idx}",
        channel=f"Artist {idx}",
        duration_sec=180 + idx,
        thumbnail_url=f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
    )


def test_queue_persistence_add_play_next_and_delete_compaction(tmp_path: Path) -> None:
    db = Database(str(tmp_path / "queue.db"))
    svc = QueueService(db)

    initial = svc.get_queue()
    assert initial.current_index == -1
    assert initial.items == []

    t1, t2, t3 = _track(1), _track(2), _track(3)
    svc.add_item(t1)
    svc.add_item(t2)
    q = svc.update_queue(QueueUpdateRequest(current_index=0, mode="video", position_sec=12.5))
    assert q.current_index == 0
    assert q.mode == "video"
    assert q.position_sec == 12.5

    # play_next inserts right after current_index (position 1)
    q_next = svc.add_item(t3, play_next=True)
    assert [item.video_id for item in q_next.items] == [t1.video_id, t3.video_id, t2.video_id]

    # Delete position 0 adjusts current_index and compacts positions
    q_del = svc.delete_item(0)
    assert [item.position for item in q_del.items] == [0, 1]
    assert [item.video_id for item in q_del.items] == [t3.video_id, t2.video_id]
    assert q_del.current_index == 0

    # Reload from fresh QueueService instance confirms durability
    reloaded = QueueService(db).get_queue()
    assert [item.video_id for item in reloaded.items] == [t3.video_id, t2.video_id]
    assert reloaded.mode == "video"


def test_queue_navigation_sequential_repeat_and_shuffle(tmp_path: Path) -> None:
    db = Database(str(tmp_path / "nav.db"))
    svc = QueueService(db)
    tracks = [_track(1), _track(2), _track(3)]
    svc.update_queue(
        QueueUpdateRequest(items=tracks, current_index=0, repeat_mode="none", is_playing=True)
    )

    # Sequential next -> 1 -> 2 -> end stops (repeat=none)
    assert svc.advance_next().current_index == 1
    assert svc.advance_next().current_index == 2
    end = svc.advance_next()
    assert end.current_index == 2
    assert end.is_playing is False

    # Repeat all wraps to 0
    svc.update_queue(QueueUpdateRequest(current_index=2, repeat_mode="all", is_playing=True))
    wrapped = svc.advance_next()
    assert wrapped.current_index == 0
    assert wrapped.is_playing is True

    # Repeat one keeps same index
    svc.update_queue(QueueUpdateRequest(current_index=1, repeat_mode="one", is_playing=True))
    assert svc.advance_next().current_index == 1

    # Prev restarts track when position_sec > 3 unless forced, else moves back
    svc.update_queue(QueueUpdateRequest(current_index=1, position_sec=10.0, repeat_mode="none"))
    restarted = svc.advance_prev(force_previous=False)
    assert restarted.current_index == 1
    assert restarted.position_sec == 0.0

    svc.update_queue(QueueUpdateRequest(current_index=1, position_sec=1.0))
    prev = svc.advance_prev()
    assert prev.current_index == 0

    # Shuffle picks another index when multiple tracks exist
    svc.update_queue(QueueUpdateRequest(current_index=0, shuffle=True, repeat_mode="none"))
    shuffled = svc.advance_next(rng_choice=lambda choices: choices[-1])
    assert shuffled.current_index in {1, 2}
    assert shuffled.current_index != 0
