# yt-music-pwa

Personal ad-free YouTube Music & Video PWA for iPhone (Audio background mode, synchronized Audio/Video mode switching, iOS Lock Screen Media Session controls, native AirPlay), `/tv` display mode with QR/code pairing + WebSocket remote control, durable SQLite playlists, and PIN-protected remote access.

## Spec Kit Documentation

- Constitution: [constitution.md](.specify/memory/constitution.md)
- Feature Spec: [spec.md](specs/001-pwa-music-player/spec.md)
- Implementation Plan: [plan.md](specs/001-pwa-music-player/plan.md)
- Data Model: [data-model.md](specs/001-pwa-music-player/data-model.md)
- Contracts: [http-api.md](specs/001-pwa-music-player/contracts/http-api.md), [tv-websocket.md](specs/001-pwa-music-player/contracts/tv-websocket.md)
- Quickstart & Validation: [quickstart.md](specs/001-pwa-music-player/quickstart.md)
- Historical Draft: [spec.md](specs/v1-pwa-music-player/spec.md)

## Quick Setup & Run

### Windows (PowerShell)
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

## Run Offline Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
