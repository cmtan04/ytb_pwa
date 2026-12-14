"""Authenticated YouTube search endpoint."""

from __future__ import annotations

import anyio
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.api.auth import require_controller_session
from app.models import SearchResponse
from app.services.youtube import UpstreamUnavailableError

router = APIRouter(prefix="/api", tags=["search"])


@router.get("/search", response_model=SearchResponse, dependencies=[Depends(require_controller_session)])
async def search_tracks(
    request: Request,
    q: str = Query(..., max_length=200),
    limit: int = Query(default=20, ge=1, le=30),
) -> SearchResponse:
    cleaned = q.strip()
    if not cleaned:
        raise HTTPException(
            status_code=422,
            detail={"detail": "Search query cannot be blank", "code": "INVALID_QUERY"},
        )
    try:
        items = await anyio.to_thread.run_sync(request.app.state.youtube.search, cleaned, limit)
    except UpstreamUnavailableError:
        raise HTTPException(
            status_code=502,
            detail={"detail": "YouTube search unavailable", "code": "UPSTREAM_UNAVAILABLE"},
        ) from None
    return SearchResponse(query=cleaned, items=items)
