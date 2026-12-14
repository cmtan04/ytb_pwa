# HTTP API Contract: Personal Ad-Free Music & Video PWA (v1)

**Feature**: `001-pwa-music-player` | **Date**: 2026-12-14

## Authentication & Error Envelope

- **Controller Session Cookie**: `ytm_session` (`HttpOnly; SameSite=Lax; Path=/`; `Max-Age=2592000` = 30 days; `Secure` when HTTPS).
- **Public Non-API Routes**: `GET /health`, `GET /`, `GET /tv`, `GET /manifest.webmanifest`, and `GET /sw.js` do not require `ytm_session`.
- **Protected `/api/*` Endpoints**: All `/api/*` endpoints except `GET /api/auth/status`, `POST /api/auth/login`, `POST /api/auth/logout`, `POST /api/tv/sessions`, and `GET /api/stream/{video_id}` (which accepts EITHER valid `ytm_session` cookie OR valid `tv_token` belonging to a `paired` `TVPairingSession`) MUST return `401 Unauthorized` when unauthenticated.
- **Standard Error JSON & Redaction**:
  ```json
  {
    "detail": "Human-readable error message",
    "code": "MACHINE_ERROR_CODE"
  }
  ```
  Error responses and server logs MUST NOT expose `APP_PIN`, `APP_SECRET`, `ytm_session`, `tv_token`, or signed upstream `googlevideo.com` URLs.

---

## 1. App Shells & Health (Public)

| Method | Path | Purpose | Response |
|---|---|---|---|
| `GET` | `/health` | Health check probe | `200` `{"status": "ok"}` |
| `GET` | `/` | iPhone / Mobile PWA app shell | `200` `text/html` |
| `GET` | `/tv` | View-only TV/Projector display shell (never requires PIN) | `200` `text/html` |
| `GET` | `/manifest.webmanifest` | PWA Web App Manifest (`display: standalone`) | `200` `application/manifest+json` |
| `GET` | `/sw.js` | Service Worker script (app shell static cache only) | `200` `application/javascript` |

---

## 2. Authentication

### `GET /api/auth/status`
- **Auth**: None (reads cookie if present).
- **Response `200`**:
  ```json
  { "authenticated": true, "expires_at": "2027-01-13T08:00:00Z" }
  ```
  Or `{ "authenticated": false, "expires_at": null }`.

### `POST /api/auth/login`
- **Auth**: None.
- **Request**: `{ "pin": "123456" }`
- **Responses**:
  - `200`: Sets `ytm_session` cookie; body `{ "authenticated": true, "expires_at": "..." }`.
  - `401`: Wrong PIN (`attempts_remaining` > 0); body `{ "detail": "Invalid PIN", "code": "INVALID_PIN", "attempts_remaining": 3 }`.
  - `429`: Locked out (5 consecutive failures -> 15-minute lockout); sets `Retry-After` header (seconds); body `{ "detail": "Too many failed attempts", "code": "PIN_LOCKED", "retry_after_sec": 900 }`.

### `POST /api/auth/logout`
- **Auth**: Optional (deletes session row if cookie valid, clears cookie).
- **Response `200`**: `{ "authenticated": false }`

---

## 3. Search & HTTP Range Media Proxy

### `GET /api/search?q=<query>&limit=20`
- **Auth**: `ytm_session` cookie required.
- **Query Params**: `q` (required, non-empty trimmed string, max 200 chars), `limit` (optional integer `1..30`, default `20`).
- **Responses**:
  - `200`:
    ```json
    {
      "query": "lofi beats",
      "items": [
        {
          "video_id": "dQw4w9WgXcQ",
          "title": "Sample Track",
          "channel": "Sample Channel",
          "duration_sec": 212,
          "thumbnail_url": "https://i.ytimg.com/...",
          "is_available": true
        }
      ]
    }
    ```
  - `422`: Blank or invalid query/limit.
  - `502`: Upstream extraction/search failure (`code: "UPSTREAM_UNAVAILABLE"`).

