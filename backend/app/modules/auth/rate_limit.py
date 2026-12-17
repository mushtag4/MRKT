"""Redis Sliding-Window Rate Limiter for login brute-force protection."""

import hashlib
import time
import uuid

from app.core.redis import get_redis_client


class RateLimitExceededError(RuntimeError):
    """Raised when login attempts exceed the allowed sliding window threshold."""


class LoginRateLimiter:
    """Sliding-window rate limiter backed by Redis (5 attempts per 5 minutes per IP+Account)."""

    def __init__(self, max_attempts: int = 5, window_seconds: int = 300) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds

    @staticmethod
    def _build_key(ip_address: str, identifier: str) -> str:
        ident_hash = hashlib.sha256(identifier.strip().lower().encode("utf-8")).hexdigest()[:24]
        safe_ip = (ip_address or "unknown").strip()
        return f"mrkt:auth:rl:{safe_ip}:{ident_hash}"

    def check_allowed(self, ip_address: str, identifier: str) -> None:
        """Raise RateLimitExceededError if attempts in the active window >= max_attempts."""
        key = self._build_key(ip_address, identifier)
        now = time.time()
        window_start = now - self.window_seconds
        client = get_redis_client()
        try:
            pipe = client.pipeline()
            pipe.zremrangebyscore(key, 0, window_start)
            pipe.zcard(key)
            _, count = pipe.execute()
            if int(count) >= self.max_attempts:
                raise RateLimitExceededError("Too many login attempts. Please try again later.")
        finally:
            client.close()

    def record_failure(self, ip_address: str, identifier: str) -> int:
        """Record a failed login attempt and return current count in window."""
        key = self._build_key(ip_address, identifier)
        now = time.time()
        window_start = now - self.window_seconds
        member = f"{now}:{uuid.uuid4().hex}"
        client = get_redis_client()
        try:
            pipe = client.pipeline()
            pipe.zremrangebyscore(key, 0, window_start)
            pipe.zadd(key, {member: now})
            pipe.zcard(key)
            pipe.expire(key, self.window_seconds + 5)
            _, _, count, _ = pipe.execute()
            return int(count)
        finally:
            client.close()

    def reset(self, ip_address: str, identifier: str) -> None:
        """Clear rate-limit counter after a successful login."""
        key = self._build_key(ip_address, identifier)
        client = get_redis_client()
        try:
            client.delete(key)
        finally:
            client.close()
