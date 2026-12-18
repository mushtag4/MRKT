"""Per-user Sliding-Window Rate Limiter for TON Wallet endpoints (P8-T1.4-B Step 2.2.2).

Implements:
- Redis 7.0+ atomic Lua sliding window using Redis server TIME, ZREMRANGEBYSCORE,
  ZSCORE idempotency short-circuit (preserving original admission score on retry),
  and ZADD NX.
- Monotonic state_generation epoch guarding HEALTHY <-> UNAVAILABLE <-> RECOVERY_GRACE
  transitions without holding threading.Lock during Redis I/O.
- Independent single-flight Redis Health Probe (PING) with bounded timeout and
  guaranteed probe_in_flight cleanup in finally.
- Per-worker In-Process deque fallback using time.monotonic() with strict active-key
  preservation and bounded stale-generation retries (MAX_GENERATION_RETRIES = 2).
"""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
import logging
import math
import threading
import time
import uuid

from redis import Redis
from redis.exceptions import (
    BusyLoadingError,
    ConnectionError as RedisConnectionError,
    TimeoutError as RedisTimeoutError,
)

from app.core.config import Settings, get_settings
from app.core.redis import get_redis_client

logger = logging.getLogger(__name__)

MAX_GENERATION_RETRIES = 2
_AVAILABILITY_EXCEPTIONS = (
    RedisConnectionError,
    RedisTimeoutError,
    BusyLoadingError,
)

# Redis 7.0+ effects-replicated Lua script: TIME + ZREMRANGEBYSCORE + ZSCORE + ZADD NX.
LUA_SLIDING_WINDOW_SCRIPT = """
local key = KEYS[1]
local window_ms = tonumber(ARGV[1])
local limit = tonumber(ARGV[2])
local member = ARGV[3]
local ttl_ms = tonumber(ARGV[4])

local t = redis.call("TIME")
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local window_start_ms = now_ms - window_ms

redis.call("ZREMRANGEBYSCORE", key, "-inf", window_start_ms)

local existing_score = redis.call("ZSCORE", key, member)
if existing_score ~= false and existing_score ~= nil then
    redis.call("PEXPIRE", key, ttl_ms)
    local count = redis.call("ZCARD", key)
    local remaining = limit - count
    if remaining < 0 then
        remaining = 0
    end
    return {1, remaining, 0}
end

local count = redis.call("ZCARD", key)
if count >= limit then
    local oldest = redis.call("ZRANGE", key, 0, 0, "WITHSCORES")
    local retry_after = 1
    if oldest[2] ~= nil then
        local oldest_ms = tonumber(oldest[2])
        local wait_ms = oldest_ms + window_ms - now_ms
        retry_after = math.max(1, math.ceil(wait_ms / 1000))
    end
    return {0, 0, retry_after}
end

redis.call("ZADD", key, "NX", now_ms, member)
redis.call("PEXPIRE", key, ttl_ms)
return {1, limit - count - 1, 0}
"""


class LimiterState(str, Enum):
    """Per-worker rate-limiter state machine states."""

    HEALTHY = "HEALTHY"
    UNAVAILABLE = "UNAVAILABLE"
    RECOVERY_GRACE = "RECOVERY_GRACE"


@dataclass(frozen=True, slots=True)
class OperationPolicy:
    """Rate limit quotas for a TON wallet API operation."""

    operation: str
    window_seconds: int
    redis_limit: int
    fallback_per_worker_limit: int


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """Outcome metadata for a rate-limit evaluation."""

    allowed: bool
    remaining: int | None
    retry_after_seconds: int
    state: LimiterState
    source: str


@dataclass(frozen=True, slots=True)
class LimiterStateSnapshot:
    """Thread-safe snapshot of internal state for diagnostics and testing."""

    state: LimiterState
    state_generation: int
    grace_until: float | None
    next_probe_at: float
    probe_in_flight: bool
    in_process_key_count: int


class RateLimitExceededError(RuntimeError):
    """Raised when a user exceeds the active rate-limit quota."""

    def __init__(self, retry_after_seconds: int) -> None:
        self.retry_after_seconds = max(1, int(retry_after_seconds))
        super().__init__("Too many requests. Please retry later.")


