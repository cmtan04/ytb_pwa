"""Async HTTP Range media streaming proxy supporting iOS Safari seeking & tv_token."""

from __future__ import annotations

from typing import Literal

import anyio
import httpx
from fastapi import APIRouter, HTTPException, Path, Query, Request
from fastapi.responses import StreamingResponse

from app.api.auth import SESSION_COOKIE_NAME
from app.models import VIDEO_ID_RE
from app.services.youtube import MediaUnavailableError, UpstreamUnavailableError

router = APIRouter(prefix="/api", tags=["stream"])

STREAM_TIMEOUT = httpx.Timeout(30.0, connect=10.0)


def _authorize_stream_request(request: Request, tv_token: str | None) -> None:
    session_token = request.cookies.get(SESSION_COOKIE_NAME)
    if session_token and request.app.state.auth.verify_session(session_token):
        return
    tv_service = getattr(request.app.state, "tv", None)
    if tv_token and tv_service is not None and tv_service.verify_stream_token(tv_token):
        return
    raise HTTPException(
        status_code=401,
        detail={"detail": "Authentication required for media stream", "code": "UNAUTHORIZED"},
    )


@router.get("/stream/{video_id}")
async def stream_media(
    request: Request,
    video_id: str = Path(...),
    mode: Literal["audio", "video"] = Query(default="audio"),
    tv_token: str | None = Query(default=None),
) -> StreamingResponse:
    if not VIDEO_ID_RE.fullmatch(video_id):
        raise HTTPException(
            status_code=422,
            detail={"detail": "Invalid video_id", "code": "INVALID_VIDEO_ID"},
        )
    _authorize_stream_request(request, tv_token)

    yt = request.app.state.youtube
    try:
        info = await anyio.to_thread.run_sync(yt.get_stream_info, video_id, mode, False)
    except MediaUnavailableError:
        raise HTTPException(
            status_code=404,
            detail={"detail": "Media track is unavailable", "code": "MEDIA_UNAVAILABLE"},
        ) from None
    except UpstreamUnavailableError:
        raise HTTPException(
            status_code=502,
            detail={"detail": "Upstream media unavailable", "code": "MEDIA_UNAVAILABLE"},
        ) from None

    req_headers: dict[str, str] = {}
    range_header = request.headers.get("range")
    if range_header:
        req_headers["Range"] = range_header

    client = httpx.AsyncClient(timeout=STREAM_TIMEOUT, follow_redirects=True)
    upstream_resp: httpx.Response | None = None
    try:
        upstream_req = client.build_request("GET", info.url, headers=req_headers)
        upstream_resp = await client.send(upstream_req, stream=True)

        if upstream_resp.status_code in {403, 410}:
            await upstream_resp.aclose()
            upstream_resp = None
            yt.invalidate_stream_cache(video_id, mode)
            info = await anyio.to_thread.run_sync(yt.get_stream_info, video_id, mode, True)
            retry_req = client.build_request("GET", info.url, headers=req_headers)
            upstream_resp = await client.send(retry_req, stream=True)

        if upstream_resp.status_code >= 400:
            await upstream_resp.aclose()
            await client.aclose()
            raise HTTPException(
                status_code=502,
                detail={"detail": "Upstream media stream rejected request", "code": "MEDIA_UNAVAILABLE"},
            )
    except HTTPException:
        raise
    except (MediaUnavailableError, UpstreamUnavailableError):
        if upstream_resp is not None:
            await upstream_resp.aclose()
        await client.aclose()
        raise HTTPException(
            status_code=502,
            detail={"detail": "Upstream media unavailable", "code": "MEDIA_UNAVAILABLE"},
        ) from None
    except httpx.HTTPError:
        if upstream_resp is not None:
            await upstream_resp.aclose()
        await client.aclose()
        raise HTTPException(
            status_code=502,
            detail={"detail": "Upstream media connection error", "code": "MEDIA_UNAVAILABLE"},
        ) from None

    resp_headers: dict[str, str] = {
        "Accept-Ranges": upstream_resp.headers.get("accept-ranges", "bytes"),
        "Cache-Control": "no-store",
    }
    for hdr in ("content-range", "content-length"):
        val = upstream_resp.headers.get(hdr)
        if val:
            resp_headers[hdr.title()] = val

    media_type = upstream_resp.headers.get("content-type") or info.content_type
    status_code = upstream_resp.status_code if upstream_resp.status_code in {200, 206} else 200

    async def body_iterator():
        try:
            async for chunk in upstream_resp.aiter_bytes(chunk_size=65536):
                yield chunk
        finally:
            await upstream_resp.aclose()
            await client.aclose()

    return StreamingResponse(
        body_iterator(),
        status_code=status_code,
        headers=resp_headers,
        media_type=media_type,
    )
