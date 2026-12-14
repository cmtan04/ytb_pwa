"""TV pairing HTTP endpoints and /ws/tv + /ws/remote WebSocket handlers."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.api.auth import SESSION_COOKIE_NAME, require_controller_session
from app.models import QueueUpdateRequest, TVPairRequest, TVPairResponse, TVSessionCreateResponse
from app.services.queue import QueueValidationError
from app.services.tv import (
    PairingAlreadyPairedError,
    PairingCodeExpiredError,
    PairingCodeInvalidError,
    TVService,
)

router = APIRouter(tags=["tv"])


def get_tv_service(request: Request) -> TVService:
    return request.app.state.tv


def _resolve_origin(request: Request) -> str:
    cfg = request.app.state.settings
    if cfg.trust_proxy_headers:
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip()
        host = (
            request.headers.get("x-forwarded-host")
            or request.headers.get("host")
            or request.url.netloc
        ).split(",")[0].strip()
        return f"{proto}://{host}"
    return str(request.base_url).rstrip("/")


@router.post("/api/tv/sessions", response_model=TVSessionCreateResponse, status_code=201)
async def create_tv_session(
    request: Request,
    tv: TVService = Depends(get_tv_service),
) -> TVSessionCreateResponse:
    created = tv.create_session(_resolve_origin(request))
    return TVSessionCreateResponse(
        room_id=created.room_id,
        pairing_code=created.pairing_code,
        qr_svg=created.qr_svg,
        expires_at=created.expires_at,
    )


@router.post(
    "/api/tv/pair",
    response_model=TVPairResponse,
    dependencies=[Depends(require_controller_session)],
)
async def pair_tv_session(
    payload: TVPairRequest,
    tv: TVService = Depends(get_tv_service),
) -> TVPairResponse:
    try:
        res = tv.pair_by_code(payload.pairing_code)
    except PairingCodeInvalidError:
        raise HTTPException(
            status_code=404,
            detail={"detail": "Pairing code not found", "code": "PAIRING_CODE_INVALID"},
        ) from None
    except PairingAlreadyPairedError:
        raise HTTPException(
            status_code=409,
            detail={"detail": "Pairing code already paired", "code": "PAIRING_CODE_ALREADY_PAIRED"},
        ) from None
    except PairingCodeExpiredError:
        raise HTTPException(
            status_code=410,
            detail={"detail": "Pairing code expired", "code": "PAIRING_CODE_EXPIRED"},
        ) from None

    for old_rid in res.replaced_room_ids:
        await tv.send_to_tv(
            old_rid,
            {"type": "unpaired", "payload": {"room_id": old_rid, "reason": "replaced_by_new_room"}},
        )

    await tv.send_to_tv(
        res.room_id,
        {
            "type": "paired",
            "payload": {
                "room_id": res.room_id,
                "stream_token": res.stream_token,
                "queue": res.queue.model_dump(),
            },
        },
    )
    return TVPairResponse(
        room_id=res.room_id,
        paired_at=res.paired_at,
        pause_local=True,
        queue=res.queue,
    )


@router.post("/api/tv/unpair", dependencies=[Depends(require_controller_session)])
async def unpair_tv_session(tv: TVService = Depends(get_tv_service)) -> dict[str, bool]:
    room_ids = tv.unpair_active()
    for rid in room_ids:
        await tv.send_to_tv(
            rid,
            {"type": "unpaired", "payload": {"room_id": rid, "reason": "unpaired_by_controller"}},
        )
    return {"unpaired": True}


@router.websocket("/ws/tv/{room_id}")
async def tv_websocket(websocket: WebSocket, room_id: str) -> None:
    tv: TVService = websocket.app.state.tv
    queue_svc = websocket.app.state.queue
    session = tv.get_session(room_id)
    if session is None or session["status"] == "expired":
        await websocket.close(code=4404)
        return

    await websocket.accept()
    tv.tv_sockets.setdefault(room_id, set()).add(websocket)
    try:
        if session["status"] == "pending":
            await websocket.send_json(
                {
                    "type": "pairing_pending",
                    "payload": {"room_id": room_id, "expires_at": session["expires_at"]},
                }
            )
        else:
            live_token = tv.get_live_stream_token(room_id)
            if not live_token:
                tv.unpair_active()
                await websocket.send_json(
                    {"type": "unpaired", "payload": {"room_id": room_id, "reason": "server_restarted"}}
                )
                await websocket.close(code=4404)
                return
            await websocket.send_json(
                {
                    "type": "paired",
                    "payload": {
                        "room_id": room_id,
                        "stream_token": live_token,
                        "queue": queue_svc.get_queue().model_dump(),
                    },
                }
            )

        while True:
            current_sess = tv.get_session(room_id)
            if current_sess is None or current_sess["status"] == "expired":
                if current_sess is not None and current_sess.get("paired_at") is None:
                    await websocket.send_json({"type": "pairing_expired", "payload": {"room_id": room_id}})
                await websocket.close(code=4404)
                return

            try:
                data = await asyncio.wait_for(websocket.receive_json(), timeout=15.0)
            except asyncio.TimeoutError:
                continue

            msg_type = data.get("type")
            payload = data.get("payload") or {}

            if msg_type == "ping":
                await websocket.send_json({"type": "pong", "payload": {}})
                continue

            current_sess = tv.get_session(room_id)
            if current_sess is None or current_sess["status"] != "paired":
                continue

            if msg_type == "tv_state":
                pos = float(payload.get("position_sec", 0.0) or 0.0)
                is_playing = payload.get("is_playing")
                patch = QueueUpdateRequest(
                    position_sec=max(0.0, pos),
                    is_playing=bool(is_playing) if is_playing is not None else None,
                )
                queue_svc.update_queue(patch)
                await tv.send_to_remotes(room_id, {"type": "tv_state", "payload": payload})

            elif msg_type == "track_ended":
                updated = queue_svc.advance_next()
                q_dict = updated.model_dump()
                await tv.send_to_tv(
                    room_id,
                    {
                        "type": "command",
                        "payload": {
                            "action": "load_track",
                            "position_sec": updated.position_sec,
                            "current_index": updated.current_index,
                            "queue": q_dict,
                        },
                    },
                )
                await tv.send_to_remotes(
                    room_id,
                    {
                        "type": "state_sync",
                        "payload": {"queue": q_dict, "tv_connected": True, "pause_local": True},
                    },
                )
    except WebSocketDisconnect:
        pass
    finally:
        tv.tv_sockets.get(room_id, set()).discard(websocket)
        await tv.send_to_remotes(room_id, {"type": "tv_disconnected", "payload": {"room_id": room_id}})


@router.websocket("/ws/remote/{room_id}")
async def remote_websocket(websocket: WebSocket, room_id: str) -> None:
    auth = websocket.app.state.auth
    tv: TVService = websocket.app.state.tv
    queue_svc = websocket.app.state.queue

    cookie_token = websocket.cookies.get(SESSION_COOKIE_NAME)
    if not auth.verify_session(cookie_token):
        await websocket.close(code=4401)
        return

    session = tv.get_session(room_id)
    if session is None or session["status"] != "paired":
        await websocket.close(code=4404)
        return

    await websocket.accept()
    tv.remote_sockets.setdefault(room_id, set()).add(websocket)
    try:
        await websocket.send_json(
            {
                "type": "state_sync",
                "payload": {
                    "queue": queue_svc.get_queue().model_dump(),
                    "tv_connected": bool(tv.tv_sockets.get(room_id)),
                    "pause_local": True,
                },
            }
        )

        while True:
            try:
                data = await websocket.receive_json()
            except ValueError:
                await websocket.send_json(
                    {"type": "error", "payload": {"code": "INVALID_JSON", "detail": "Malformed JSON frame"}}
                )
                continue

            current_sess = tv.get_session(room_id)
            if current_sess is None or current_sess["status"] != "paired":
                await websocket.close(code=4404)
                return

            if not isinstance(data, dict):
                await websocket.send_json(
                    {"type": "error", "payload": {"code": "INVALID_FRAME", "detail": "Message must be a JSON object"}}
                )
                continue

            msg_type = data.get("type")
            payload = data.get("payload") or {}
            if not isinstance(payload, dict):
                await websocket.send_json(
                    {"type": "error", "payload": {"code": "INVALID_PAYLOAD", "detail": "Payload must be an object"}}
                )
                continue

            if msg_type == "ping":
                await websocket.send_json({"type": "pong", "payload": {}})
                continue

            if msg_type == "unpair":
                room_ids = tv.unpair_active()
                for rid in room_ids:
                    await tv.send_to_tv(
                        rid,
                        {"type": "unpaired", "payload": {"room_id": rid, "reason": "unpaired_by_controller"}},
                    )
                continue

            action: str | None = None
            try:
                if msg_type == "play":
                    pos = payload.get("position_sec")
                    updated = queue_svc.update_queue(
                        QueueUpdateRequest(
                            is_playing=True,
                            position_sec=max(0.0, float(pos)) if pos is not None else None,
                        )
                    )
                    action = "play"
                elif msg_type == "pause":
                    pos = payload.get("position_sec")
                    updated = queue_svc.update_queue(
                        QueueUpdateRequest(
                            is_playing=False,
                            position_sec=max(0.0, float(pos)) if pos is not None else None,
                        )
                    )
                    action = "pause"
                elif msg_type == "seek":
                    pos = max(0.0, float(payload.get("position_sec", 0.0)))
                    updated = queue_svc.update_queue(QueueUpdateRequest(position_sec=pos))
                    action = "seek"
                elif msg_type == "next":
                    updated = queue_svc.advance_next()
                    action = "load_track"
                elif msg_type == "prev":
                    updated = queue_svc.advance_prev(force_previous=True)
                    action = "load_track"
                elif msg_type == "set_queue":
                    req = QueueUpdateRequest(
                        items=payload.get("items"),
                        current_index=payload.get("current_index"),
                        is_playing=payload.get("is_playing"),
                        position_sec=0.0,
                    )
                    updated = queue_svc.update_queue(req)
                    action = "queue_update"
                else:
                    await websocket.send_json(
                        {"type": "error", "payload": {"code": "UNKNOWN_COMMAND", "detail": "Unsupported command"}}
                    )
                    continue
            except (ValidationError, QueueValidationError, ValueError, TypeError):
                await websocket.send_json(
                    {"type": "error", "payload": {"code": "INVALID_COMMAND", "detail": "Invalid command payload"}}
                )
                continue

            q_dict = updated.model_dump()
            await tv.send_to_tv(
                room_id,
                {
                    "type": "command",
                    "payload": {
                        "action": action,
                        "position_sec": updated.position_sec,
                        "current_index": updated.current_index,
                        "queue": q_dict,
                    },
                },
            )
            await tv.send_to_remotes(
                room_id,
                {
                    "type": "state_sync",
                    "payload": {
                        "queue": q_dict,
                        "tv_connected": bool(tv.tv_sockets.get(room_id)),
                        "pause_local": True,
                    },
                },
            )
    except WebSocketDisconnect:
        pass
    finally:
        tv.remote_sockets.get(room_id, set()).discard(websocket)
