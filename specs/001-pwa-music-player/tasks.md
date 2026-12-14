# Tasks: Personal Ad-Free Music & Video PWA (v1)

**Input**: Design documents from `/specs/001-pwa-music-player/`

**Prerequisites**: [plan.md](file:///d:/PROJECT/yt-music-pwa/specs/001-pwa-music-player/plan.md), [spec.md](file:///d:/PROJECT/yt-music-pwa/specs/001-pwa-music-player/spec.md), [research.md](file:///d:/PROJECT/yt-music-pwa/specs/001-pwa-music-player/research.md), [data-model.md](file:///d:/PROJECT/yt-music-pwa/specs/001-pwa-music-player/data-model.md), [http-api.md](file:///d:/PROJECT/yt-music-pwa/specs/001-pwa-music-player/contracts/http-api.md), [tv-websocket.md](file:///d:/PROJECT/yt-music-pwa/specs/001-pwa-music-player/contracts/tv-websocket.md)

**Tests**: Included per Constitution Principle IV (Test-First & Verifiable Contracts — NON-NEGOTIABLE). Write and verify test failure before implementing production code for each story.

**Organization**: Tasks are grouped by user story (P1 stories first: US5 security gate, US1 MVP core playback, US2 lock-screen controls; then P2 stories: US3 AirPlay & `/tv`, US4 playlists & YouTube import) so each increment is independently testable.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: User story label (`[US1]`–`[US5]`) for story phases only
- Every task includes exact repository-relative file path(s)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Initialize Python/PWA directory layout, dependency manifests, and test configuration

- [X] T001 Create application and test directory structure (`app/api/`, `app/services/`, `app/static/css/`, `app/static/js/`, `app/static/icons/`, `tests/unit/`, `tests/contract/`, `tests/integration/`) per `plan.md`
- [X] T002 Create runtime and test dependency manifests in `requirements.txt` (`fastapi`, `uvicorn[standard]`, `yt-dlp`, `httpx`, `segno`, `python-dotenv`, `pytest`) and package metadata in `pyproject.toml`
- [X] T003 [P] Create environment template in `.env.example` (`APP_PIN`, `APP_SECRET`, `TRUST_PROXY_HEADERS`, `DB_PATH`, `HOST`, `PORT`) without committing secrets or modifying `.gitignore`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core config, SQLite WAL database schema, canonical domain models, YouTube adapter, and FastAPI app skeleton

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T004 Implement fail-closed environment config loader (`APP_PIN` mandatory non-empty, `APP_SECRET` persistent or random per-boot HMAC key, `TRUST_PROXY_HEADERS` boolean default `false`, `DB_PATH`, `HOST`, `PORT`) in `app/config.py` (FR-012)
- [X] T005 Implement SQLite WAL connection manager (auto-creating `DB_PATH` parent directory if missing) and idempotent DDL in `app/db.py` enforcing constraints from `data-model.md` for `playlists` (`Playlist.id`, `Playlist.name`, `Playlist.source_url`, `Playlist.created_at`, `Playlist.updated_at`), `playlist_tracks` (`PlaylistTrack.id`, `PlaylistTrack.playlist_id`, `PlaylistTrack.position`, `PlaylistTrack.video_id`, `PlaylistTrack.title`, `PlaylistTrack.channel`, `PlaylistTrack.duration_sec`, `PlaylistTrack.thumbnail_url`, `PlaylistTrack.added_at`), `playback_state` (`PlaybackQueue.id`, `PlaybackQueue.current_index`, `PlaybackQueue.position_sec`, `PlaybackQueue.mode`, `PlaybackQueue.shuffle`, `PlaybackQueue.repeat_mode`, `PlaybackQueue.is_playing`, `PlaybackQueue.active_tv_room_id`, `PlaybackQueue.updated_at`), `queue_items` (`QueueItem.id`, `QueueItem.position`, `QueueItem.video_id`, `QueueItem.title`, `QueueItem.channel`, `QueueItem.duration_sec`, `QueueItem.thumbnail_url`), `tv_sessions` (`TVPairingSession.room_id`, `TVPairingSession.pairing_code`, `TVPairingSession.status`, `TVPairingSession.stream_token_hash`, `TVPairingSession.created_at`, `TVPairingSession.expires_at`, `TVPairingSession.paired_at`), `auth_sessions` (`AccessSession.token_hash`, `AccessSession.created_at`, `AccessSession.expires_at`), and `auth_lockouts` (`AuthLockout.client_key`, `AuthLockout.failed_attempts`, `AuthLockout.locked_until`, `AuthLockout.updated_at`)
- [X] T006 [P] Create canonical Pydantic schemas in `app/models.py` validating `Track` fields (`Track.video_id`, `Track.title`, `Track.channel`, `Track.duration_sec`, `Track.thumbnail_url`, `Track.is_available`) and playlist/queue/auth/TV request & response payloads per `data-model.md` and `contracts/http-api.md`
- [X] T007 [P] Create deterministic offline test fixtures (temp SQLite DB, fake `YouTubeService`, mock HTTP Range upstream server) in `tests/conftest.py`
- [X] T008 [P] Write unit tests for stream URL cache TTL (15m) and unavailable/expired error mapping in `tests/unit/test_youtube_cache.py`
- [X] T009 Implement `YouTubeService` (search, iOS-native progressive `m4a`/`mp4` format selection without `ffmpeg`, 15-min stream URL cache with invalidation hook, `10s` upstream extraction timeout mapping to `502 UPSTREAM_UNAVAILABLE`, public playlist extraction) in `app/services/youtube.py` (FR-001, FR-002, FR-011, FR-015, SC-001, SC-002)
- [X] T010 Implement FastAPI application factory, public root routes (`GET /health`, `GET /`, `GET /tv`, `GET /manifest.webmanifest`, `GET /sw.js`), static file mount, and sanitized error handlers (`detail` + `code` redacting `APP_PIN`, tokens, and upstream media URLs) in `app/main.py` (FR-013, FR-014)

**Checkpoint**: Foundation ready — user story implementation can now begin in priority order

---

## Phase 3: User Story 5 - Remote Access Protection via Personal PIN (Priority: P1)

**Goal**: Protect all personal controller/media endpoints behind a personal PIN with 30-day sessions and 5-failure / 15-minute lockout while keeping `/tv` view-only

**Independent Test**: Request protected APIs unauthenticated (`401`), trigger 5 wrong PIN attempts (`429` + `Retry-After`), then unlock with valid `APP_PIN` and verify `ytm_session` cookie grants access across reloads

### Tests for User Story 5 ⚠️

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T011 [P] [US5] Write unit tests for constant-time PIN check, 30-day `AccessSession`, and 5-fail/15m `AuthLockout` state machine in `tests/unit/test_auth_service.py`
- [X] T012 [P] [US5] Write contract and integration tests for `/api/auth/status`, `/api/auth/login`, `/api/auth/logout`, `401` enforcement, and `429` lockout in `tests/contract/test_auth_contract.py` and `tests/integration/test_playback_and_lockout_flow.py`

### Implementation for User Story 5

- [X] T013 [US5] Implement `AuthService` in `app/services/auth.py` managing `AccessSession` (`data-model.md`: `AccessSession.token_hash` via `HMAC-SHA256(APP_SECRET, token)`, `AccessSession.created_at`, `AccessSession.expires_at`) and `AuthLockout` (`data-model.md`: `AuthLockout.client_key` gated by `TRUST_PROXY_HEADERS`, `AuthLockout.failed_attempts`, `AuthLockout.locked_until`, `AuthLockout.updated_at`) with `hmac.compare_digest` (FR-012, SC-007)
- [X] T014 [US5] Implement `/api/auth/status`, `/api/auth/login`, `/api/auth/logout`, and FastAPI auth dependency (`require_controller_session`) in `app/api/auth.py` per `contracts/http-api.md` (FR-012)
- [X] T015 [US5] Register `auth` router in `app/main.py` and implement PIN lock/unlock overlay & `401`/`429` countdown UI in `app/static/js/auth.js` (FR-012, FR-013)

**Checkpoint**: Security gate enforced across controller endpoints and ready for story APIs

---

## Phase 4: User Story 1 - Ad-Free Search & iPhone Background Playback (Priority: P1) 🎯 MVP

**Goal**: Enable authenticated YouTube search, ad-free seekable HTTP Range streaming, dedicated iPhone Audio/Video modes with `<= 1s` timestamp sync, durable queue state, and Add-to-Home-Screen PWA shell

**Independent Test**: Authenticate, search tracks via `GET /api/search`, stream audio via `/api/stream/{video_id}?mode=audio` with `Range: bytes=0-` (`206 Partial Content`), toggle Audio ↔ Video keeping position within `1s`, and verify active queue persists across reload

### Tests for User Story 1 ⚠️

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T016 [P] [US1] Write contract tests for `GET /api/search` and `GET /api/stream/{video_id}` (`206 Partial Content`, `Accept-Ranges`, `401`, `403/410` cache-refresh retry, `502`) in `tests/contract/test_stream_contract.py`
- [X] T017 [P] [US1] Write unit tests for `QueueService` persistence and update validation in `tests/unit/test_queue_service.py`

### Implementation for User Story 1

- [X] T018 [US1] Implement `GET /api/search` with query validation and `Track` serialization (`data-model.md`: `Track.video_id`, `Track.title`, `Track.channel`, `Track.duration_sec`, `Track.thumbnail_url`, `Track.is_available`) in `app/api/search.py` (FR-001, SC-001)
- [X] T019 [US1] Implement async HTTP Range media proxy `GET /api/stream/{video_id}?mode=audio|video[&tv_token=...]` forwarding `Range`, relaying `206`/`200` headers, enforcing `10s` connect / `30s` read upstream timeouts, and retrying once on upstream `403`/`410` in `app/api/stream.py` (FR-002, FR-013, SC-002)
- [X] T020 [US1] Implement `QueueService` in `app/services/queue.py` persisting `PlaybackQueue` (`data-model.md`: `PlaybackQueue.id`, `PlaybackQueue.current_index`, `PlaybackQueue.position_sec`, `PlaybackQueue.mode`, `PlaybackQueue.shuffle`, `PlaybackQueue.repeat_mode`, `PlaybackQueue.is_playing`, `PlaybackQueue.active_tv_room_id`, `PlaybackQueue.updated_at`) and `QueueItem` (`data-model.md`: `QueueItem.id`, `QueueItem.position`, `QueueItem.video_id`, `QueueItem.title`, `QueueItem.channel`, `QueueItem.duration_sec`, `QueueItem.thumbnail_url`) (FR-006, FR-009)
- [X] T021 [US1] Implement `/api/queue`, `/api/queue/items`, and `/api/queue/items/{position}` endpoints in `app/api/queue.py` and wire `search`, `stream`, and `queue` routers in `app/main.py` per `contracts/http-api.md` (FR-001, FR-002, FR-006)
- [X] T022 [P] [US1] Create PWA manifest, app icon, and app-shell-only Service Worker (explicitly bypassing `/api/*` and `/ws/*`) served at root `/manifest.webmanifest` and `/sw.js` in `app/static/manifest.webmanifest`, `app/static/icons/icon.svg`, and `app/static/sw.js` (FR-014, FR-015)
- [X] T023 [P] [US1] Build mobile-first PWA shell and dark responsive stylesheet in `app/static/index.html` and `app/static/css/app.css` (FR-014)
- [X] T024 [US1] Implement separated `<audio>` and `<video playsinline x-webkit-airplay="allow">` player controller with `<= 1s` `currentTime` sync on mode switch and error recovery in `app/static/js/player.js` (FR-003, FR-004, FR-013, SC-003, SC-004)
- [X] T025 [US1] Implement main app bootstrap, search UI, queue reload hydration, and server sync in `app/static/js/app.js` (FR-001, FR-009)

**Checkpoint**: User Story 1 (MVP) delivers ad-free search, background audio, mode toggle, and durable active queue

---

## Phase 5: User Story 2 - Lock Screen & Queue Transport Controls (Priority: P1)

**Goal**: Expose full track metadata and lock-screen transport controls (play, pause, seek, next, previous) and complete shuffle/repeat queue navigation

**Independent Test**: Queue 3+ tracks, trigger next/previous/shuffle/repeat transitions via API & lock-screen handlers, and verify `MediaMetadata` and queue index/position update accurately

### Tests for User Story 2 ⚠️

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T026 [P] [US2] Extend `tests/unit/test_queue_service.py` with tests covering sequential next/prev, `shuffle`, and `repeat_mode` (`none`, `one`, `all`) transitions

### Implementation for User Story 2

- [X] T027 [US2] Implement queue advancement helpers (`advance_next`, `advance_prev`) honoring `PlaybackQueue.shuffle` and `PlaybackQueue.repeat_mode` (`data-model.md`: `PlaybackQueue.current_index`, `PlaybackQueue.shuffle`, `PlaybackQueue.repeat_mode`) in `app/services/queue.py` (FR-006)
- [X] T028 [US2] Implement `MediaSessionController` updating `navigator.mediaSession.metadata`, `setPositionState`, and `play`/`pause`/`seekto`/`seekbackward`/`seekforward`/`previoustrack`/`nexttrack` handlers in `app/static/js/media-session.js` (FR-005)
- [X] T029 [US2] Integrate `MediaSessionController` and queue transport actions (`next`, `prev`, `shuffle`, `repeat`) with `app/static/js/player.js` and `app/static/js/app.js` (FR-005, FR-006)

**Checkpoint**: User Stories 1, 2, and 5 form a complete, PIN-protected iPhone background music & video MVP

---

## Phase 6: User Story 3 - TV & Projector Playback via AirPlay and `/tv` Screen Mode (Priority: P2)

**Goal**: Support native AirPlay from iPhone Video mode and view-only `/tv` pairing via 6-char code or offline inline SVG QR with real-time WebSocket remote control and auto-pause iPhone handoff

**Independent Test**: Open `/tv` without PIN (`POST /api/tv/sessions`), pair from authenticated iPhone (`POST /api/tv/pair`), verify `pause_local: true` pauses iPhone local player, send WS remote commands (`play`, `seek`, `next`, `unpair`), and verify `/tv` receives scoped `stream_token` and state updates

### Tests for User Story 3 ⚠️

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T030 [P] [US3] Write contract tests for `POST /api/tv/sessions`, `POST /api/tv/pair`, `POST /api/tv/unpair`, and `tv_token` stream authorization in `tests/contract/test_tv_contract.py`
- [X] T031 [P] [US3] Write WebSocket integration tests for `/ws/tv/{room_id}`, `/ws/remote/{room_id}`, 5-min pairing TTL, `pause_local` handoff, and unauthenticated handshake rejection (`4401`/`4404`) in `tests/integration/test_tv_pairing_and_sync_flow.py`

### Implementation for User Story 3

- [X] T032 [US3] Implement `TVService` and WebSocket room manager in `app/services/tv.py` using `segno` inline SVG QR encoding proxy-aware absolute `<origin>/?pair=<code>` and `TVPairingSession` (`data-model.md`: `TVPairingSession.room_id`, `TVPairingSession.pairing_code`, `TVPairingSession.status`, `TVPairingSession.stream_token_hash` via `HMAC-SHA256(APP_SECRET, token)`, `TVPairingSession.created_at`, `TVPairingSession.expires_at`, `TVPairingSession.paired_at`) with 5-min TTL and `PlaybackQueue.active_tv_room_id` binding (FR-008, FR-009, FR-012, SC-005)
- [X] T033 [US3] Implement `/api/tv/sessions`, `/api/tv/pair`, `/api/tv/unpair`, `WS /ws/tv/{room_id}`, and `WS /ws/remote/{room_id}` in `app/api/tv.py`, register router in `app/main.py`, and wire `tv_token` lookup in `app/api/stream.py` and broadcast hooks in `app/api/queue.py` per `contracts/http-api.md` & `contracts/tv-websocket.md` (FR-008, FR-009, FR-012)
- [X] T034 [P] [US3] Build 10-foot `/tv` display page (`app/static/tv.html`), TV stylesheet rules (`app/static/css/app.css`), and `/tv` WebSocket + `<video>` client (`app/static/js/tv.js`) (FR-008, FR-009, FR-014)
- [X] T035 [US3] Add AirPlay `webkitShowPlaybackTargetPicker()` trigger in `app/static/js/player.js` and implement iPhone TV pairing (`?pair=` auto-fill + manual code) & WebSocket remote-only auto-pause controller in `app/static/js/remote.js` and `app/static/js/app.js` (FR-007, FR-008, FR-009, SC-005)

**Checkpoint**: User Story 3 delivers AirPlay and full `/tv` code/QR pairing + real-time remote control

---

## Phase 7: User Story 4 - Personal Playlist Management & YouTube Playlist Import (Priority: P2)

**Goal**: Provide durable server-side personal playlist CRUD, play-to-queue (shared with `/tv`), and public YouTube playlist URL import with partial failure reporting

**Independent Test**: Create/rename/delete playlists, add/remove tracks, import a public YouTube playlist URL with unavailable entries (`imported_count` + `skipped_count`), trigger `POST /api/playlists/{id}/play`, and verify durability after recreating client session

### Tests for User Story 4 ⚠️

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T036 [P] [US4] Write unit tests for playlist CRUD, position compaction, duplicate name handling, and 200-track YouTube import cap/skip logic in `tests/unit/test_playlists_service.py`
- [X] T037 [P] [US4] Write contract tests for `/api/playlists*`, `/api/playlists/{id}/play`, and `/api/playlists/import` in `tests/contract/test_queue_playlists_contract.py`

### Implementation for User Story 4

- [X] T038 [US4] Implement `PlaylistService` in `app/services/playlists.py` enforcing `Playlist` (`data-model.md`: `Playlist.id`, `Playlist.name`, `Playlist.source_url` validated against YouTube playlist `https://` allowlist, `Playlist.created_at`, `Playlist.updated_at`) and `PlaylistTrack` (`data-model.md`: `PlaylistTrack.id`, `PlaylistTrack.playlist_id`, `PlaylistTrack.position`, `PlaylistTrack.video_id`, `PlaylistTrack.title`, `PlaylistTrack.channel`, `PlaylistTrack.duration_sec`, `PlaylistTrack.thumbnail_url`, `PlaylistTrack.added_at`), position compaction, play-to-queue, and public YouTube playlist import (FR-010, FR-011, SC-006)
- [X] T039 [US4] Implement `/api/playlists*` and `/api/playlists/import` endpoints in `app/api/playlists.py` and register router in `app/main.py` per `contracts/http-api.md` (FR-010, FR-011)
- [X] T040 [US4] Implement Playlists tab UI (CRUD, add-from-search, play-to-queue, YouTube playlist URL import form with imported/skipped summary) in `app/static/js/playlists.js` and integrate with `app/static/index.html` and `app/static/js/app.js` (FR-010, FR-011, FR-013)

**Checkpoint**: All 5 user stories are implemented and independently verifiable

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: Cross-story resilience, security hygiene, documentation alignment, and end-to-end verification

- [X] T041 Harden Wi-Fi ↔ 4G/5G media stall recovery (single automatic stream reload at saved `currentTime`) and exponential-backoff WebSocket reconnect in `app/static/js/player.js`, `app/static/js/remote.js`, and `app/static/js/tv.js` (FR-013, SC-003)
- [X] T042 [P] Audit and add baseline HTTP security headers (`X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`), confirm zero hardcoded secrets/PINs, and verify v1 non-goals (no offline download / YouTube login routes) in `app/main.py` (FR-012, FR-015, SC-007)
- [X] T043 [P] Update `README.md` with accurate Spec Kit links, setup instructions, and v1 run/test commands (without altering historical draft `specs/v1-pwa-music-player/spec.md`)
- [X] T044 Run full offline `pytest -v` suite and execute `quickstart.md` validation scenarios against a local test instance, confirming all tests pass without skipped assertions

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — starts immediately (`T001`–`T003`)
- **Foundational (Phase 2)**: Depends on Setup — BLOCKS all user stories (`T004`–`T010`)
- **User Story 5 (Phase 3 — P1 Security Gate)**: Depends on Foundational (`T011`–`T015`); required by protected APIs in US1, US3, US4
- **User Story 1 (Phase 4 — P1 MVP Core)**: Depends on Foundational + US5 auth dependency (`T016`–`T025`)
- **User Story 2 (Phase 5 — P1 Lock Screen & Queue)**: Depends on US1 (`T026`–`T029`)
- **User Story 3 (Phase 6 — P2 AirPlay & `/tv`)**: Depends on Foundational + US5 + US1 queue/stream (`T030`–`T035`)
- **User Story 4 (Phase 7 — P2 Playlists & Import)**: Depends on Foundational + US5 + US1 queue (`T036`–`T040`); can run in parallel with US3
- **Polish (Phase 8)**: Depends on all desired stories (`T041`–`T044`)

### Parallel Opportunities

- Phase 1: `T003` runs in parallel with `T001`/`T002`
- Phase 2: `T006`, `T007`, `T008` run in parallel once `T004`/`T005` schema & config are defined
- Per Story: Test tasks (`[P]`) run in parallel first; frontend static/HTML/CSS assets (`T022`, `T023`, `T034`) run in parallel with backend API tasks; US3 and US4 can proceed in parallel after US1/US2

---

## Parallel Example: User Story 1

```bash
# Write failing tests first in parallel:
T016: "Contract tests for /api/search and /api/stream in tests/contract/test_stream_contract.py"
T017: "Unit tests for QueueService in tests/unit/test_queue_service.py"

# Build frontend shell assets in parallel with backend endpoints:
T022: "PWA manifest, icon, and sw.js"
T023: "app/static/index.html and app/static/css/app.css"
```

---

## Implementation Strategy

### MVP First (Phases 1–5: US5 + US1 + US2)

1. Complete Phase 1 (Setup) and Phase 2 (Foundational).
2. Complete Phase 3 (US5 PIN Auth) so remote access is secure by default.
3. Complete Phase 4 (US1 Search, HTTP Range Proxy, Audio/Video sync, Durable Queue) and Phase 5 (US2 Lock Screen & Transport Controls).
4. **STOP and VALIDATE**: Run `pytest -v` and validate iPhone search, background audio, mode switch, and lock-screen controls independently.

### Incremental Delivery (Phases 6–8: US3 + US4 + Polish)

1. Add Phase 6 (US3 AirPlay + `/tv` pairing/WS remote) and test independently.
2. Add Phase 7 (US4 Playlists CRUD + YouTube playlist URL import) and test independently.
3. Run Phase 8 (resilience polish, security audit, `README.md`, `quickstart.md` validation).
