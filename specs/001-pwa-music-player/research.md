# Technical Research: Personal Ad-Free Music & Video PWA (v1)

**Feature**: `001-pwa-music-player` | **Date**: 2026-12-14

## Code Graph Discovery

- Repository is greenfield (no pre-existing application source files; only `.specify/`, `.agents/`, `README.md`, and draft `specs/v1-pwa-music-player/spec.md`).
- No existing symbols or call graphs to index via `codebase-memory-mcp`.

## Technical Decisions

### 1. Backend Runtime & Web Framework
- **Decision**: Python 3.11+ (verified local `py` = Python 3.14.7 on Windows; `py -3 -m venv .venv` on Windows, `python3 -m venv .venv` on Linux) with **FastAPI**, **uvicorn[standard]**, and **httpx**.
- **Rationale**: Native async HTTP streaming for HTTP Range proxying, built-in WebSocket support for `/tv` remote sync, clean Pydantic validation, and direct in-process integration with `yt-dlp`.
- **Alternatives Considered**:
  - Flask: weaker async streaming and requires separate extension for WebSockets.
  - Node.js/Express: adds runtime/wrapper friction around `yt-dlp` extraction compared to native Python import.

### 2. YouTube Extraction & Zero-ffmpeg iOS Format Selection
- **Decision**: Use **`yt-dlp`** as a Python library in threadpool executors (`anyio.to_thread.run_sync`), selecting progressive/single-file iOS-native formats:
  - Audio mode: `bestaudio[ext=m4a]/bestaudio` (AAC in M4A container, natively supported by iOS Safari `<audio>` without transcoding).
  - Video mode & AirPlay: `best[ext=mp4][vcodec^=avc1][acodec^=mp4a]/best[ext=mp4]` (H.264 + AAC progressive MP4, natively seekable and AirPlay-compatible without `ffmpeg` muxing).
  - Cache resolved upstream stream URLs in memory with a **15-minute TTL** (keyed by `(video_id, mode)`) and perform a single automatic cache-invalidate + re-extract retry if upstream returns HTTP `403`/`410`.
- **Rationale**: Eliminates `ffmpeg` system dependency on Windows and small VPS hosts while preserving sub-4s playback start and reliable iOS Safari seeking.
- **Alternatives Considered**:
  - Server-side `ffmpeg` DASH/HLS muxing: heavier CPU/RAM footprint and fails when `ffmpeg` is absent.
  - Direct client redirect to `googlevideo.com`: blocked by IP-bound signed URLs, CORS, and fails over 4G/5G IP changes.

### 3. HTTP Range Media Proxy
- **Decision**: Implement `GET /api/stream/{video_id}?mode=audio|video[&tv_token=...]` using `httpx.AsyncClient` streaming (`stream=True`), forwarding client `Range` headers and relaying upstream `206 Partial Content` / `200 OK`, `Accept-Ranges: bytes`, `Content-Range`, `Content-Length`, and `Content-Type` headers.
- **Rationale**: iOS Safari requires valid byte-range (`206`) responses before starting `<audio>`/`<video>` playback, scrubbing, or maintaining background playback across Wi-Fi ↔ 4G/5G transitions.
- **Alternatives Considered**:
  - Buffering full media files on server before serving: high latency, excessive disk/memory use, violates v1 no-offline-download spirit.

### 4. Durable Server-Side Storage
- **Decision**: Python stdlib **`sqlite3`** configured with `PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000;` and an explicit idempotent schema initializer in `app/db.py`.
- **Rationale**: Zero external DB server or ORM dependency (aligned with Constitution Principle II & V), atomic transactions across Windows and Linux VPS, and immune to iOS Safari local storage eviction.
- **Alternatives Considered**:
  - JSON flat files: vulnerable to concurrent write corruption between REST and WebSocket updates.
  - SQLAlchemy + Alembic: unnecessary abstraction layer for 7 small tables.

### 5. Personal PIN Authentication & Lockout
- **Decision**:
  - Read `APP_PIN` strictly from environment (mandatory non-empty on startup — server refuses to start if missing/empty, fail-closed per Constitution Principle III) and `APP_SECRET` from environment (recommended persistent 32-byte secret in `.env`; if unset, generate an ephemeral per-boot random 32-byte key so sessions never rely on a hardcoded default).
  - Verify PIN in constant time (`hmac.compare_digest`), issue 32-byte random session token hashed via `HMAC-SHA256(APP_SECRET, raw_token)` into `auth_sessions` (`AccessSession.token_hash`) with **30-day TTL**, delivered as `HttpOnly; SameSite=Lax; Path=/` cookie `ytm_session` (`Secure` set automatically when `request.url.scheme == "https"`, or when `TRUST_PROXY_HEADERS=true` and `X-Forwarded-Proto == "https"`).
  - Persist consecutive failures in `auth_lockouts` keyed by client IP: use `request.client.host` by default, and trust the first hop of `X-Forwarded-For` only when `TRUST_PROXY_HEADERS=true` (enabled when running behind Cloudflare Tunnel or a trusted reverse proxy). **5 consecutive failures** trigger a **15-minute lockout** returning HTTP `429` with `Retry-After`. Successful login resets counter to `0`.
