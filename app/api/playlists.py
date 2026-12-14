"""Authenticated personal playlist CRUD, play-to-queue, and YouTube import REST API."""

from __future__ import annotations

import anyio
from fastapi import APIRouter, Body, Depends, HTTPException, Path, Request, Response

from app.api.auth import require_controller_session
from app.models import (
    PlaylistCreateRequest,
    PlaylistDetail,
    PlaylistImportRequest,
    PlaylistImportResponse,
    PlaylistPlayRequest,
    PlaylistRenameRequest,
    PlaylistSummary,
    QueueState,
    Track,
    validate_youtube_playlist_url,
)
from app.services.playlists import (
    PlaylistConflictError,
    PlaylistEmptyError,
    PlaylistImportFailedError,
    PlaylistNotFoundError,
    PlaylistService,
)
from app.services.queue import QueueValidationError

router = APIRouter(
    prefix="/api/playlists",
    tags=["playlists"],
    dependencies=[Depends(require_controller_session)],
)


def get_playlist_service(request: Request) -> PlaylistService:
    return request.app.state.playlists


@router.get("")
async def list_playlists(
    svc: PlaylistService = Depends(get_playlist_service),
) -> dict[str, list[PlaylistSummary]]:
    return {"items": svc.list_playlists()}


@router.post("", response_model=PlaylistSummary, status_code=201)
async def create_playlist(
    payload: PlaylistCreateRequest,
    svc: PlaylistService = Depends(get_playlist_service),
) -> PlaylistSummary:
    try:
        return svc.create_playlist(payload.name)
    except PlaylistConflictError:
        raise HTTPException(
            status_code=409,
            detail={"detail": "Playlist name already exists", "code": "PLAYLIST_EXISTS"},
        ) from None


@router.post("/import", response_model=PlaylistImportResponse, status_code=201)
async def import_playlist(
    payload: PlaylistImportRequest,
    svc: PlaylistService = Depends(get_playlist_service),
) -> PlaylistImportResponse:
    try:
        validated_url = validate_youtube_playlist_url(payload.url)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"detail": str(exc), "code": "INVALID_PLAYLIST_URL"},
        ) from None

    try:
        return await anyio.to_thread.run_sync(
            lambda: svc.import_playlist(validated_url, custom_name=payload.name)
        )
    except PlaylistConflictError:
        raise HTTPException(
            status_code=409,
            detail={"detail": "Playlist name already exists", "code": "PLAYLIST_EXISTS"},
        ) from None
    except PlaylistImportFailedError:
        raise HTTPException(
            status_code=502,
            detail={"detail": "Failed to import playable tracks from URL", "code": "IMPORT_FAILED"},
        ) from None


@router.get("/{playlist_id}", response_model=PlaylistDetail)
async def get_playlist(
    playlist_id: int = Path(..., ge=1),
    svc: PlaylistService = Depends(get_playlist_service),
) -> PlaylistDetail:
    try:
        return svc.get_playlist(playlist_id)
    except PlaylistNotFoundError:
        raise HTTPException(
            status_code=404,
            detail={"detail": "Playlist not found", "code": "PLAYLIST_NOT_FOUND"},
        ) from None


@router.patch("/{playlist_id}", response_model=PlaylistSummary)
async def rename_playlist(
    payload: PlaylistRenameRequest,
    playlist_id: int = Path(..., ge=1),
    svc: PlaylistService = Depends(get_playlist_service),
) -> PlaylistSummary:
    try:
        return svc.rename_playlist(playlist_id, payload.name)
    except PlaylistNotFoundError:
        raise HTTPException(
            status_code=404,
            detail={"detail": "Playlist not found", "code": "PLAYLIST_NOT_FOUND"},
        ) from None
    except PlaylistConflictError:
        raise HTTPException(
            status_code=409,
            detail={"detail": "Playlist name already exists", "code": "PLAYLIST_EXISTS"},
        ) from None


@router.delete("/{playlist_id}", status_code=204)
async def delete_playlist(
    playlist_id: int = Path(..., ge=1),
    svc: PlaylistService = Depends(get_playlist_service),
) -> Response:
    try:
        svc.delete_playlist(playlist_id)
    except PlaylistNotFoundError:
        raise HTTPException(
            status_code=404,
            detail={"detail": "Playlist not found", "code": "PLAYLIST_NOT_FOUND"},
        ) from None
    return Response(status_code=204)


@router.post("/{playlist_id}/tracks", response_model=PlaylistDetail, status_code=201)
async def add_playlist_track(
    track: Track,
    playlist_id: int = Path(..., ge=1),
    svc: PlaylistService = Depends(get_playlist_service),
) -> PlaylistDetail:
    try:
        return svc.add_track(playlist_id, track)
    except PlaylistNotFoundError:
        raise HTTPException(
            status_code=404,
            detail={"detail": "Playlist not found", "code": "PLAYLIST_NOT_FOUND"},
        ) from None


@router.delete("/{playlist_id}/tracks/{position}", response_model=PlaylistDetail)
async def remove_playlist_track(
    playlist_id: int = Path(..., ge=1),
    position: int = Path(..., ge=0),
    svc: PlaylistService = Depends(get_playlist_service),
) -> PlaylistDetail:
    try:
        return svc.remove_track(playlist_id, position)
    except PlaylistNotFoundError:
        raise HTTPException(
            status_code=404,
            detail={"detail": "Playlist or track not found", "code": "NOT_FOUND"},
        ) from None


@router.post("/{playlist_id}/play", response_model=QueueState)
async def play_playlist(
    request: Request,
    playlist_id: int = Path(..., ge=1),
    payload: PlaylistPlayRequest = Body(default_factory=PlaylistPlayRequest),
    svc: PlaylistService = Depends(get_playlist_service),
) -> QueueState:
    try:
        queue = svc.play_playlist(
            playlist_id, start_index=payload.start_index, shuffle=payload.shuffle
        )
    except PlaylistNotFoundError:
        raise HTTPException(
            status_code=404,
            detail={"detail": "Playlist not found", "code": "PLAYLIST_NOT_FOUND"},
        ) from None
    except PlaylistEmptyError:
        raise HTTPException(
            status_code=400,
            detail={"detail": "Playlist is empty", "code": "PLAYLIST_EMPTY"},
        ) from None
    except QueueValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"detail": str(exc), "code": "INVALID_START_INDEX"},
        ) from None

    tv_service = getattr(request.app.state, "tv", None)
    if tv_service is not None and queue.active_tv_room_id:
        await tv_service.broadcast_queue_update(queue)
    return queue
