"""Redis client helpers and connectivity check."""

from redis import Redis

from app.core.config import get_settings


def get_redis_client() -> Redis:
    """Create a Redis client from configured URL."""
    settings = get_settings()
    return Redis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=2)


def check_redis_health() -> str:
    """Verify Redis connectivity with a PING command."""
    try:
        client = get_redis_client()
        try:
            return "ok" if client.ping() else "unavailable"
        finally:
            client.close()
    except Exception:
        return "unavailable"
