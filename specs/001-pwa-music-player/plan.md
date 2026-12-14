# Implementation Plan: Personal Ad-Free Music & Video PWA (v1)

**Branch**: `001-pwa-music-player` | **Date**: 2026-12-14 | **Spec**: [spec.md](file:///d:/PROJECT/yt-music-pwa/specs/001-pwa-music-player/spec.md)

**Input**: Feature specification from `/specs/001-pwa-music-player/spec.md`

## Summary

Build a lightweight personal YouTube Music & Video PWA (`yt-music-pwa`) optimized for iPhone Safari (Add to Home Screen, uninterrupted Audio background mode, Video mode with synchronized timestamp, Media Session lock-screen controls, native AirPlay) and big-screen playback (`/tv` view-only pairing via 6-char code or inline SVG QR + real-time WebSocket remote control). The backend uses Python (`FastAPI`, `yt-dlp`, `httpx`, `segno`, stdlib `sqlite3` in WAL mode) to proxy seekable HTTP Range streams, enforce fail-closed personal PIN authentication (30-day sessions, 5-attempt / 15-minute lockout), and persist playlists and the active playback queue durably server-side across devices and browser cache evictions.

## Technical Context

**Language/Version**: Python 3.11+ (tested locally on Python 3.14.7) + Vanilla HTML5/CSS3/ES Modules

**Primary Dependencies**: `fastapi`, `uvicorn[standard]`, `yt-dlp`, `httpx`, `segno` (QR SVG), `python-dotenv` (env loading); dev/test: `pytest`

**Storage**: SQLite (`sqlite3` stdlib, WAL mode, foreign keys enabled) for `playlists`, `playlist_tracks`, `playback_state`, `queue_items`, `tv_sessions`, `auth_sessions`, `auth_lockouts`

**Testing**: `pytest` with FastAPI `TestClient` / `httpx` and offline fake `YouTubeService` + fake upstream HTTP Range server

**Target Platform**: Single unified codebase runnable on Windows (local + Cloudflare Tunnel) and Linux VPS; client targets iOS Safari PWA (iPhone) and modern TV/desktop browsers (`/tv`)

**Project Type**: Web service + static PWA frontend (monolithic single-deploy Python web application)

**Performance Goals**: Search results `< 3s` (SC-001), stream start `< 4s` (SC-002), audio↔video timestamp drift `<= 1s` (SC-004), `/tv` WebSocket state propagation `< 1s` (SC-005), minimal static payload for fast 4G/5G cold loads

**Constraints**: Zero `ffmpeg` dependency (progressive iOS-native `m4a`/`mp4` format selection), zero external JS CDN dependencies, fail-closed `APP_PIN` configuration, no offline media download or YouTube login in v1

**Scale/Scope**: Single personal owner, 1 active `PlaybackQueue` singleton, up to ~200 tracks per imported playlist, concurrent iPhone remote + `/tv` screen WebSocket room

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle / Constraint | Status | Compliance Evidence |
|---|---|---|
| I. iOS Safari PWA Reliability First | PASS | Dedicated `<audio>` vs `<video playsinline x-webkit-airplay="allow">` modes, `Range` `206` byte proxy, Media Session metadata/handlers, `currentTime` mode sync `<= 1s` |
| II. Simplicity & Minimal Footprint (YAGNI) | PASS | Vanilla HTML/CSS/JS (no SPA build step), stdlib `sqlite3`, pure-Python `segno` QR, minimal dependency list (`fastapi`, `uvicorn`, `yt-dlp`, `httpx`, `segno`) |
| III. Security by Default for Remote Access | PASS | Fail-closed `APP_PIN` from env, `hmac.compare_digest`, `HMAC-SHA256(APP_SECRET, token)` 30-day `HttpOnly` sessions, 5-fail/15m IP lockout (`TRUST_PROXY_HEADERS`-gated), `/tv` view-only boundary with room-scoped `stream_token` |
| IV. Test-First & Verifiable Contracts (NON-NEGOTIABLE) | PASS | Explicit contracts in `contracts/http-api.md` & `contracts/tv-websocket.md`; offline `pytest` contract/integration/unit tasks ordered before implementation per story |
| V. Resilient Degradation & Data Durability | PASS | SQLite durable playlists + active queue; 15-min stream URL cache with 403/410 auto-refresh retry; partial YouTube import reporting; WebSocket reconnect & state resync |
| Operational & Scope Constraints | PASS | Unified Windows/Linux codebase (`uvicorn`); no offline downloads or YouTube account login in v1; artifacts confined to `.specify/` and `specs/001-pwa-music-player/` |

*Post-Phase 1 Re-Check*: Data model (`data-model.md`), HTTP/WS contracts (`contracts/`), and `quickstart.md` introduce zero constitution violations and require zero entries in Complexity Tracking.

## Project Structure

### Documentation (this feature)

```text
specs/001-pwa-music-player/
├── spec.md                    # Standardized feature specification + Decision log
├── plan.md                    # This file (/speckit-plan output)
├── research.md                # Phase 0 technical decisions & rationale
├── data-model.md              # Phase 1 SQLite schema & constrained entities
├── quickstart.md              # Phase 1 setup & E2E validation guide
├── contracts/
│   ├── http-api.md            # REST, streaming Range proxy, auth & TV pairing endpoints
│   └── tv-websocket.md        # Real-time /tv display & remote control WebSocket protocol
├── checklists/
│   ├── requirements.md        # Spec quality validation checklist (16/16 passing)
│   ├── security.md            # Security requirements quality checklist
│   └── playback-tv.md         # Playback & TV UX requirements quality checklist
└── tasks.md                   # Phase 2 dependency-ordered implementation tasks
```

### Source Code (repository root)

```text
app/
├── __init__.py
├── main.py                    # FastAPI app factory, lifespan, static mount, exception handlers
├── config.py                  # Env configuration (fail-closed APP_PIN, APP_SECRET, DB_PATH)
├── db.py                      # SQLite WAL connection helper & idempotent schema DDL
├── models.py                  # Pydantic request/response & domain schemas matching data-model.md
├── api/
│   ├── __init__.py
│   ├── auth.py                # /api/auth/status, /login, /logout + session dependency
│   ├── search.py              # /api/search
│   ├── stream.py              # /api/stream/{video_id} HTTP Range proxy
│   ├── queue.py               # /api/queue, /api/queue/items
│   ├── playlists.py           # /api/playlists*, /api/playlists/import
│   └── tv.py                  # /api/tv/sessions, /pair, /unpair & WS /ws/tv, /ws/remote
├── services/
│   ├── __init__.py
│   ├── auth.py                # PIN verification, 30-day session store, 5-attempt/15m lockout
│   ├── youtube.py             # yt-dlp search, playlist extract, stream URL cache & refresh
│   ├── queue.py               # Durable PlaybackQueue & QueueItem operations + next/prev/shuffle
│   ├── playlists.py           # Durable Playlist & PlaylistTrack CRUD + YouTube URL import
│   └── tv.py                  # TVPairingSession lifecycle, segno QR SVG, WS room manager
└── static/
    ├── index.html             # Mobile-first PWA shell (Auth, Search, Player, Queue, Playlists, Remote)
    ├── tv.html                # View-only 10-foot /tv display shell
    ├── manifest.webmanifest   # PWA manifest (standalone iOS Add-to-Home-Screen)
    ├── sw.js                  # App-shell static service worker (bypasses /api/* and /ws/*)
    ├── icons/
    │   └── icon.svg           # Scalable PWA icon
    ├── css/
    │   └── app.css            # Responsive mobile + /tv dark styles
    └── js/
        ├── app.js             # App bootstrap, tab navigation, API client, reload re-hydration
        ├── auth.js            # PIN unlock overlay & 401/429 handling
        ├── player.js          # Separated <audio>/<video> playback, mode switch sync, AirPlay
        ├── media-session.js   # Lock-screen Media Session metadata & transport handlers
        ├── playlists.js       # Playlist CRUD & YouTube import UI
        ├── remote.js          # iPhone TV pairing (code + ?pair= QR link) & WS remote control
        └── tv.js              # /tv pairing view, QR display, WS listener & video player

tests/
├── conftest.py                # Temp SQLite DB, fake YouTubeService, mock Range upstream server
├── unit/
│   ├── test_auth_service.py
│   ├── test_queue_service.py
│   ├── test_playlists_service.py
│   └── test_youtube_cache.py
├── contract/
│   ├── test_auth_contract.py
│   ├── test_stream_contract.py
│   ├── test_queue_playlists_contract.py
│   └── test_tv_contract.py
└── integration/
    ├── test_playback_and_lockout_flow.py
    └── test_tv_pairing_and_sync_flow.py

requirements.txt
pyproject.toml
.env.example
```

**Structure Decision**: Single monolithic Python web application (`app/` + `tests/` at repository root) serving REST, WebSockets, Media Proxy, and static PWA assets from one `uvicorn` process. Keeps deployment, CORS/cookie handling (`SameSite=Lax`), and Windows/VPS portability as simple as possible per Constitution Principle II.

## Complexity Tracking

No Constitution violations — table intentionally empty.
