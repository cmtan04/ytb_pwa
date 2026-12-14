# Data Model: Personal Ad-Free Music & Video PWA (v1)

**Feature**: `001-pwa-music-player` | **Date**: 2026-12-14 | **Storage**: SQLite (`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON`)

## Canonical Entities & Field Constraints

### 1. `Track` (Canonical Media Value Object)

Used in search responses, YouTube playlist import results, `PlaylistTrack`, and `QueueItem`.

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `Track.video_id` | TEXT | Required; exact 11-char regex `^[A-Za-z0-9_-]{11}$` | YouTube video identifier |
| `Track.title` | TEXT | Required; trimmed length `1..300` | Track or video title |
| `Track.channel` | TEXT | Required; trimmed length `1..150` | Creator/channel display name |
| `Track.duration_sec` | INTEGER | Required; `>= 0` (`0` allowed only for unknown/live edge metadata) | Duration in seconds |
| `Track.thumbnail_url` | TEXT | Nullable; valid `http(s)://` URL, max length `500` | Artwork URL |
| `Track.is_available` | BOOLEAN | Required; default `true` | Availability flag in search/import responses |

### 2. `Playlist` (Table: `playlists`)

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `Playlist.id` | INTEGER | Primary Key `AUTOINCREMENT` | Unique playlist ID |
| `Playlist.name` | TEXT | Required; trimmed length `1..100`; unique case-insensitive (`COLLATE NOCASE UNIQUE`) | User-visible playlist title |
| `Playlist.source_url` | TEXT | Nullable; valid `https://` YouTube playlist URL (`youtube.com`, `www.youtube.com`, `m.youtube.com`, `music.youtube.com`) containing non-empty `list=` query param, max length `500` | Set when imported from YouTube; non-YouTube/non-HTTPS hosts rejected |
| `Playlist.created_at` | TEXT | Required; ISO-8601 UTC string (`YYYY-MM-DDTHH:MM:SSZ`) | Creation timestamp |
| `Playlist.updated_at` | TEXT | Required; ISO-8601 UTC string (`YYYY-MM-DDTHH:MM:SSZ`) | Updated on rename or track change |

### 3. `PlaylistTrack` (Table: `playlist_tracks`)

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `PlaylistTrack.id` | INTEGER | Primary Key `AUTOINCREMENT` | Row identifier |
| `PlaylistTrack.playlist_id` | INTEGER | Required; FK → `playlists.id` (`ON DELETE CASCADE`) | Owning playlist |
| `PlaylistTrack.position` | INTEGER | Required; `>= 0`; `UNIQUE (playlist_id, position)` | 0-based order, compacted on delete |
| `PlaylistTrack.video_id` | TEXT | Required; matches `^[A-Za-z0-9_-]{11}$` | Same rule as `Track.video_id` |
| `PlaylistTrack.title` | TEXT | Required; trimmed length `1..300` | Same rule as `Track.title` |
| `PlaylistTrack.channel` | TEXT | Required; trimmed length `1..150` | Same rule as `Track.channel` |
| `PlaylistTrack.duration_sec` | INTEGER | Required; `>= 0` | Same rule as `Track.duration_sec` |
| `PlaylistTrack.thumbnail_url` | TEXT | Nullable; valid `http(s)://` URL, max length `500` | Same rule as `Track.thumbnail_url` |
| `PlaylistTrack.added_at` | TEXT | Required; ISO-8601 UTC string | Time track was added |

**Business Rules**:
- YouTube playlist import caps imported entries at **200 tracks** per import request to keep response latency and memory predictable over 4G/5G; entries beyond 200 or unavailable/private entries are counted in `skipped_count` with reasons.
- If an imported playlist name conflicts with an existing `Playlist.name`, the service appends a numeric suffix (e.g., `My Mix (2)`) unless a custom unique `name` was supplied (which returns `409 Conflict` if duplicated).

### 4. `PlaybackQueue` (Singleton Table: `playback_state`) & `QueueItem` (Table: `queue_items`)

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `PlaybackQueue.id` | INTEGER | Primary Key; fixed `CHECK (id = 1)` | Single active personal queue row |
| `PlaybackQueue.current_index` | INTEGER | Required; `>= -1` (`-1` when queue empty; `< count(queue_items)`) | Index of active item |
| `PlaybackQueue.position_sec` | REAL | Required; `>= 0.0` | Last persisted playback timestamp |
| `PlaybackQueue.mode` | TEXT | Required; enum `IN ('audio', 'video')`; default `'audio'` | Active player mode |
| `PlaybackQueue.shuffle` | INTEGER | Required; boolean integer `IN (0, 1)`; default `0` | Shuffle toggle |
| `PlaybackQueue.repeat_mode` | TEXT | Required; enum `IN ('none', 'one', 'all')`; default `'none'` | Repeat policy |
| `PlaybackQueue.is_playing` | INTEGER | Required; boolean integer `IN (0, 1)`; default `0` | Active play/pause state |
| `PlaybackQueue.active_tv_room_id` | TEXT | Nullable; FK → `tv_sessions.room_id` (`ON DELETE SET NULL`) | Currently paired TV room |
| `PlaybackQueue.updated_at` | TEXT | Required; ISO-8601 UTC string | Last state mutation timestamp |

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `QueueItem.id` | INTEGER | Primary Key `AUTOINCREMENT` | Row identifier |
| `QueueItem.position` | INTEGER | Required; `>= 0`; `UNIQUE` | 0-based active queue index |
| `QueueItem.video_id` | TEXT | Required; matches `^[A-Za-z0-9_-]{11}$` | Same rule as `Track.video_id` |
| `QueueItem.title` | TEXT | Required; trimmed length `1..300` | Same rule as `Track.title` |
| `QueueItem.channel` | TEXT | Required; trimmed length `1..150` | Same rule as `Track.channel` |
| `QueueItem.duration_sec` | INTEGER | Required; `>= 0` | Same rule as `Track.duration_sec` |
| `QueueItem.thumbnail_url` | TEXT | Nullable; valid `http(s)://` URL, max length `500` | Same rule as `Track.thumbnail_url` |

