# WebSocket Protocol Contract: `/tv` Display & Remote Control (v1)

**Feature**: `001-pwa-music-player` | **Date**: 2026-12-14

## Endpoints

1. **`WS /ws/tv/{room_id}`** — Opened by `/tv` screen browser.
   - **Auth**: Unauthenticated view-only connection allowed only for an existing `pending` or `paired` `TVPairingSession` (`room_id`). Rejects unknown/expired rooms with close code `4404`.
   - **Security boundary**: Never receives user PIN/cookie; receives a room-scoped `stream_token` ONLY inside the `paired` event after an authenticated iPhone controller completes `POST /api/tv/pair`.

2. **`WS /ws/remote/{room_id}`** — Opened by paired iPhone controller.
   - **Auth**: MUST present a valid `ytm_session` cookie on WebSocket handshake AND `room_id` MUST currently be `paired` (rejects unauthenticated with close code `4401`, unpaired/expired with `4404`).

---

## Message Envelope

All frames are UTF-8 JSON objects:
```json
{
  "type": "event_or_command_name",
  "payload": {}
}
```

---

## Server → `/tv` Messages (`/ws/tv/{room_id}`)

| `type` | Trigger | `payload` |
|---|---|---|
| `pairing_pending` | On connect while `status == 'pending'` | `{ "room_id": "...", "expires_at": "..." }` |
| `pairing_expired` | When 5-minute TTL lapses before pairing | `{ "room_id": "..." }` |
| `paired` | Immediately after `POST /api/tv/pair` succeeds (or on `/tv` reconnect while `paired`) | `{ "room_id": "...", "stream_token": "<raw-token>", "queue": { ...PlaybackQueue... } }` |
| `command` | Forwarded playback command from controller or REST playlist/queue update | `{ "action": "play|pause|seek|load_track|queue_update", "position_sec": 12.3, "current_index": 0, "queue": { ... } }` |
| `unpaired` | Controller calls `POST /api/tv/unpair`, sends `unpair`, or pairs another room | `{ "room_id": "...", "reason": "unpaired_by_controller" }` |
| `pong` | Heartbeat response to `ping` | `{}` |

---

## `/tv` → Server Messages (`/ws/tv/{room_id}`)

| `type` | Allowed State | `payload` | Effect |
|---|---|---|---|
| `tv_state` | `paired` only (ignored while `pending`) | `{ "position_sec": 45.2, "is_playing": true, "current_index": 0, "error": null }` | Updates persisted `PlaybackQueue.position_sec` / `is_playing` and relays `tv_state` to connected `/ws/remote/{room_id}` clients |
| `track_ended` | `paired` only | `{ "current_index": 0 }` | Server advances `PlaybackQueue` using `shuffle`/`repeat_mode`, persists new index/position, and broadcasts `command` (`load_track`) to `/ws/tv/{room_id}` and `state_sync` to `/ws/remote/{room_id}` |
| `ping` | Any | `{}` | Server replies `pong` |

---

## Remote → Server Messages (`/ws/remote/{room_id}`)

| `type` | `payload` | Effect |
|---|---|---|
| `play` | `{ "position_sec": 12.0? }` | Persists `is_playing = true`, broadcasts `command` (`play`) to `/tv` and `state_sync` to remotes (includes `pause_local: true`) |
| `pause` | `{ "position_sec": 12.0? }` | Persists `is_playing = false`, broadcasts `command` (`pause`) to `/tv` and `state_sync` to remotes |
| `seek` | `{ "position_sec": 65.5 }` | Persists `position_sec`, broadcasts `command` (`seek`) to `/tv` |
| `next` | `{}` | Advances `PlaybackQueue` (honoring `shuffle` / `repeat_mode`), persists `position_sec = 0`, broadcasts `command` (`load_track`) to `/ws/tv/{room_id}` and `state_sync` to `/ws/remote/{room_id}` |
| `prev` | `{}` | Moves to previous track (or restarts if `position_sec > 3` unless forced), persists, broadcasts `command` (`load_track`) to `/ws/tv/{room_id}` and `state_sync` to `/ws/remote/{room_id}` |
| `set_queue` | `{ "items": [...], "current_index": 0, "is_playing": true }` | Persists queue and broadcasts `command` (`queue_update`) to `/ws/tv/{room_id}` and `state_sync` to `/ws/remote/{room_id}` |
| `unpair` | `{}` | Transitions room to `expired`, clears `active_tv_room_id`, emits `unpaired` to `/tv` |
| `ping` | `{}` | Server replies `pong` |

---

## Server → Remote Messages (`/ws/remote/{room_id}`)

| `type` | `payload` | Notes |
|---|---|---|
| `state_sync` | `{ "queue": { ...PlaybackQueue... }, "tv_connected": true, "pause_local": true }` | Sent on remote connect and after state mutations; `pause_local: true` ensures iPhone keeps local `<audio>`/`<video>` paused while `/tv` owns playback |
| `tv_state` | `{ "position_sec": 45.2, "is_playing": true, "current_index": 0, "error": null }` | Live playback progress from `/tv` |
| `tv_disconnected` | `{ "room_id": "..." }` | Notifies controller if TV socket drops temporarily (room stays `paired` for seamless TV reconnect) |
| `error` | `{ "code": "...", "detail": "..." }` | Validation or upstream playback error |
| `pong` | `{}` | Heartbeat response |

---

## Reconnection & Handoff Guarantees

1. **Auto-Pause Handoff (FR-009)**: On `POST /api/tv/pair` and whenever `is_playing` is active on a paired `/tv` room, the iPhone client MUST pause its local `<audio>`/`<video>` players and switch UI controls to remote-only mode (`pause_local: true`).
2. **Reload & Network Drop Recovery**: Because `PlaybackQueue` and `QueueItem` are stored in SQLite, refreshing either iPhone or `/tv` re-hydrates the exact active queue, index, and `position_sec` via `GET /api/queue` or `paired` / `state_sync` events.
