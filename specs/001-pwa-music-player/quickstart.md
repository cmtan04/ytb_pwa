# Quickstart & Validation Guide: Personal Ad-Free Music & Video PWA (v1)

**Feature**: `001-pwa-music-player` | **Date**: 2026-12-14

## Prerequisites

- **Python 3.11+** (Windows: `py -3`; Linux/VPS: `python3`)
- No `ffmpeg` or Node.js build step required for v1 runtime.
- Optional for internet access from 4G/5G: `cloudflared` (Cloudflare Tunnel) or VPS reverse proxy with HTTPS.

## Local Setup

### Windows (PowerShell 5.1)
```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env to set APP_PIN and APP_SECRET
uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
```

### Linux / VPS
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env to set APP_PIN and APP_SECRET
uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
```

### Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `APP_PIN` | Yes | — | Personal PIN required for controller login (fail-closed if empty) |
| `APP_SECRET` | Recommended | Random per-boot | Secret key for `HMAC-SHA256` session/token hashing (set persistent secret in `.env` so sessions survive restarts) |
| `TRUST_PROXY_HEADERS` | No | `false` | Set `true` behind Cloudflare Tunnel / reverse proxy to honor `X-Forwarded-For` and `X-Forwarded-Proto` |
| `DB_PATH` | No | `data/ytmusic.db` | SQLite database file path |
| `HOST` | No | `0.0.0.0` | Bind host |
| `PORT` | No | `8000` | Bind port |

### Optional Internet Tunnel (Home PC → iPhone 4G/5G)
```powershell
cloudflared tunnel --url http://localhost:8000
```

## Automated Test Verification

Run offline deterministic suite (unit + contract + integration):
```powershell
pytest -v
```

## End-to-End Validation Scenarios

1. **PIN Protection & Lockout** ([contracts/http-api.md](file:///d:/PROJECT/yt-music-pwa/specs/001-pwa-music-player/contracts/http-api.md)):
   - Request `GET /api/search?q=lofi` without cookie → expect `401`.
   - Submit 5 wrong PINs to `POST /api/auth/login` → expect `429` + `Retry-After` (~900s).
   - Submit valid `APP_PIN` → receive `ytm_session` cookie (30-day TTL).
2. **Search, HTTP Range Stream & Audio/Video Mode Switch** ([contracts/http-api.md](file:///d:/PROJECT/yt-music-pwa/specs/001-pwa-music-player/contracts/http-api.md)):
   - Search via `GET /api/search?q=lofi` → select track → start Audio mode (`<audio>`), verify `206 Partial Content` on `Range: bytes=0-` requests to `/api/stream/{video_id}?mode=audio`.
   - Lock iPhone screen and verify lock-screen artwork/title/transport controls (`MediaMetadata` & actions).
   - Switch Audio ↔ Video mode and verify timestamp drift `<= 1s` + AirPlay picker availability in Video mode.
3. **`/tv` Pairing & Remote Handoff** ([contracts/tv-websocket.md](file:///d:/PROJECT/yt-music-pwa/specs/001-pwa-music-player/contracts/tv-websocket.md)):
   - Open `/tv` on desktop/TV browser without PIN → confirm 6-char pairing code & inline QR SVG render (5-minute TTL).
   - Enter pairing code (or open `/?pair=XXXXXX`) on authenticated iPhone → confirm iPhone pauses local audio (`pause_local: true`), enters remote mode, and `/tv` plays synchronized track/queue within 1s.
4. **Durable Playlists & YouTube Import** ([data-model.md](file:///d:/PROJECT/yt-music-pwa/specs/001-pwa-music-player/data-model.md)):
   - Create playlist, add track from search, import a public YouTube playlist URL via `POST /api/playlists/import`, clear browser site data, reload `/`, re-enter PIN → verify playlists and active queue persist intact.