### 5. `TVPairingSession` (Table: `tv_sessions`)

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `TVPairingSession.room_id` | TEXT | Primary Key; UUIDv4 string (36 chars) | Room identifier for WebSockets |
| `TVPairingSession.pairing_code` | TEXT | Required; exact 6-char uppercase `^[A-HJ-NP-Z2-9]{6}$` (excludes `0, O, 1, I`) | Human-enterable & QR code token |
| `TVPairingSession.status` | TEXT | Required; enum `IN ('pending', 'paired', 'expired')`; default `'pending'` | Session lifecycle state |
| `TVPairingSession.stream_token_hash` | TEXT | Nullable; 64-char lowercase hex `HMAC-SHA256(APP_SECRET, stream_token)` when `paired` | Verifies `/api/stream` requests from paired `/tv` |
| `TVPairingSession.created_at` | TEXT | Required; ISO-8601 UTC string | Session creation time |
| `TVPairingSession.expires_at` | TEXT | Required; ISO-8601 UTC string (`created_at + 5 minutes`) | Pairing code TTL |
| `TVPairingSession.paired_at` | TEXT | Nullable; ISO-8601 UTC string (`NULL` unless `paired`) | Pairing completion time |

**State Transitions**:
- `pending` → `paired`: When authenticated controller submits valid `pairing_code` before `expires_at`; mints `stream_token_hash`, sets `paired_at`, binds `PlaybackQueue.active_tv_room_id`. Any previously `paired` room is transitioned to `expired`.
- `pending` → `expired`: When `now >= expires_at` without pairing.
- `paired` → `expired`: On explicit unpair (`POST /api/tv/unpair` or remote `unpair` command) or replacement by a newly paired room.

### 6. `AccessSession` (Table: `auth_sessions`) & `AuthLockout` (Table: `auth_lockouts`)

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `AccessSession.token_hash` | TEXT | Primary Key; 64-char lowercase hex `HMAC-SHA256(APP_SECRET, raw_token)` | Keyed hash of `ytm_session` cookie token |
| `AccessSession.created_at` | TEXT | Required; ISO-8601 UTC string | Issuance timestamp |
| `AccessSession.expires_at` | TEXT | Required; ISO-8601 UTC string (`created_at + 30 days`) | 30-day session expiry |

| Field | Type | Constraints | Notes |
|---|---|---|---|
| `AuthLockout.client_key` | TEXT | Primary Key; non-empty string, length `1..128` | Client IP (`request.client.host`, or first `X-Forwarded-For` hop only when `TRUST_PROXY_HEADERS=true`) |
| `AuthLockout.failed_attempts` | INTEGER | Required; range `0..5`; default `0` | Consecutive wrong PIN count |
| `AuthLockout.locked_until` | TEXT | Nullable; ISO-8601 UTC string (`now + 15 minutes` when `failed_attempts == 5`) | Lockout end timestamp |
| `AuthLockout.updated_at` | TEXT | Required; ISO-8601 UTC string | Last auth attempt timestamp |

**State Transitions**:
- Valid PIN when not locked → delete/reset `AuthLockout` (`failed_attempts = 0`, `locked_until = NULL`), insert `AccessSession`.
- Invalid PIN when `failed_attempts < 4` → increment `failed_attempts`.
- Invalid PIN when `failed_attempts == 4` → set `failed_attempts = 5` and `locked_until = now + 15 minutes`, return `429`.
- Attempt while `now < locked_until` → reject immediately with `429` + `Retry-After` without extending `locked_until`.
- Attempt after `now >= locked_until` → reset `failed_attempts = 0`, `locked_until = NULL` before evaluating PIN.

## Entity Relationships

```text
Playlist (1) ──────< (N) PlaylistTrack
PlaybackQueue (1, singleton) ──────< (N) QueueItem
PlaybackQueue (0..1) ──────> (0..1) TVPairingSession [active_tv_room_id]
AccessSession (N) [independent authenticated controller sessions]
AuthLockout (N) [independent per-client IP rate-limit state]
```
