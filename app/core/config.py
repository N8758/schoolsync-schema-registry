"""Application settings loaded from the environment and project .env file."""

from __future__ import annotations

from pathlib import Path

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict

    _PYDANTIC_SETTINGS_V2 = True
except ImportError:  # Pydantic 1 compatibility for lightweight local environments.
    from pydantic import BaseSettings  # type: ignore[no-redef]

    SettingsConfigDict = dict  # type: ignore[misc,assignment]
    _PYDANTIC_SETTINGS_V2 = False


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Required database URLs and optional public service URL."""

    DATABASE_URL: str
    TEST_DATABASE_URL: str
    BASE_URL: str | None = None

    if _PYDANTIC_SETTINGS_V2:
        model_config = SettingsConfigDict(
            env_file=PROJECT_ROOT / ".env",
            env_file_encoding="utf-8",
            extra="ignore",
            case_sensitive=True,
        )
    else:
        class Config:
            env_file = str(PROJECT_ROOT / ".env")
            env_file_encoding = "utf-8"
            extra = "ignore"
            case_sensitive = True


settings = Settings()
