"""Environment configuration loader with fail-closed PIN enforcement."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_pin: str
    app_secret: str
    trust_proxy_headers: bool = False
    db_path: str = "data/ytmusic.db"
    host: str = "0.0.0.0"
    port: int = 8000


def load_settings(dotenv_path: str | Path | None = None) -> Settings:
    """Load settings from environment (and optional .env) with fail-closed APP_PIN."""
    if dotenv_path is not None:
        load_dotenv(dotenv_path=dotenv_path, override=False)
    else:
        load_dotenv(override=False)

    app_pin = os.environ.get("APP_PIN", "").strip()
    if not app_pin:
        raise RuntimeError("APP_PIN environment variable is required and cannot be empty")

    app_secret = os.environ.get("APP_SECRET", "").strip()
    if not app_secret:
        app_secret = secrets.token_hex(32)

    trust_proxy_headers = _parse_bool(os.environ.get("TRUST_PROXY_HEADERS"), default=False)
    db_path = os.environ.get("DB_PATH", "data/ytmusic.db").strip() or "data/ytmusic.db"
    host = os.environ.get("HOST", "0.0.0.0").strip() or "0.0.0.0"
    port_raw = os.environ.get("PORT", "8000").strip() or "8000"
    port = int(port_raw)

    return Settings(
        app_pin=app_pin,
        app_secret=app_secret,
        trust_proxy_headers=trust_proxy_headers,
        db_path=db_path,
        host=host,
        port=port,
    )
