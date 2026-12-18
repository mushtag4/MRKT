"""Redis client helpers, shared pool management, and connectivity check."""

from collections.abc import Iterator
from contextlib import contextmanager
import threading

from redis import ConnectionPool, Redis

from app.core.config import get_settings

_POOL_LOCK = threading.Lock()
_REDIS_POOLS: dict[tuple[str, float, float], ConnectionPool] = {}


def get_redis_pool(
    *,
    socket_timeout: float | None = None,
    socket_connect_timeout: float | None = None,
) -> ConnectionPool:
    """Return a shared, thread-safe Redis ConnectionPool for the resolved settings."""
    settings = get_settings()
    connect_timeout = float(
        socket_connect_timeout
        if socket_connect_timeout is not None
        else settings.redis_socket_connect_timeout_seconds
    )
    read_timeout = float(
        socket_timeout
        if socket_timeout is not None
        else settings.redis_socket_timeout_seconds
    )
    pool_key = (settings.redis_url, connect_timeout, read_timeout)
    with _POOL_LOCK:
        pool = _REDIS_POOLS.get(pool_key)
        if pool is None:
            pool = ConnectionPool.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=connect_timeout,
                socket_timeout=read_timeout,
            )
            _REDIS_POOLS[pool_key] = pool
        return pool


def get_redis_client(
    *,
    socket_timeout: float | None = None,
    socket_connect_timeout: float | None = None,
) -> Redis:
    """Return a Redis client backed by the shared ConnectionPool (auto_close_connection_pool=False)."""
    pool = get_redis_pool(
        socket_timeout=socket_timeout,
        socket_connect_timeout=socket_connect_timeout,
    )
    return Redis(connection_pool=pool)


@contextmanager
def borrow_redis_client(injected_client: Redis | None = None) -> Iterator[Redis]:
    """Yield injected client without closing it, or a temporary client closed deterministically."""
    if injected_client is not None:
        yield injected_client
        return
    client = get_redis_client()
    try:
        yield client
    finally:
        client.close()


def close_redis_pools() -> None:
    """Disconnect and clear all shared Redis connection pools (app shutdown)."""
    with _POOL_LOCK:
        pools = list(_REDIS_POOLS.values())
        _REDIS_POOLS.clear()
    for pool in pools:
        try:
            pool.disconnect()
        except Exception:
            pass


def check_redis_health() -> str:
    """Verify Redis connectivity with a PING command."""
    try:
        with borrow_redis_client() as client:
            return "ok" if client.ping() else "unavailable"
    except Exception:
        return "unavailable"
