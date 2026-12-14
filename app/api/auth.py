"""Authentication endpoints and FastAPI controller session dependency."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from app.models import AuthLoginRequest, AuthStatusResponse
from app.services.auth import AuthService

SESSION_COOKIE_NAME = "ytm_session"
SESSION_MAX_AGE_SEC = 30 * 24 * 60 * 60

router = APIRouter(prefix="/api/auth", tags=["auth"])


def get_auth_service(request: Request) -> AuthService:
    return request.app.state.auth


def is_https_request(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    if request.app.state.settings.trust_proxy_headers:
        proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
        return proto == "https"
    return False


def get_optional_session_expiry(
    request: Request, auth: AuthService = Depends(get_auth_service)
) -> str | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    return auth.verify_session(token)


def require_controller_session(
    request: Request, auth: AuthService = Depends(get_auth_service)
) -> str:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    expires_at = auth.verify_session(token)
    if not expires_at:
        raise HTTPException(
            status_code=401,
            detail={"detail": "Authentication required", "code": "UNAUTHORIZED"},
        )
    return expires_at


@router.get("/status", response_model=AuthStatusResponse)
async def auth_status(
    expires_at: str | None = Depends(get_optional_session_expiry),
) -> AuthStatusResponse:
    return AuthStatusResponse(authenticated=expires_at is not None, expires_at=expires_at)


@router.post("/login", response_model=AuthStatusResponse)
async def auth_login(
    payload: AuthLoginRequest,
    request: Request,
    response: Response,
    auth: AuthService = Depends(get_auth_service),
) -> AuthStatusResponse | JSONResponse:
    peer_host = request.client.host if request.client else None
    client_key = auth.resolve_client_key(peer_host, request.headers.get("x-forwarded-for"))
    outcome = auth.attempt_login(payload.pin, client_key=client_key)

    if outcome.locked_out:
        return JSONResponse(
            status_code=429,
            headers={"Retry-After": str(outcome.retry_after_sec)},
            content={
                "detail": "Too many failed attempts",
                "code": "PIN_LOCKED",
                "retry_after_sec": outcome.retry_after_sec,
            },
        )

    if not outcome.authenticated or not outcome.raw_token:
        return JSONResponse(
            status_code=401,
            content={
                "detail": "Invalid PIN",
                "code": "INVALID_PIN",
                "attempts_remaining": outcome.attempts_remaining,
            },
        )

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=outcome.raw_token,
        max_age=SESSION_MAX_AGE_SEC,
        httponly=True,
        samesite="lax",
        secure=is_https_request(request),
        path="/",
    )
    return AuthStatusResponse(authenticated=True, expires_at=outcome.expires_at)


@router.post("/logout")
async def auth_logout(
    request: Request,
    response: Response,
    auth: AuthService = Depends(get_auth_service),
) -> dict[str, bool]:
    auth.logout(request.cookies.get(SESSION_COOKIE_NAME))
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=is_https_request(request),
    )
    return {"authenticated": False}
