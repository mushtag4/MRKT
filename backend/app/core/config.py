"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Runtime settings for the MRKT backend."""

    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "MRKT"
    app_env: str = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"

    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:4200", "http://127.0.0.1:4200"]
    )

    database_url: str = "postgresql+psycopg://mrkt_user:change_me_local_dev@localhost:5432/mrkt"
    redis_url: str = "redis://localhost:6379/0"

    source_freshness_ttl_seconds: dict[str, int] = Field(default_factory=dict)
    clock_skew_tolerance_seconds: int = 0

    # Authentication & JWT (no default secret allowed)
    jwt_secret_key: str | None = None
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    auth_cookie_name: str = "mrkt_refresh_token"
    csrf_cookie_name: str = "mrkt_csrf_token"


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
