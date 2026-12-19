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
    redis_socket_connect_timeout_seconds: float = Field(default=2.0, gt=0)
    redis_socket_timeout_seconds: float = Field(default=2.0, gt=0)
    ton_wallet_rl_probe_interval_seconds: float = Field(default=5.0, gt=0)
    ton_wallet_rl_probe_timeout_seconds: float = Field(default=2.0, gt=0)
    ton_wallet_rl_grace_period_seconds: float = Field(default=60.0, gt=0)
    ton_wallet_rl_max_in_process_keys: int = Field(default=10_000, ge=1)
    ton_wallet_rl_worker_count: int | None = Field(default=None, ge=1)
    ton_wallet_rl_fallback_challenge_limit: int = Field(default=3, ge=1)
    ton_wallet_rl_fallback_verify_limit: int = Field(default=3, ge=1)
    ton_wallet_rl_fallback_list_limit: int = Field(default=10, ge=1)
    ton_wallet_rl_fallback_unlink_limit: int = Field(default=3, ge=1)
    ton_wallet_rl_fallback_balance_limit: int = Field(default=4, ge=1)

    source_freshness_ttl_seconds: dict[str, int] = Field(default_factory=dict)
    clock_skew_tolerance_seconds: int = 0
    tonconnect_expected_domain: str | None = None
    toncenter_mainnet_rpc_url: str = "https://toncenter.com/api/v2"
    toncenter_testnet_rpc_url: str = "https://testnet.toncenter.com/api/v2"
    ton_rpc_timeout_seconds: float = 5.0
    ton_balance_cache_ttl_seconds: int = 15

    # Authentication & JWT (no default secret allowed)
    jwt_secret_key: str | None = None
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    auth_cookie_name: str = "mrkt_refresh_token"
    csrf_cookie_name: str = "mrkt_csrf_token"

    # Telegram Native MTProto POC (read-only; opt-in via telegram_live_enabled=true)
    telegram_live_enabled: bool = False
    telegram_api_id: int | None = Field(default=None, gt=0)
    telegram_api_hash: str | None = None
    telegram_session_file: str | None = None
    telegram_session_encryption_key: str | None = None
    telegram_poll_interval_seconds: float = Field(default=15.0, ge=5.0)
    telegram_request_timeout_seconds: float = Field(default=20.0, gt=0)
    telegram_max_reconnect_attempts: int = Field(default=3, ge=1, le=10)
    telegram_resale_page_limit: int = Field(default=20, ge=1, le=100)


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