### `GET /api/stream/{video_id}?mode=audio|video[&tv_token=...]`
- **Auth**: Valid `ytm_session` cookie OR valid `tv_token` matching an active `paired` `TVPairingSession`.
- **Path/Query Params**: `video_id` (`^[A-Za-z0-9_-]{11}$`), `mode` (`audio` | `video`, default `audio`), `tv_token` (optional).
- **Headers**: Forwards client `Range: bytes=<start>-<end?>` to upstream media URL.
- **Responses**:
  - `206 Partial Content` (when `Range` requested and upstream supports range) or `200 OK`:
    - `Accept-Ranges: bytes`
    - `Content-Type: audio/mp4` (or upstream MIME, e.g., `video/mp4`)
    - `Content-Range` (when `206`)
    - `Content-Length` (when provided by upstream)
    - `Cache-Control: no-store`
  - `401`: Neither valid session cookie nor valid `paired` `tv_token`.
  - `404` / `502`: Track unavailable, age-restricted, geo-blocked, or upstream stream unresolvable (`code: "MEDIA_UNAVAILABLE"`).

---

## 4. Durable Active Playback Queue

### `GET /api/queue`
- **Auth**: `ytm_session` cookie required.
- **Response `200`**:
  ```json
  {
    "current_index": 0,
    "position_sec": 42.5,
    "mode": "audio",
    "shuffle": false,
    "repeat_mode": "none",
    "is_playing": true,
    "active_tv_room_id": null,
    "updated_at": "2026-12-14T08:00:00Z",
    "items": [
      {
        "position": 0,
        "video_id": "dQw4w9WgXcQ",
        "title": "Sample Track",
        "channel": "Sample Channel",
        "duration_sec": 212,
        "thumbnail_url": "https://i.ytimg.com/..."
      }
    ]
  }
  ```

### `PUT /api/queue`
- **Auth**: `ytm_session` cookie required.
- **Request**: Partial or full update of `items` (optional list of `Track`), `current_index`, `position_sec`, `mode` (`audio`|`video`), `shuffle`, `repeat_mode` (`none`|`one`|`all`), `is_playing`.
- **Response `200`**: Updated queue object (same schema as `GET /api/queue`). If `active_tv_room_id` is paired, broadcasts `type: "command"` (`action: "queue_update"`) to `/ws/tv/{room_id}` and `type: "state_sync"` to `/ws/remote/{room_id}`.

### `POST /api/queue/items`
- **Auth**: `ytm_session` cookie required.
- **Request**: `Track` object + optional `play_next: boolean` (`false` appends to end; `true` inserts after `current_index`).
- **Response `200`**: Updated queue object (broadcasts `command` `queue_update` / `state_sync` if `active_tv_room_id` is paired).

### `DELETE /api/queue/items/{position}`
- **Auth**: `ytm_session` cookie required.
- **Response `200`**: Updated queue object (re-indexes remaining positions, adjusts `current_index`, and broadcasts `command` `queue_update` / `state_sync` if `active_tv_room_id` is paired). Returns `404` (`code: "QUEUE_ITEM_NOT_FOUND"`) if `position` out of range.

---

## 5. Personal Playlists & YouTube Import

### `GET /api/playlists`
- **Auth**: `ytm_session` cookie required.
- **Response `200`**: `{ "items": [ { "id": 1, "name": "Chill", "track_count": 12, "source_url": null, "created_at": "...", "updated_at": "..." } ] }`

### `POST /api/playlists`
- **Auth**: `ytm_session` cookie required.
- **Request**: `{ "name": "Chill" }` (trimmed `1..100` chars).
- **Responses**: `201` created playlist summary; `409` if duplicate name (`code: "PLAYLIST_EXISTS"`); `422` invalid name.

### `GET /api/playlists/{playlist_id}`
- **Auth**: `ytm_session` cookie required.
- **Response `200`**: Playlist metadata + ordered `tracks` array; `404` if missing.

### `PATCH /api/playlists/{playlist_id}`
- **Auth**: `ytm_session` cookie required.
- **Request**: `{ "name": "New Name" }`
- **Responses**: `200` updated summary; `404` missing; `409` duplicate name (`code: "PLAYLIST_EXISTS"`); `422` invalid name.

