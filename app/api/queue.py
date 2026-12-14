"""Authenticated active playback queue REST endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Path, Request

from app.api.auth import require_controller_session
from app.models import QueueAddItemRequest, QueueState, QueueUpdateRequest, Track
from app.services.queue import QueueItemNotFoundError, QueueService, QueueValidationError

router = APIRouter(
    prefix="/api/queue",
    tags=["queue"],
    dependencies=[Depends(require_controller_session)],
)


def get_queue_service(request: Request) -> QueueService:
    return request.app.state.queue


async def _notify_paired_tv(request: Request, queue: QueueState) -> None:
    tv_service = getattr(request.app.state, "tv", None)
    if tv_service is not None and queue.active_tv_room_id:
        await tv_service.broadcast_queue_update(queue)


@router.get("", response_model=QueueState)
async def get_queue(queue_svc: QueueService = Depends(get_queue_service)) -> QueueState:
    return queue_svc.get_queue()


@router.put("", response_model=QueueState)
async def update_queue(
    payload: QueueUpdateRequest,
    request: Request,
    queue_svc: QueueService = Depends(get_queue_service),
) -> QueueState:
    try:
        updated = queue_svc.update_queue(payload)
    except QueueValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={"detail": str(exc), "code": "INVALID_QUEUE_INDEX"},
        ) from None
    await _notify_paired_tv(request, updated)
    return updated


@router.post("/items", response_model=QueueState)
async def add_queue_item(
    payload: QueueAddItemRequest,
    request: Request,
    queue_svc: QueueService = Depends(get_queue_service),
) -> QueueState:
    track = Track(
        video_id=payload.video_id,
        title=payload.title,
        channel=payload.channel,
        duration_sec=payload.duration_sec,
        thumbnail_url=payload.thumbnail_url,
    )
    updated = queue_svc.add_item(track, play_next=payload.play_next)
    await _notify_paired_tv(request, updated)
    return updated


@router.delete("/items/{position}", response_model=QueueState)
async def delete_queue_item(
    request: Request,
    position: int = Path(..., ge=0),
    queue_svc: QueueService = Depends(get_queue_service),
) -> QueueState:
    try:
        updated = queue_svc.delete_item(position)
    except QueueItemNotFoundError:
        raise HTTPException(
            status_code=404,
            detail={"detail": "Queue item not found", "code": "QUEUE_ITEM_NOT_FOUND"},
        ) from None
    await _notify_paired_tv(request, updated)
    return updated
