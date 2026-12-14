"""Unit tests for PlaylistService: CRUD, compaction, play-to-queue, and YouTube import."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.db import Database
from app.models import Track
from app.services.playlists import (
    PlaylistConflictError,
    PlaylistEmptyError,
    PlaylistImportFailedError,
    PlaylistService,
)
from app.services.queue import QueueService
from app.services.youtube import PlaylistExtractResult


def _track(idx: int) -> Track:
    vid = f"pltrk00000{idx}"[:11]
    return Track(
        video_id=vid,
        title=f"PL Song {idx}",
        channel="Channel",
        duration_sec=150 + idx,
    )


def test_playlist_crud_and_track_position_compaction(tmp_path: Path, fake_youtube) -> None:
    db = Database(str(tmp_path / "pl.db"))
    queue_svc = QueueService(db)
    svc = PlaylistService(db=db, queue_service=queue_svc, youtube_service=fake_youtube)

    created = svc.create_playlist("Road Trip")
    assert created.name == "Road Trip"
    assert created.track_count == 0

    with pytest.raises(PlaylistConflictError):
        svc.create_playlist("road trip")

    svc.add_track(created.id, _track(1))
    svc.add_track(created.id, _track(2))
    svc.add_track(created.id, _track(3))
    detail = svc.remove_track(created.id, 1)
    assert [t.position for t in detail.tracks] == [0, 1]
    assert [t.video_id for t in detail.tracks] == [_track(1).video_id, _track(3).video_id]

    renamed = svc.rename_playlist(created.id, "Night Drive")
    assert renamed.name == "Night Drive"

    q = svc.play_playlist(created.id, start_index=1, shuffle=True)
    assert q.current_index == 1
    assert q.shuffle is True
    assert q.is_playing is True
    assert len(q.items) == 2

    svc.delete_playlist(created.id)
    assert svc.list_playlists() == []


def test_playlist_import_cap_auto_suffix_and_empty_error(tmp_path: Path, fake_youtube) -> None:
    db = Database(str(tmp_path / "import.db"))
    queue_svc = QueueService(db)
    svc = PlaylistService(db=db, queue_service=queue_svc, youtube_service=fake_youtube)

    url = "https://www.youtube.com/playlist?list=PL123456"
    many_tracks = [
        Track(
            video_id=f"vid{i:08d}",
            title=f"Track {i}",
            channel="Uploader",
            duration_sec=120,
        )
        for i in range(205)
    ]
    fake_youtube.playlist_map[url] = PlaylistExtractResult(
        title="Big Mix",
        tracks=many_tracks,
        skipped_count=2,
        skipped_reasons=["Private or unavailable video"],
    )

    first = svc.import_playlist(url)
    assert first.playlist.name == "Big Mix"
    assert first.imported_count == 200
    assert first.skipped_count == 7
    assert any("200" in r for r in first.skipped_reasons)

    # Duplicate auto-name appends suffix
    second = svc.import_playlist(url)
    assert second.playlist.name == "Big Mix (2)"

    # Explicit custom duplicate raises PlaylistConflictError
    with pytest.raises(PlaylistConflictError):
        svc.import_playlist(url, custom_name="Big Mix")

    # Empty playlist cannot be played
    empty_pl = svc.create_playlist("Empty")
    with pytest.raises(PlaylistEmptyError):
        svc.play_playlist(empty_pl.id)

    # Playlist with zero playable tracks fails import
    zero_url = "https://www.youtube.com/playlist?list=PLZERO"
    fake_youtube.playlist_map[zero_url] = PlaylistExtractResult(
        title="All Private", tracks=[], skipped_count=3, skipped_reasons=["Private or unavailable video"]
    )
    with pytest.raises(PlaylistImportFailedError):
        svc.import_playlist(zero_url)