### `DELETE /api/playlists/{playlist_id}`
- **Auth**: `ytm_session` cookie required.
- **Response `204`** No Content (`404` if missing).

### `POST /api/playlists/{playlist_id}/tracks`
- **Auth**: `ytm_session` cookie required.
- **Request**: `Track` payload (`video_id`, `title`, `channel`, `duration_sec`, `thumbnail_url`).
- **Response `201`**: Updated playlist detail (`404` if playlist missing).

### `DELETE /api/playlists/{playlist_id}/tracks/{position}`
- **Auth**: `ytm_session` cookie required.
- **Response `200`**: Updated playlist detail with compacted positions (`404` if playlist or position missing).

### `POST /api/playlists/{playlist_id}/play`
- **Auth**: `ytm_session` cookie required.
- **Request**: `{ "start_index": 0, "shuffle": false }` (both optional; defaults `start_index = 0`, `shuffle = false`).
- **Response `200`**: Loads playlist tracks into `PlaybackQueue`, resets `position_sec = 0`, sets `is_playing = true`, syncs to `/tv` if paired, returns updated `PlaybackQueue` (`400` if playlist empty, `404` if missing, `422` if `start_index` out of range).

### `POST /api/playlists/import`
- **Auth**: `ytm_session` cookie required.
- **Request**: `{ "url": "https://www.youtube.com/playlist?list=PL...", "name": "Optional Custom Name" }` (accepts `https://` URLs on `youtube.com`, `www.youtube.com`, `m.youtube.com`, or `music.youtube.com` with a non-empty `list=` parameter).
- **Responses**:
  - `201`:
    ```json
    {
      "playlist": { "id": 2, "name": "Imported Mix", "track_count": 18, "source_url": "...", "created_at": "2026-12-14T08:00:00Z", "updated_at": "2026-12-14T08:00:00Z" },
      "imported_count": 18,
      "skipped_count": 2,
      "skipped_reasons": ["Private or unavailable video"]
    }
    ```
  - `409`: Provided custom `name` already exists (`code: "PLAYLIST_EXISTS"`).
  - `422`: Invalid or non-YouTube playlist URL (`code: "INVALID_PLAYLIST_URL"`).
  - `502`: Upstream playlist inaccessible or returned zero playable tracks (`code: "IMPORT_FAILED"`).

---

## 6. `/tv` Pairing Control

### `POST /api/tv/sessions`
- **Auth**: None (view-only `/tv` bootstrap).
- **QR Payload**: `qr_svg` encodes the proxy-aware absolute pairing URL `<scheme>://<host>/?pair=<pairing_code>` (respecting `X-Forwarded-Proto`/`Host` when `TRUST_PROXY_HEADERS=true`).
- **Response `201`**:
  ```json
  {
    "room_id": "550e8400-e29b-41d4-a716-446655440000",
    "pairing_code": "K7M9P2",
    "qr_svg": "<svg ...>...</svg>",
    "expires_at": "2026-12-14T08:05:00Z"
  }
  ```

### `POST /api/tv/pair`
- **Auth**: `ytm_session` cookie required.
- **Request**: `{ "pairing_code": "K7M9P2" }` (case-insensitive input normalized to uppercase).
- **Responses**:
  - `200`:
    ```json
    {
      "room_id": "550e8400-e29b-41d4-a716-446655440000",
      "paired_at": "2026-12-14T08:01:00Z",
      "pause_local": true,
      "queue": { "...": "current PlaybackQueue snapshot" }
    }
    ```
  - `404`: Unknown pairing code (`code: "PAIRING_CODE_INVALID"`).
  - `409`: Pairing code already paired (`code: "PAIRING_CODE_ALREADY_PAIRED"`).
  - `410`: Pairing code expired (`code: "PAIRING_CODE_EXPIRED"`).

### `POST /api/tv/unpair`
- **Auth**: `ytm_session` cookie required.
- **Response `200`**: Idempotent `{ "unpaired": true }` even when no TV room is currently paired (clears `active_tv_room_id`, invalidates `stream_token_hash`, notifies `/tv` via WebSocket if connected).
