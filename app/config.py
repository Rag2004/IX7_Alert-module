"""Alert module settings. No imports from other desk services."""
from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_SERVICE_ROOT = Path(__file__).resolve().parents[1]
_ENV_CANDIDATES = (_SERVICE_ROOT / ".env", _SERVICE_ROOT.parent / ".env")
_ENV_FILE = next((p for p in _ENV_CANDIDATES if p.exists()), _SERVICE_ROOT / ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE) if _ENV_FILE.exists() else ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    LOG_LEVEL: str = "INFO"
    ALERT_SERVICE_PORT: int = 8014
    REDIS_URL: str = "redis://localhost:6379/0"
    BACKEND_URL: str = "http://localhost:8010"
    BROKER_ID: str = "kotak_sandbox"
    STREAM_EXECUTIONS: str = "stream:executions"
    STREAM_REJECTIONS: str = "stream:rejections"
    CONSUMER_GROUP: str = "alert-module"
    CONSUMER_NAME: str = "alert-1"
    MISMATCH_POLL_SEC: float = 60.0
    MISMATCH_DEDUPE_SEC: float = 30 * 60
    PNL_TOLERANCE_PCT: float = 0.10
    PNL_TOLERANCE_ABSOLUTE: float = 1000.0
    RECENT_LIMIT: int = 100


settings = Settings()
SOUNDS_DIR = _SERVICE_ROOT / "sounds"
