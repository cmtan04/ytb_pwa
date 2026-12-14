"""FastAPI application factory, security middleware, root routes, and error handlers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.auth import router as auth_router
from app.api.playlists import router as playlists_router
from app.api.queue import router as queue_router
from app.api.search import router as search_router
from app.api.stream import router as stream_router
from app.api.tv import router as tv_router
from app.config import Settings, load_settings
from app.db import Database
from app.services.auth import AuthService
from app.services.playlists import PlaylistService
from app.services.queue import QueueService
from app.services.tv import TVService
from app.services.youtube import YouTubeService

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(
    settings: Settings | None = None,
    youtube_service: Any | None = None,
) -> FastAPI:
    cfg = settings or load_settings()
    db = Database(cfg.db_path)
    yt = youtube_service or YouTubeService()

    app = FastAPI(title="yt-music-pwa", version="0.1.0", docs_url=None, redoc_url=None)
    app.state.settings = cfg
    app.state.db = db
    app.state.youtube = yt
    app.state.auth = AuthService(db=db, settings=cfg)
    app.state.queue = QueueService(db=db)
    app.state.tv = TVService(db=db, settings=cfg, queue_service=app.state.queue)
    app.state.playlists = PlaylistService(db=db, queue_service=app.state.queue, youtube_service=yt)

    app.include_router(auth_router)
    app.include_router(search_router)
    app.include_router(stream_router)
    app.include_router(queue_router)
    app.include_router(playlists_router)
    app.include_router(tv_router)

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict):
            payload = dict(exc.detail)
            payload.setdefault("code", f"HTTP_{exc.status_code}")
            payload.setdefault("detail", "Request failed")
            return JSONResponse(status_code=exc.status_code, content=payload, headers=exc.headers)
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": str(exc.detail), "code": f"HTTP_{exc.status_code}"},
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid request payload", "code": "VALIDATION_ERROR"},
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "code": "INTERNAL_ERROR"},
        )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/")
    async def index_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    @app.get("/tv")
    async def tv_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "tv.html", media_type="text/html")

    @app.get("/manifest.webmanifest")
    async def manifest() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "manifest.webmanifest",
            media_type="application/manifest+json",
        )

    @app.get("/sw.js")
    async def service_worker() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "sw.js",
            media_type="application/javascript",
            headers={"Service-Worker-Allowed": "/"},
        )

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    return app