class RateLimiterUnavailableError(RuntimeError):
    """Raised when the limiter must fail closed with HTTP 503."""


class _KeyCapExceededError(RuntimeError):
    """Internal signal that MAX_IN_PROCESS_KEYS cannot accept new active users."""


DEFAULT_POLICIES: dict[str, OperationPolicy] = {
    "challenge": OperationPolicy("challenge", 60, 10, 3),
    "verify": OperationPolicy("verify", 60, 10, 3),
    "list": OperationPolicy("list", 60, 30, 10),
    "unlink": OperationPolicy("unlink", 60, 10, 3),
    "balance": OperationPolicy("balance", 60, 20, 4),
}


def build_policies_from_settings(settings: Settings) -> dict[str, OperationPolicy]:
    """Construct per-operation rate-limit policies from validated runtime Settings."""
    return {
        "challenge": OperationPolicy(
            "challenge", 60, 10, int(settings.ton_wallet_rl_fallback_challenge_limit)
        ),
        "verify": OperationPolicy(
            "verify", 60, 10, int(settings.ton_wallet_rl_fallback_verify_limit)
        ),
        "list": OperationPolicy(
            "list", 60, 30, int(settings.ton_wallet_rl_fallback_list_limit)
        ),
        "unlink": OperationPolicy(
            "unlink", 60, 10, int(settings.ton_wallet_rl_fallback_unlink_limit)
        ),
        "balance": OperationPolicy(
            "balance", 60, 20, int(settings.ton_wallet_rl_fallback_balance_limit)
        ),
    }