- **Rationale**: Protects 4G/5G internet exposure without third-party auth dependencies and persists lockouts/sessions across server restarts.
- **Alternatives Considered**:
  - HTTP Basic Auth: poor UX on iOS PWA Add-to-Home-Screen and lacks clean logout/lockout messaging.

### 6. `/tv` Pairing, Scoped Stream Token & WebSocket Sync
- **Decision**:
  - Unauthenticated `/tv` page calls `POST /api/tv/sessions` to create a `pending` `TVPairingSession` (`room_id` UUIDv4, 6-char uppercase `pairing_code` omitting `0/O/1/I`, **5-minute TTL**) and receives an **inline SVG QR code** generated server-side via **`segno`** (pure Python, zero external CDN/runtime dependency) encoding the proxy-aware absolute pairing URL `<origin>/?pair=<pairing_code>`.
  - `/tv` opens `WS /ws/tv/{room_id}` (view-only, receives `expired` if TTL lapses without pairing).
  - Authenticated iPhone calls `POST /api/tv/pair` with `{"pairing_code": "..."}` (either typed or scanned via QR URL `/?pair=XXXXXX`). Server validates code, transitions session `pending -> paired`, generates a 32-byte room-scoped `stream_token` (stored as `HMAC-SHA256(APP_SECRET, stream_token)` in `tv_sessions.stream_token_hash`), binds `playback_state.active_tv_room_id`, pushes `paired` (with raw `stream_token` + current `state_sync`) to `/ws/tv/{room_id}`, and returns `pause_local: true` to iPhone.
  - `/tv` streams media via `/api/stream/{video_id}?mode=video&tv_token=<stream_token>` without holding the iPhone PIN cookie. Unpairing or room replacement invalidates `stream_token_hash`.
- **Rationale**: Satisfies Q-02 (TV stays PIN-free & view-only until paired by authenticated iPhone) and Q-03 (auto-pause iPhone local playback + durable shared queue), and QR works completely offline/in-LAN without external JS libraries.
- **Alternatives Considered**:
  - Sharing iPhone cookie with `/tv`: breaks PIN boundary and leaks controller privileges to a shared TV browser.
  - Client-side QR JS CDN: fails in offline/restricted environments and adds external network dependency.

### 7. Lightweight Vanilla PWA Frontend
- **Decision**: Serve static HTML/CSS/ES Modules from `app/static/` via FastAPI:
  - `index.html`: iPhone-first single-page PWA with PIN modal, Search tab, Now Playing (dedicated `<audio id="audio-player">` + `<video id="video-player" playsinline x-webkit-airplay="allow">` toggled with `currentTime` sync within `<= 1s` + AirPlay `webkitShowPlaybackTargetPicker()` button), Queue drawer, Playlists tab, and TV Remote pairing/control panel.
  - `tv.html`: 10-foot dark display for `/tv` showing pairing code + inline QR SVG while `pending`, and full-screen/clean video + queue HUD once `paired`.
  - `manifest.webmanifest` + `sw.js`: `display: "standalone"`, `start_url: "/"`, static app-shell caching (`cache-first` for `/static/*` assets only; `sw.js` explicitly bypasses `/api/*` and `/ws/*` so media range requests and auth APIs are never intercepted).
  - Media Session API (`navigator.mediaSession`): updates `MediaMetadata` (title, artist/channel, artwork) and binds `play`, `pause`, `seekto`, `seekbackward`, `seekforward`, `previoustrack`, `nexttrack`.
- **Rationale**: Minimal bundle size (< 60 KB total JS/CSS) loads instantaneously over 4G/5G and avoids build-step complexity (no Node/Vite toolchain needed in production).
- **Alternatives Considered**:
  - React/Vue + Vite SPA: introduces JS build pipeline and larger mobile payload without functional gain for v1.

### 8. Deterministic Offline Testing
- **Decision**: Use **`pytest`** + FastAPI `TestClient` + `httpx` with dependency-injected fake `YouTubeService` and a local mock upstream HTTP range server (`BaseHTTPRequestHandler` or ASGI test app) so all unit, API contract, WebSocket, and integration suites run offline in seconds.
- **Rationale**: Meets Constitution Principle IV without brittle network dependency on live YouTube during CI/local test runs.

### 9. Unified Deployment
- **Decision**: Single entry point `uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000` configured via `.env` / environment variables, supporting local Windows + `cloudflared tunnel --url http://localhost:8000` and Linux VPS/systemd/reverse-proxy deployments identically.