class TonWalletRateLimiter:
    """Per-worker sliding-window rate limiter with Redis Lua primary and safe fallback."""

    def __init__(
        self,
        *,
        redis_client: Redis | None = None,
        probe_client: Redis | None = None,
        settings: Settings | None = None,
        policies: dict[str, OperationPolicy] | None = None,
        key_prefix: str = "mrkt:wallets:ton:rl",
        monotonic_fn: Callable[[], float] = time.monotonic,
        probe_interval_seconds: float | None = None,
        probe_timeout_seconds: float | None = None,
        grace_period_seconds: float | None = None,
        max_in_process_keys: int | None = None,
        worker_count: int | None = None,
        max_generation_retries: int = MAX_GENERATION_RETRIES,
    ) -> None:
        cfg = settings or get_settings()
        self._redis_client = redis_client
        self._probe_client = probe_client
        self._policies = (
            dict(policies) if policies is not None else build_policies_from_settings(cfg)
        )
        self._worker_count: int | None = (
            int(worker_count) if worker_count is not None else cfg.ton_wallet_rl_worker_count
        )
        self._key_prefix = key_prefix.rstrip(":")
        self._monotonic = monotonic_fn

        self._probe_interval_seconds = float(
            probe_interval_seconds
            if probe_interval_seconds is not None
            else cfg.ton_wallet_rl_probe_interval_seconds
        )
        raw_probe_timeout = float(
            probe_timeout_seconds
            if probe_timeout_seconds is not None
            else cfg.ton_wallet_rl_probe_timeout_seconds
        )
        # Never allow probe timeout to exceed the app's configured Redis socket timeout.
        self._probe_timeout_seconds = min(
            raw_probe_timeout,
            float(cfg.redis_socket_timeout_seconds),
        )
        self._grace_period_seconds = float(
            grace_period_seconds
            if grace_period_seconds is not None
            else cfg.ton_wallet_rl_grace_period_seconds
        )
        self._max_in_process_keys = int(
            max_in_process_keys
            if max_in_process_keys is not None
            else cfg.ton_wallet_rl_max_in_process_keys
        )
        self._max_generation_retries = max(0, int(max_generation_retries))

        self._lock = threading.Lock()
        self._state: LimiterState = LimiterState.HEALTHY
        self._state_generation: int = 0
        self._grace_until: float | None = None
        self._next_probe_at: float = 0.0
        self._probe_in_flight: bool = False
        self._windows: dict[tuple[str, int], deque[tuple[float, str]]] = {}

    @property
    def probe_timeout_seconds(self) -> float:
        """Return effective bounded Redis health probe timeout."""
        return self._probe_timeout_seconds

    @property
    def worker_count(self) -> int | None:
        """Return configured deployment worker count W (None when unconfigured)."""
        return self._worker_count

    def get_policy(self, operation: str) -> OperationPolicy:
        """Return the configured OperationPolicy for an operation."""
        policy = self._policies.get(operation)
        if policy is None:
            raise ValueError(f"Unsupported TON wallet rate-limit operation: {operation}")
        return policy

    def effective_aggregate_fallback_ceiling(self, operation: str) -> int | None:
        """Return theoretical multi-worker ceiling (per_worker_limit * W) when W is configured."""
        policy = self.get_policy(operation)
        if self._worker_count is None:
            return None
        return policy.fallback_per_worker_limit * self._worker_count

    def get_state_snapshot(self) -> LimiterStateSnapshot:
        """Return a consistent snapshot of worker limiter state."""
        with self._lock:
            return LimiterStateSnapshot(
                state=self._state,
                state_generation=self._state_generation,
                grace_until=self._grace_until,
                next_probe_at=self._next_probe_at,
                probe_in_flight=self._probe_in_flight,
                in_process_key_count=len(self._windows),
            )

    def _build_redis_key(self, operation: str, user_id: int) -> str:
        return f"{self._key_prefix}:{operation}:{user_id}"

    def _execute_redis_lua(
        self,
        *,
        key: str,
        window_ms: int,
        limit: int,
        member: str,
        ttl_ms: int,
    ) -> tuple[bool, int, int]:
        own_client = self._redis_client is None
        client = self._redis_client if self._redis_client is not None else get_redis_client()
        try:
            raw = client.eval(
                LUA_SLIDING_WINDOW_SCRIPT,
                1,
                key,
                window_ms,
                limit,
                member,
                ttl_ms,
            )
        finally:
            if own_client:
                client.close()

        if not isinstance(raw, (list, tuple)) or len(raw) != 3:
            raise ValueError("Unexpected Redis Lua limiter response shape.")
        allowed = int(raw[0]) == 1
        remaining = int(raw[1])
        retry_after = int(raw[2])
        return allowed, remaining, retry_after

    def _execute_redis_ping(self) -> bool:
        injected = self._probe_client if self._probe_client is not None else self._redis_client
        own_client = injected is None
        client = (
            injected
            if injected is not None
            else get_redis_client(
                socket_timeout=self._probe_timeout_seconds,
                socket_connect_timeout=self._probe_timeout_seconds,
            )
        )
        try:
            return bool(client.ping())
        finally:
            if own_client:
                client.close()

    def _prune_key_locked(
        self,
        op_key: tuple[str, int],
        window_seconds: float,
        now_mono: float,
    ) -> deque[tuple[float, str]] | None:
        dq = self._windows.get(op_key)
        if dq is None:
            return None
        cutoff = now_mono - window_seconds
        while dq and dq[0][0] <= cutoff:
            dq.popleft()
        if not dq:
            del self._windows[op_key]
            return None
        return dq

    def _prune_expired_store_locked(self, now_mono: float) -> None:
        for stored_key in list(self._windows.keys()):
            policy = self._policies.get(stored_key[0])
            window_seconds = float(policy.window_seconds) if policy is not None else 60.0
            self._prune_key_locked(stored_key, window_seconds, now_mono)

    def _in_process_check_and_reserve_locked(
        self,
        policy: OperationPolicy,
        user_id: int,
        now_mono: float,
    ) -> tuple[bool, str | None, int]:
        op_key = (policy.operation, user_id)
        dq = self._prune_key_locked(op_key, float(policy.window_seconds), now_mono)
        if dq is not None and len(dq) >= policy.fallback_per_worker_limit:
            wait_seconds = dq[0][0] + policy.window_seconds - now_mono
            retry_after = max(1, math.ceil(wait_seconds))
            return False, None, retry_after

        if dq is None:
            if len(self._windows) >= self._max_in_process_keys:
                self._prune_expired_store_locked(now_mono)
            # Strict non-eviction: never evict keys that still contain active entries.
            if len(self._windows) >= self._max_in_process_keys:
                raise _KeyCapExceededError("In-process rate limiter key capacity reached.")
            dq = deque()
            self._windows[op_key] = dq

        reservation_id = uuid.uuid4().hex
        dq.append((now_mono, reservation_id))
        return True, reservation_id, 0

    def _in_process_rollback_locked(
        self,
        op_key: tuple[str, int],
        reservation_id: str | None,
    ) -> None:
        if reservation_id is None:
            return
        dq = self._windows.get(op_key)
        if dq is None:
            return
        for idx, (_, existing_id) in enumerate(dq):
            if existing_id == reservation_id:
                del dq[idx]
                break
        if not dq:
            del self._windows[op_key]

    def _run_independent_health_probe(self, probe_gen: int, operation: str) -> None:
        ping_ok = False
        try:
            ping_ok = self._execute_redis_ping()
        except _AVAILABILITY_EXCEPTIONS:
            ping_ok = False
        except Exception as exc:
            # Unexpected probe exceptions must never trigger recovery and must stay redacted.
            ping_ok = False
            logger.warning(
                "TON wallet Redis probe internal error for op=%s error_type=%s",
                operation,
                type(exc).__name__,
            )
        finally:
            with self._lock:
                self._probe_in_flight = False
                done_mono = self._monotonic()
                if self._state == LimiterState.UNAVAILABLE and self._state_generation == probe_gen:
                    if ping_ok:
                        self._state = LimiterState.RECOVERY_GRACE
                        self._state_generation += 1
                        self._grace_until = done_mono + self._grace_period_seconds
                    else:
                        self._next_probe_at = done_mono + self._probe_interval_seconds

    def _enforce_single_in_process_locked(
        self,
        *,
        policy: OperationPolicy,
        user_id: int,
        now_mono: float,
        existing_res_id: str | None,
        state_for_decision: LimiterState,
        source: str,
    ) -> RateLimitDecision:
        if existing_res_id is not None:
            return RateLimitDecision(
                allowed=True,
                remaining=None,
                retry_after_seconds=0,
                state=state_for_decision,
                source=source,
            )
        try:
            allowed, _, retry_after = self._in_process_check_and_reserve_locked(
                policy, user_id, now_mono
            )
        except _KeyCapExceededError as exc:
            raise RateLimiterUnavailableError("In-process limiter capacity reached.") from exc
        if not allowed:
            raise RateLimitExceededError(retry_after)
        return RateLimitDecision(
            allowed=True,
            remaining=None,
            retry_after_seconds=0,
            state=state_for_decision,
            source=source,
        )

    def check_and_consume(self, *, operation: str, user_id: int) -> RateLimitDecision:
        """Evaluate and consume one rate-limit unit for an authenticated user and operation."""
        policy = self._policies.get(operation)
        if policy is None:
            raise ValueError(f"Unsupported TON wallet rate-limit operation: {operation}")

        op_key = (operation, user_id)
        redis_key = self._build_redis_key(operation, user_id)
        member = uuid.uuid4().hex
        window_ms = policy.window_seconds * 1000
        ttl_ms = window_ms + 5000

        local_res_id: str | None = None
        retries = 0

        # Phase 1: Linearize state & perform any required local check/reservation under Lock #1.
        is_probe_leader = False
        probe_gen = 0
        unavail_result: tuple[bool, int, bool] | None = None

        with self._lock:
            now_mono = self._monotonic()
            captured_state = self._state
            captured_gen = self._state_generation

            if captured_state == LimiterState.UNAVAILABLE:
                try:
                    allowed_local, _, retry_local = self._in_process_check_and_reserve_locked(
                        policy, user_id, now_mono
                    )
                    unavail_result = (allowed_local, retry_local, False)
                except _KeyCapExceededError:
                    unavail_result = (False, 0, True)
                if not self._probe_in_flight and now_mono >= self._next_probe_at:
                    self._probe_in_flight = True
                    self._next_probe_at = now_mono + self._probe_interval_seconds
                    is_probe_leader = True
                    probe_gen = captured_gen
                grace_elapsed = False
            elif captured_state == LimiterState.RECOVERY_GRACE:
                grace_elapsed = (
                    self._grace_until is not None and now_mono >= self._grace_until
                )
                try:
                    allowed_local, local_res_id, retry_local = (
                        self._in_process_check_and_reserve_locked(policy, user_id, now_mono)
                    )
                except _KeyCapExceededError as exc:
                    raise RateLimiterUnavailableError(
                        "In-process limiter capacity reached."
                    ) from exc
                if not allowed_local:
                    raise RateLimitExceededError(retry_local)
            else:
                grace_elapsed = False

        if captured_state == LimiterState.UNAVAILABLE:
            if is_probe_leader:
                self._run_independent_health_probe(probe_gen, operation)
            assert unavail_result is not None
            allowed_local, retry_local, key_cap_hit = unavail_result
            if key_cap_hit:
                raise RateLimiterUnavailableError("In-process limiter capacity reached.")
            if not allowed_local:
                raise RateLimitExceededError(retry_local)
            return RateLimitDecision(
                allowed=True,
                remaining=None,
                retry_after_seconds=0,
                state=LimiterState.UNAVAILABLE,
                source="in_process",
            )

        # Phase 2 & Phase 3: Redis I/O strictly outside lock, then Lock #2 evaluation/re-evaluation.
        while True:
            redis_outcome: tuple[bool, int, int] | None = None
            avail_exc: Exception | None = None
            try:
                redis_outcome = self._execute_redis_lua(
                    key=redis_key,
                    window_ms=window_ms,
                    limit=policy.redis_limit,
                    member=member,
                    ttl_ms=ttl_ms,
                )
            except _AVAILABILITY_EXCEPTIONS as exc:
                avail_exc = exc
            except Exception as exc:
                if local_res_id is not None:
                    with self._lock:
                        self._in_process_rollback_locked(op_key, local_res_id)
                        local_res_id = None
                logger.warning(
                    "TON wallet Redis limiter internal error for op=%s error_type=%s",
                    operation,
                    type(exc).__name__,
                )
                raise RateLimiterUnavailableError("Rate limiter internal error.") from exc

            with self._lock:
                now_mono = self._monotonic()
                if redis_outcome is not None:
                    decision, local_res_id = self._evaluate_redis_outcome_locked(
                        redis_outcome=redis_outcome,
                        policy=policy,
                        user_id=user_id,
                        op_key=op_key,
                        now_mono=now_mono,
                        captured_state=captured_state,
                        captured_gen=captured_gen,
                        grace_elapsed=grace_elapsed,
                        local_res_id=local_res_id,
                    )
                    return decision

                assert avail_exc is not None
                retry_ctx = self._evaluate_availability_error_locked(
                    avail_exc=avail_exc,
                    policy=policy,
                    user_id=user_id,
                    op_key=op_key,
                    now_mono=now_mono,
                    captured_gen=captured_gen,
                    local_res_id=local_res_id,
                    retries=retries,
                )
                if isinstance(retry_ctx, RateLimitDecision):
                    return retry_ctx
                captured_state, captured_gen, grace_elapsed, local_res_id, retries = retry_ctx

    def _evaluate_redis_outcome_locked(
        self,
        *,
        redis_outcome: tuple[bool, int, int],
        policy: OperationPolicy,
        user_id: int,
        op_key: tuple[str, int],
        now_mono: float,
        captured_state: LimiterState,
        captured_gen: int,
        grace_elapsed: bool,
        local_res_id: str | None,
    ) -> tuple[RateLimitDecision, str | None]:
        """Handle Phase 3 decision after Redis Lua returns (matching or stale epoch)."""
        allowed_redis, remaining_redis, retry_after_redis = redis_outcome
        if self._state_generation == captured_gen:
            if captured_state == LimiterState.RECOVERY_GRACE:
                if grace_elapsed:
                    self._state = LimiterState.HEALTHY
                    self._state_generation += 1
                    self._grace_until = None
                if not allowed_redis:
                    self._in_process_rollback_locked(op_key, local_res_id)
                    raise RateLimitExceededError(retry_after_redis)
                if grace_elapsed:
                    self._in_process_rollback_locked(op_key, local_res_id)
                    local_res_id = None
                return (
                    RateLimitDecision(
                        allowed=True,
                        remaining=remaining_redis,
                        retry_after_seconds=0,
                        state=self._state,
                        source="redis" if grace_elapsed else "redis_and_in_process",
                    ),
                    local_res_id,
                )

            if not allowed_redis:
                raise RateLimitExceededError(retry_after_redis)
            return (
                RateLimitDecision(
                    allowed=True,
                    remaining=remaining_redis,
                    retry_after_seconds=0,
                    state=LimiterState.HEALTHY,
                    source="redis",
                ),
                None,
            )

        # Stale Redis Lua outcome (captured_gen != state_generation): never mutate state.
        if not allowed_redis:
            self._in_process_rollback_locked(op_key, local_res_id)
            raise RateLimitExceededError(retry_after_redis)

        curr_state = self._state
        if curr_state == LimiterState.HEALTHY:
            self._in_process_rollback_locked(op_key, local_res_id)
            return (
                RateLimitDecision(
                    allowed=True,
                    remaining=remaining_redis,
                    retry_after_seconds=0,
                    state=LimiterState.HEALTHY,
                    source="redis",
                ),
                None,
            )
        if curr_state == LimiterState.RECOVERY_GRACE:
            return (
                self._enforce_single_in_process_locked(
                    policy=policy,
                    user_id=user_id,
                    now_mono=now_mono,
                    existing_res_id=local_res_id,
                    state_for_decision=LimiterState.RECOVERY_GRACE,
                    source="redis_and_in_process",
                ),
                local_res_id,
            )
        return (
            self._enforce_single_in_process_locked(
                policy=policy,
                user_id=user_id,
                now_mono=now_mono,
                existing_res_id=local_res_id,
                state_for_decision=LimiterState.UNAVAILABLE,
                source="in_process",
            ),
            local_res_id,
        )

    def _evaluate_availability_error_locked(
        self,
        *,
        avail_exc: Exception,
        policy: OperationPolicy,
        user_id: int,
        op_key: tuple[str, int],
        now_mono: float,
        captured_gen: int,
        local_res_id: str | None,
        retries: int,
    ) -> RateLimitDecision | tuple[LimiterState, int, bool, str | None, int]:
        """Handle qualifying Redis outage errors in Lock #2, with bounded retry context."""
        if self._state_generation == captured_gen:
            self._state = LimiterState.UNAVAILABLE
            self._state_generation += 1
            self._grace_until = None
            self._next_probe_at = now_mono + self._probe_interval_seconds
            return self._enforce_single_in_process_locked(
                policy=policy,
                user_id=user_id,
                now_mono=now_mono,
                existing_res_id=local_res_id,
                state_for_decision=LimiterState.UNAVAILABLE,
                source="in_process",
            )

        # Stale availability error (captured_gen != state_generation): re-evaluate current state.
        curr_state = self._state
        if curr_state == LimiterState.UNAVAILABLE:
            return self._enforce_single_in_process_locked(
                policy=policy,
                user_id=user_id,
                now_mono=now_mono,
                existing_res_id=local_res_id,
                state_for_decision=LimiterState.UNAVAILABLE,
                source="in_process",
            )

        if curr_state == LimiterState.HEALTHY:
            self._in_process_rollback_locked(op_key, local_res_id)
            if retries >= self._max_generation_retries:
                raise RateLimiterUnavailableError(
                    "Rate limiter retries exhausted during state transitions."
                ) from avail_exc
            return (LimiterState.HEALTHY, self._state_generation, False, None, retries + 1)

        # curr_state == LimiterState.RECOVERY_GRACE
        if local_res_id is None:
            try:
                allowed_local, local_res_id, retry_local = (
                    self._in_process_check_and_reserve_locked(policy, user_id, now_mono)
                )
            except _KeyCapExceededError as exc:
                raise RateLimiterUnavailableError(
                    "In-process limiter capacity reached."
                ) from exc
            if not allowed_local:
                raise RateLimitExceededError(retry_local)

        if retries >= self._max_generation_retries:
            self._in_process_rollback_locked(op_key, local_res_id)
            raise RateLimiterUnavailableError(
                "Rate limiter retries exhausted during recovery grace."
            ) from avail_exc

        grace_elapsed = self._grace_until is not None and now_mono >= self._grace_until
        return (
            LimiterState.RECOVERY_GRACE,
            self._state_generation,
            grace_elapsed,
            local_res_id,
            retries + 1,
        )


@lru_cache(maxsize=1)
def get_shared_ton_wallet_rate_limiter() -> TonWalletRateLimiter:
    """Return the per-worker singleton TON wallet rate limiter instance."""
    return TonWalletRateLimiter()
