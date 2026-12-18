"""Tests for Redis socket_timeout and TON Wallet Rate Limiter (P8-T1.4-B Step 2.2.2)."""

import asyncio
from datetime import datetime, timezone
import inspect
import socket
import threading
import time
import uuid

from fastapi.testclient import TestClient
import httpx
from nacl.signing import SigningKey
import pytest
from pytoniq_core import Address, StateInit, begin_cell
from redis.exceptions import (
    BusyLoadingError,
    ConnectionError as RedisConnectionError,
    ResponseError as RedisResponseError,
    TimeoutError as RedisTimeoutError,
)
from sqlalchemy import delete, select

from app.api.v1.ton_wallets import (
    create_ton_proof_challenge,
    get_linked_ton_wallet_balance,
    get_ton_wallet_rate_limiter,
    list_linked_ton_wallets,
    router as ton_wallets_router,
    unlink_ton_wallet,
    verify_and_link_ton_wallet,
)
from app.core.config import Settings, get_settings
from app.core.database import SessionLocal
from app.core.redis import get_redis_client
from app.main import app
from app.modules.auth.models import SecurityAuditLog
from app.modules.users.bootstrap import ensure_default_roles
from app.modules.users.models import Role, User, UserRole
from app.modules.wallets.models import LinkedTonWallet
from app.modules.wallets.rate_limit import (
    LimiterState,
    OperationPolicy,
    RateLimitExceededError,
    RateLimiterUnavailableError,
    TonWalletRateLimiter,
)
from tests.fixtures.ton_wallet_fixtures import load_v4r2_code_cell


def _rl_prefix() -> str:
    return f"test_ton_rl:{uuid.uuid4().hex[:8]}"


def _cleanup_rl_prefix(redis_client, prefix: str) -> None:
    for key in redis_client.scan_iter(f"{prefix}:*"):
        redis_client.delete(key)


class _ManualClock:
    def __init__(self, initial: float = 1000.0) -> None:
        self._now = initial
        self._lock = threading.Lock()

    def __call__(self) -> float:
        with self._lock:
            return self._now

    def advance(self, delta: float) -> float:
        with self._lock:
            self._now += delta
            return self._now


def test_redis_client_socket_timeout_connect_timeout_and_probe_clamp() -> None:
    """Covers socket_timeout config, real TCP read timeout, connect failure, and probe clamp."""
    settings = Settings(
        jwt_secret_key="test-jwt-secret-key-at-least-32-bytes",
        redis_socket_connect_timeout_seconds=2.0,
        redis_socket_timeout_seconds=2.0,
        ton_wallet_rl_probe_timeout_seconds=9.5,
    )
    limiter = TonWalletRateLimiter(settings=settings)
    assert limiter.probe_timeout_seconds == 2.0

    default_client = get_redis_client()
    try:
        conn_kwargs = default_client.connection_pool.connection_kwargs
        assert conn_kwargs["socket_connect_timeout"] == 2.0
        assert conn_kwargs["socket_timeout"] == 2.0
    finally:
        default_client.close()

    # Real blackholed TCP server (accepts connection, never sends bytes -> triggers socket_timeout).
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(4)
    port = srv.getsockname()[1]
    accepted: list[socket.socket] = []

    def _accept_loop() -> None:
        try:
            conn, _ = srv.accept()
            accepted.append(conn)
            time.sleep(0.6)
        except OSError:
            pass

    t = threading.Thread(target=_accept_loop, daemon=True)
    t.start()

    from redis import Redis

    hung_client = Redis.from_url(
        f"redis://127.0.0.1:{port}/0",
        decode_responses=True,
        socket_connect_timeout=0.5,
        socket_timeout=0.2,
    )
    t0 = time.monotonic()
    with pytest.raises(RedisTimeoutError):
        hung_client.ping()
    elapsed = time.monotonic() - t0
    assert elapsed < 1.0

    hung_client.close()
    for conn in accepted:
        conn.close()
    srv.close()
    t.join(timeout=1.0)

    # Closed local port with short connect timeout -> bounded by socket_connect_timeout (~0.25s).
    probe_srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe_srv.bind(("127.0.0.1", 0))
    closed_port = probe_srv.getsockname()[1]
    probe_srv.close()
    dead_client_fast = Redis.from_url(
        f"redis://127.0.0.1:{closed_port}/0",
        decode_responses=True,
        socket_connect_timeout=0.25,
        socket_timeout=0.25,
    )
    t_conn = time.monotonic()
    with pytest.raises((RedisConnectionError, RedisTimeoutError)):
        dead_client_fast.ping()
    assert (time.monotonic() - t_conn) < 1.0
    dead_client_fast.close()

    # With 2.0s connect timeout on closed port, OS connection refused raises RedisConnectionError.
    dead_client = Redis.from_url(
        f"redis://127.0.0.1:{closed_port}/0",
        decode_responses=True,
        socket_connect_timeout=2.0,
        socket_timeout=2.0,
    )
    with pytest.raises((RedisConnectionError, RedisTimeoutError)):
        dead_client.ping()
    dead_client.close()


def test_redis_healthy_quotas_user_isolation_ttl_and_non_recording() -> None:
    """Covers TC-RL-01, TC-RL-02, TC-RL-04, TC-RL-25, TC-RL-26, TC-RL-36, TC-RL-41."""
    redis_client = get_redis_client()
    prefix = _rl_prefix()
    limiter = TonWalletRateLimiter(redis_client=redis_client, key_prefix=prefix)
    try:
        # challenge: Redis primary limit = 10 (> fallback limit 3 -> proves TC-RL-36 HEALTHY mode).
        for idx in range(10):
            dec = limiter.check_and_consume(operation="challenge", user_id=101)
            assert dec.allowed is True
            assert dec.state == LimiterState.HEALTHY
            assert dec.source == "redis"
            assert dec.remaining == 9 - idx

        key_a = f"{prefix}:challenge:101"
        assert redis_client.zcard(key_a) == 10
        assert redis_client.pttl(key_a) > 0

        # 11th request rejected -> 429, ZCARD stays 10 (TC-RL-26), retry_after >= 1 (TC-RL-25).
        with pytest.raises(RateLimitExceededError) as exc_info:
            limiter.check_and_consume(operation="challenge", user_id=101)
        assert exc_info.value.retry_after_seconds >= 1
        assert redis_client.zcard(key_a) == 10

        # User B isolated from User A (TC-RL-04).
        dec_b = limiter.check_and_consume(operation="challenge", user_id=202)
        assert dec_b.allowed is True
        assert dec_b.remaining == 9
    finally:
        _cleanup_rl_prefix(redis_client, prefix)
        redis_client.close()


def test_redis_lua_concurrent_burst_and_boundary_expiry() -> None:
    """Covers TC-RL-03, TC-RL-29: concurrent same-ms burst + ZREMRANGEBYSCORE boundary."""
    redis_client = get_redis_client()
    prefix = _rl_prefix()
    policies = {"challenge": OperationPolicy("challenge", 1, 5, 2)}
    limiter = TonWalletRateLimiter(
        redis_client=redis_client,
        policies=policies,
        key_prefix=prefix,
    )
    try:
        barrier = threading.Barrier(12)
        outcomes: list[str] = []
        lock = threading.Lock()

        def _worker() -> None:
            barrier.wait()
            try:
                limiter.check_and_consume(operation="challenge", user_id=303)
                with lock:
                    outcomes.append("allow")
            except RateLimitExceededError:
                with lock:
                    outcomes.append("429")

        threads = [threading.Thread(target=_worker) for _ in range(12)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=5.0)

        assert outcomes.count("allow") == 5
        assert outcomes.count("429") == 7
        key = f"{prefix}:challenge:303"
        assert redis_client.zcard(key) == 5

        # Wait > 1s window so ZREMRANGEBYSCORE prunes expired entries, allowing new burst.
        time.sleep(1.15)
        dec = limiter.check_and_consume(operation="challenge", user_id=303)
        assert dec.allowed is True
        assert redis_client.zcard(key) == 1
    finally:
        _cleanup_rl_prefix(redis_client, prefix)
        redis_client.close()


def test_redis_lua_idempotency_zscore_preserves_original_score_on_retry() -> None:
    """Covers TC-RL-74, TC-RL-79, TC-RL-80, TC-RL-81, TC-RL-82, TC-RL-83."""
    from app.modules.wallets.rate_limit import LUA_SLIDING_WINDOW_SCRIPT

    redis_client = get_redis_client()
    prefix = _rl_prefix()
    key = f"{prefix}:challenge:404"
    try:
        # 1. Fill limit - 1 slots, then Attempt 1 succeeds on Redis (ZCARD == limit == 3).
        for i in range(2):
            r = redis_client.eval(LUA_SLIDING_WINDOW_SCRIPT, 1, key, 60000, 3, f"other_{i}", 65000)
            assert int(r[0]) == 1

        retry_member = "req_retry_uuid_1"
        r1 = redis_client.eval(LUA_SLIDING_WINDOW_SCRIPT, 1, key, 60000, 3, retry_member, 65000)
        assert int(r1[0]) == 1
        assert redis_client.zcard(key) == 3
        score_orig = redis_client.zscore(key, retry_member)
        assert score_orig is not None

        # Advance Redis TIME slightly (50ms) and retry with SAME member while ZCARD == limit (TC-RL-79, TC-RL-80).
        time.sleep(0.06)
        r2 = redis_client.eval(LUA_SLIDING_WINDOW_SCRIPT, 1, key, 60000, 3, retry_member, 65000)
        assert int(r2[0]) == 1
        assert redis_client.zcard(key) == 3
        assert redis_client.zscore(key, retry_member) == score_orig  # Score untouched!

        # Sibling request gets 429 while Retry with existing member concurrently preserves score (TC-RL-83).
        r_sib = redis_client.eval(LUA_SLIDING_WINDOW_SCRIPT, 1, key, 60000, 3, "sibling_extra", 65000)
        assert int(r_sib[0]) == 0
        assert redis_client.zcard(key) == 3
        assert redis_client.zscore(key, retry_member) == score_orig

        # End-to-end TonWalletRateLimiter TimeoutError after Lua write -> bounded retry preserves ZSCORE & ZCARD (TC-RL-79, TC-RL-80).
        class _WriteThenTimeoutClient:
            def __init__(self, inner) -> None:
                self._inner = inner
                self.calls = 0

            def eval(self, script, numkeys, k, w_ms, lim, mem, t_ms):
                self.calls += 1
                res = self._inner.eval(script, numkeys, k, w_ms, lim, mem, t_ms)
                if self.calls == 1:
                    with limiter_e2e._lock:
                        limiter_e2e._state_generation += 1
                    raise RedisTimeoutError("dropped response after Lua write")
                return res

            def ping(self):
                return True

        wrapped = _WriteThenTimeoutClient(redis_client)
        limiter_e2e = TonWalletRateLimiter(
            redis_client=wrapped,  # type: ignore[arg-type]
            policies={"challenge": OperationPolicy("challenge", 60, 1, 1)},
            key_prefix=prefix,
        )
        e2e_key = f"{prefix}:challenge:406"
        dec_e2e = limiter_e2e.check_and_consume(operation="challenge", user_id=406)
        assert dec_e2e.allowed is True
        assert wrapped.calls == 2
        assert redis_client.zcard(e2e_key) == 1

        # Absent member on full window -> safely rejects 429 (TC-RL-81).
        r_absent = redis_client.eval(LUA_SLIDING_WINDOW_SCRIPT, 1, key, 60000, 3, "absent_member", 65000)
        assert int(r_absent[0]) == 0
        assert redis_client.zcard(key) == 3

        # Member expired between attempts -> ZREMRANGEBYSCORE prunes old entry, ZADD NX writes new score (TC-RL-82).
        exp_key = f"{prefix}:challenge:405"
        exp_member = "exp_member_1"
        t_sec, t_usec = redis_client.time()
        now_ms = int(t_sec) * 1000 + int(t_usec) // 1000
        old_ms = now_ms - 65000
        redis_client.zadd(exp_key, {exp_member: old_ms})
        r_re = redis_client.eval(LUA_SLIDING_WINDOW_SCRIPT, 1, exp_key, 60000, 3, exp_member, 65000)
        assert int(r_re[0]) == 1
        new_score = redis_client.zscore(exp_key, exp_member)
        assert new_score is not None and float(new_score) > float(old_ms)
    finally:
        _cleanup_rl_prefix(redis_client, prefix)
        redis_client.close()


def test_in_process_fallback_cleanup_key_cap_and_monotonic_clock() -> None:
    """Covers TC-RL-06, TC-RL-21, TC-RL-22, TC-RL-23, TC-RL-24, TC-RL-33, TC-RL-43."""
    clock = _ManualClock(100.0)

    class _DownRedis:
        def __init__(self, exc: Exception) -> None:
            self.exc = exc

        def eval(self, *args, **kwargs):
            raise self.exc

        def ping(self):
            raise self.exc

    # TimeoutError / BusyLoadingError triggers UNAVAILABLE fallback (TC-RL-21).
    limiter = TonWalletRateLimiter(
        redis_client=_DownRedis(RedisTimeoutError("read timed out")),  # type: ignore[arg-type]
        monotonic_fn=clock,
        max_in_process_keys=2,
        probe_interval_seconds=60.0,
    )
    for _ in range(3):
        dec = limiter.check_and_consume(operation="challenge", user_id=1)
        assert dec.state == LimiterState.UNAVAILABLE
        assert dec.source == "in_process"

    with pytest.raises(RateLimitExceededError):
        limiter.check_and_consume(operation="challenge", user_id=1)

    # User 2 fills MAX_IN_PROCESS_KEYS == 2.
    assert limiter.check_and_consume(operation="challenge", user_id=2).allowed is True
    assert limiter.get_state_snapshot().in_process_key_count == 2

    # User 3 arrives while all keys are active -> fails closed 503 without evicting User 1/2 (TC-RL-33).
    with pytest.raises(RateLimiterUnavailableError):
        limiter.check_and_consume(operation="challenge", user_id=3)
    assert limiter.get_state_snapshot().in_process_key_count == 2

    # Still blocked for User 1 until monotonic window expires (even if wall clock changes, TC-RL-43).
    with pytest.raises(RateLimitExceededError):
        limiter.check_and_consume(operation="challenge", user_id=1)

    # Advance monotonic clock past 60s -> expired keys pruned, User 3 succeeds cleanly (TC-RL-22, TC-RL-23).
    clock.advance(61.0)
    assert limiter.check_and_consume(operation="challenge", user_id=3).allowed is True

    # BusyLoadingError also activates fallback.
    busy_limiter = TonWalletRateLimiter(
        redis_client=_DownRedis(BusyLoadingError("loading")),  # type: ignore[arg-type]
        monotonic_fn=clock,
    )
    assert busy_limiter.check_and_consume(operation="challenge", user_id=9).state == LimiterState.UNAVAILABLE


def test_non_availability_redis_error_fails_closed_without_fallback(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Covers TC-RL-20, TC-RL-42, TC-RL-63: ResponseError fails closed, no fallback, safe logs."""

    class _BuggyLuaRedis:
        def eval(self, *args, **kwargs):
            raise RedisResponseError("ERR Error compiling script")

        def ping(self):
            return True

    limiter = TonWalletRateLimiter(redis_client=_BuggyLuaRedis())  # type: ignore[arg-type]
    with caplog.at_level("WARNING"):
        with pytest.raises(RateLimiterUnavailableError):
            limiter.check_and_consume(operation="challenge", user_id=555)

    snap = limiter.get_state_snapshot()
    assert snap.state == LimiterState.HEALTHY
    assert snap.in_process_key_count == 0
    assert "mrkt:wallets:ton:rl" not in caplog.text


def test_independent_health_probe_and_no_429_recovery() -> None:
    """Covers TC-RL-49, 50, 51, 52, 53, 59, 60, 61, 62."""
    clock = _ManualClock(500.0)
    probe_started = threading.Event()
    release_probe = threading.Event()

    class _ControlledRedis:
        def __init__(self) -> None:
            self.eval_calls = 0
            self.ping_calls = 0
            self.fail_eval = True
            self.ping_mode = "fail"  # "fail", "false", "ok", "timeout", "bug", "block_then_ok"

        def eval(self, *args, **kwargs):
            self.eval_calls += 1
            if self.fail_eval:
                raise RedisConnectionError("down")
            return [0, 0, 15]  # simulate 429

        def ping(self):
            self.ping_calls += 1
            if self.ping_mode == "fail":
                raise RedisConnectionError("still down")
            if self.ping_mode == "false":
                return False
            if self.ping_mode == "timeout":
                raise RedisTimeoutError("probe timed out")
            if self.ping_mode == "bug":
                raise RuntimeError("unexpected internal bug")
            if self.ping_mode == "block_then_ok":
                probe_started.set()
                release_probe.wait(timeout=2.0)
                return True
            return True

    r = _ControlledRedis()
    limiter = TonWalletRateLimiter(
        redis_client=r,  # type: ignore[arg-type]
        monotonic_fn=clock,
        probe_interval_seconds=5.0,
    )

    # Transition HEALTHY -> UNAVAILABLE.
    assert limiter.check_and_consume(operation="challenge", user_id=1).state == LimiterState.UNAVAILABLE
    assert r.eval_calls == 1
    assert r.ping_calls == 0

    # Before 5s elapsed: zero probes executed (TC-RL-49).
    clock.advance(2.0)
    assert limiter.check_and_consume(operation="challenge", user_id=1).state == LimiterState.UNAVAILABLE
    assert r.ping_calls == 0
    assert r.eval_calls == 1  # Zero Redis Lua calls during UNAVAILABLE.

    # Timeout / False / Unexpected exception during probe keep UNAVAILABLE & reset probe_in_flight (TC-RL-61, TC-RL-62).
    for mode in ("timeout", "false", "bug"):
        clock.advance(5.1)
        r.ping_mode = mode
        limiter.check_and_consume(operation="challenge", user_id=2)
        snap = limiter.get_state_snapshot()
        assert snap.state == LimiterState.UNAVAILABLE
        assert snap.probe_in_flight is False

    # Probe storm prevention: concurrent requests at probe interval elect ONLY 1 Probe Leader (TC-RL-50).
    clock.advance(5.1)
    r.ping_mode = "block_then_ok"
    r.ping_calls = 0
    eval_before = r.eval_calls

    def _concurrent_call(uid: int) -> None:
        limiter.check_and_consume(operation="challenge", user_id=uid)

    t_leader = threading.Thread(target=_concurrent_call, args=(10,))
    t_leader.start()
    assert probe_started.wait(timeout=2.0)
    assert limiter.get_state_snapshot().probe_in_flight is True

    followers = [threading.Thread(target=_concurrent_call, args=(11 + i,)) for i in range(4)]
    for f in followers:
        f.start()
    for f in followers:
        f.join(timeout=2.0)
    assert r.ping_calls == 1  # Only Probe Leader called PING!

    release_probe.set()
    t_leader.join(timeout=2.0)
    snap = limiter.get_state_snapshot()
    assert snap.probe_in_flight is False
    assert snap.state == LimiterState.RECOVERY_GRACE  # TC-RL-52
    assert r.eval_calls == eval_before  # Health probe never called Lua / never touched ZSET (TC-RL-59).


def test_recovery_grace_parallel_checks_rollback_and_verified_exit() -> None:
    """Covers TC-RL-15, 16, 30, 31, 38, 39, 40, 58, 64, 70, 71."""
    clock = _ManualClock(2000.0)

    class _ToggleRedis:
        def __init__(self) -> None:
            self.fail_eval = True
            self.return_429 = False
            self.eval_calls = 0

        def eval(self, *args, **kwargs):
            self.eval_calls += 1
            if self.fail_eval:
                raise RedisConnectionError("outage")
            if self.return_429:
                return [0, 0, 12]
            return [1, 5, 0]

        def ping(self):
            return True

    r = _ToggleRedis()
    limiter = TonWalletRateLimiter(
        redis_client=r,  # type: ignore[arg-type]
        monotonic_fn=clock,
        probe_interval_seconds=5.0,
        grace_period_seconds=60.0,
    )

    # 1. Fail into UNAVAILABLE and consume 1 local challenge slot for user 1.
    limiter.check_and_consume(operation="challenge", user_id=1)
    clock.advance(5.1)
    # Probe succeeds via request for user 2 -> enters RECOVERY_GRACE.
    limiter.check_and_consume(operation="challenge", user_id=2)
    assert limiter.get_state_snapshot().state == LimiterState.RECOVERY_GRACE

    # 2. During RECOVERY_GRACE, Redis 429 rolls back local reservation (TC-RL-31).
    r.fail_eval = False
    r.return_429 = True
    with pytest.raises(RateLimitExceededError):
        limiter.check_and_consume(operation="challenge", user_id=1)
    # User 1 still only had 1 prior slot (out of fallback=3), so 2 more succeed!
    r.return_429 = False
    assert limiter.check_and_consume(operation="challenge", user_id=1).allowed is True
    assert limiter.check_and_consume(operation="challenge", user_id=1).allowed is True

    # 4th local attempt hits In-Process limit BEFORE calling Redis Lua (TC-RL-30: 0 Redis calls!).
    calls_before = r.eval_calls
    with pytest.raises(RateLimitExceededError):
        limiter.check_and_consume(operation="challenge", user_id=1)
    assert r.eval_calls == calls_before

    # 3. Grace exit: time >= grace_until alone does NOT move to HEALTHY if Redis fails (TC-RL-39, TC-RL-71).
    clock.advance(61.0)
    r.fail_eval = True
    dec_fail = limiter.check_and_consume(operation="challenge", user_id=7)
    assert dec_fail.state == LimiterState.UNAVAILABLE  # Reverted to UNAVAILABLE with single local entry!

    # Recover again via PING, advance >= 60s, then let Redis Lua succeed -> RECOVERED_STABLE (TC-RL-70).
    clock.advance(5.1)
    limiter.check_and_consume(operation="challenge", user_id=8)
    assert limiter.get_state_snapshot().state == LimiterState.RECOVERY_GRACE
    clock.advance(61.0)
    r.fail_eval = False
    dec_ok = limiter.check_and_consume(operation="challenge", user_id=8)
    assert dec_ok.state == LimiterState.HEALTHY

    # Now in HEALTHY, user 8 gets full Redis limit (fallback cap 3 no longer restricts!).
    for _ in range(5):
        assert limiter.check_and_consume(operation="challenge", user_id=8).state == LimiterState.HEALTHY

    # 4. Staggered worker recovery & simulated worker restart sharing real Redis (TC-RL-17, TC-RL-18).
    redis_client = get_redis_client()
    prefix = _rl_prefix()
    try:
        worker1 = TonWalletRateLimiter(
            redis_client=redis_client,
            monotonic_fn=clock,
            key_prefix=prefix,
            probe_interval_seconds=5.0,
        )
        with worker1._lock:
            worker1._state = LimiterState.RECOVERY_GRACE
            worker1._state_generation = 2
            worker1._grace_until = clock() + 60.0

        down_stub = _ToggleRedis()
        down_stub.fail_eval = True
        worker2 = TonWalletRateLimiter(
            redis_client=down_stub,  # type: ignore[arg-type]
            monotonic_fn=clock,
            probe_interval_seconds=5.0,
        )
        assert worker1.check_and_consume(operation="challenge", user_id=901).state == LimiterState.RECOVERY_GRACE
        assert worker2.check_and_consume(operation="challenge", user_id=901).state == LimiterState.UNAVAILABLE

        # Simulated worker1 restart (fresh TonWalletRateLimiter): local state resets, Redis keeps enforcing.
        worker1_restarted = TonWalletRateLimiter(redis_client=redis_client, monotonic_fn=clock, key_prefix=prefix)
        assert worker1_restarted.get_state_snapshot().state == LimiterState.HEALTHY
        assert worker1_restarted.check_and_consume(operation="challenge", user_id=901).remaining == 8
    finally:
        _cleanup_rl_prefix(redis_client, prefix)
        redis_client.close()


def test_state_generation_races_and_bounded_stale_re_evaluation() -> None:
    """Covers TC-RL-47, 67, 68, 69, 73, 75, 76, 77, 78, 84."""
    clock = _ManualClock(3000.0)
    b_entered_eval = threading.Event()
    b_release_eval = threading.Event()

    class _RaceRedis:
        def __init__(self) -> None:
            self.call_count = 0

        def eval(self, *args, **kwargs):
            self.call_count += 1
            idx = self.call_count
            if idx == 1:
                # Thread B (first to enter eval) pauses until A moves worker to UNAVAILABLE, then returns stale allow!
                b_entered_eval.set()
                b_release_eval.wait(timeout=2.0)
                return [1, 9, 0]
            if idx == 2:
                # Thread A fails with ConnectionError -> transitions HEALTHY(0) -> UNAVAILABLE(1).
                raise RedisConnectionError("A hit outage")
            return [1, 8, 0]

        def ping(self):
            return False

    race_redis = _RaceRedis()
    limiter = TonWalletRateLimiter(
        redis_client=race_redis,  # type: ignore[arg-type]
        monotonic_fn=clock,
        probe_interval_seconds=5.0,
    )

    res_b: list = []

    def _run_b() -> None:
        res_b.append(limiter.check_and_consume(operation="challenge", user_id=50))

    tb = threading.Thread(target=_run_b)
    tb.start()
    assert b_entered_eval.wait(timeout=2.0)

    # Lock must NOT be held by B during slow Redis I/O (TC-RL-47), so A runs concurrently.
    dec_a = limiter.check_and_consume(operation="challenge", user_id=51)
    assert dec_a.state == LimiterState.UNAVAILABLE
    gen_after_a = limiter.get_state_snapshot().state_generation
    assert gen_after_a == 1

    # Release B's stale Redis success: must NOT revert UNAVAILABLE -> HEALTHY or RECOVERY_GRACE (TC-RL-67, TC-RL-68).
    b_release_eval.set()
    tb.join(timeout=2.0)
    assert limiter.get_state_snapshot().state == LimiterState.UNAVAILABLE
    assert limiter.get_state_snapshot().state_generation == gen_after_a
    assert res_b[0].state == LimiterState.UNAVAILABLE

    # Next: stale ConnectionError returning after worker recovered to newer HEALTHY epoch -> retries Lua (TC-RL-73).
    c_entered = threading.Event()
    c_release = threading.Event()
    members_seen: list[str] = []

    class _FullRecoveryRaceRedis:
        def __init__(self) -> None:
            self.calls = 0

        def eval(self, script, numkeys, key, window_ms, limit, member, ttl_ms):
            self.calls += 1
            members_seen.append(member)
            if self.calls == 1:
                c_entered.set()
                c_release.wait(timeout=2.0)
                raise RedisConnectionError("stale C error")
            return [1, 9, 0]

        def ping(self):
            return True

    r2 = _FullRecoveryRaceRedis()
    limiter2 = TonWalletRateLimiter(
        redis_client=r2,  # type: ignore[arg-type]
        monotonic_fn=clock,
        probe_interval_seconds=5.0,
        grace_period_seconds=60.0,
    )
    res_c: list = []
    tc = threading.Thread(target=lambda: res_c.append(limiter2.check_and_consume(operation="challenge", user_id=60)))
    tc.start()
    assert c_entered.wait(timeout=2.0)

    # Simulate another worker path moving state_generation forward back to HEALTHY (gen=2).
    with limiter2._lock:
        limiter2._state = LimiterState.HEALTHY
        limiter2._state_generation = 2

    c_release.set()
    tc.join(timeout=2.0)
    assert res_c[0].state == LimiterState.HEALTHY
    assert res_c[0].source == "redis"
    assert len(members_seen) == 2 and members_seen[0] == members_seen[1]  # Same member reused (TC-RL-74)!

    # Test stale ConnectionError under RECOVERY_GRACE (enforces both limiters, TC-RL-75)
    # and exhaustion of MAX_GENERATION_RETRIES = 2 failing closed 503 (TC-RL-77, TC-RL-84).
    class _AlwaysTimeoutKeepMutating:
        def eval(self, *args, **kwargs):
            with limiter3._lock:
                limiter3._state = LimiterState.HEALTHY
                limiter3._state_generation += 1
            raise RedisTimeoutError("timed out")

        def ping(self):
            return True

    limiter3 = TonWalletRateLimiter(
        redis_client=_AlwaysTimeoutKeepMutating(),  # type: ignore[arg-type]
        monotonic_fn=clock,
        max_generation_retries=2,
    )
    with pytest.raises(RateLimiterUnavailableError):
        limiter3.check_and_consume(operation="challenge", user_id=70)
    assert limiter3.get_state_snapshot().in_process_key_count == 0

    # Test TC-RL-75: stale ConnectionError returning while current_state == RECOVERY_GRACE enforces both limiters.
    g_entered = threading.Event()
    g_release = threading.Event()
    grace_members: list[str] = []

    class _GraceRaceRedis:
        def __init__(self) -> None:
            self.calls = 0

        def eval(self, script, numkeys, key, window_ms, limit, member, ttl_ms):
            self.calls += 1
            grace_members.append(member)
            if self.calls == 1:
                g_entered.set()
                g_release.wait(timeout=2.0)
                raise RedisConnectionError("stale error before RECOVERY_GRACE")
            return [1, 8, 0]

        def ping(self):
            return True

    limiter4 = TonWalletRateLimiter(
        redis_client=_GraceRaceRedis(),  # type: ignore[arg-type]
        monotonic_fn=clock,
        policies={"challenge": OperationPolicy("challenge", 60, 10, 1)},
    )
    res_g: list = []
    tg = threading.Thread(target=lambda: res_g.append(limiter4.check_and_consume(operation="challenge", user_id=80)))
    tg.start()
    assert g_entered.wait(timeout=2.0)
    with limiter4._lock:
        limiter4._state = LimiterState.RECOVERY_GRACE
        limiter4._state_generation = 2
        limiter4._grace_until = clock() + 60.0
    g_release.set()
    tg.join(timeout=2.0)
    assert res_g[0].state == LimiterState.RECOVERY_GRACE
    assert res_g[0].source == "redis_and_in_process"
    assert len(grace_members) == 2 and grace_members[0] == grace_members[1]
    # Because In-Process fallback=1 was consumed once during RECOVERY_GRACE, next call hits 429 locally!
    with pytest.raises(RateLimitExceededError):
        limiter4.check_and_consume(operation="challenge", user_id=80)

    # Test TC-RL-76: stale ConnectionError returning while current_state == UNAVAILABLE reuses local reservation (<= 1).
    u_entered = threading.Event()
    u_release = threading.Event()

    class _GraceToUnavailRaceRedis:
        def eval(self, *args, **kwargs):
            u_entered.set()
            u_release.wait(timeout=2.0)
            raise RedisConnectionError("stale grace error")

        def ping(self):
            return False

    limiter5 = TonWalletRateLimiter(
        redis_client=_GraceToUnavailRaceRedis(),  # type: ignore[arg-type]
        monotonic_fn=clock,
        policies={"challenge": OperationPolicy("challenge", 60, 10, 2)},
    )
    with limiter5._lock:
        limiter5._state = LimiterState.RECOVERY_GRACE
        limiter5._state_generation = 1
        limiter5._grace_until = clock() + 60.0
    res_u: list = []
    tu = threading.Thread(target=lambda: res_u.append(limiter5.check_and_consume(operation="challenge", user_id=81)))
    tu.start()
    assert u_entered.wait(timeout=2.0)
    with limiter5._lock:
        limiter5._state = LimiterState.UNAVAILABLE
        limiter5._state_generation = 2
    u_release.set()
    tu.join(timeout=2.0)
    assert res_u[0].state == LimiterState.UNAVAILABLE
    # Only 1 local reservation recorded for user 81 (fallback limit=2 -> 1 more allowed, then 429).
    assert limiter5.check_and_consume(operation="challenge", user_id=81).allowed is True
    with pytest.raises(RateLimitExceededError):
        limiter5.check_and_consume(operation="challenge", user_id=81)

    # Test TC-RL-78: stale Redis 429 rolls back tentative local reservation without calling Redis twice.
    r429_entered = threading.Event()
    r429_release = threading.Event()

    class _Stale429Redis:
        def __init__(self) -> None:
            self.calls = 0

        def eval(self, *args, **kwargs):
            self.calls += 1
            r429_entered.set()
            r429_release.wait(timeout=2.0)
            return [0, 0, 19]

        def ping(self):
            return False

    r429 = _Stale429Redis()
    limiter6 = TonWalletRateLimiter(
        redis_client=r429,  # type: ignore[arg-type]
        monotonic_fn=clock,
        policies={"challenge": OperationPolicy("challenge", 60, 10, 1)},
    )
    with limiter6._lock:
        limiter6._state = LimiterState.RECOVERY_GRACE
        limiter6._state_generation = 1
        limiter6._grace_until = clock() + 60.0
    exc_box: list = []

    def _run_stale_429() -> None:
        try:
            limiter6.check_and_consume(operation="challenge", user_id=82)
        except Exception as e:
            exc_box.append(e)

    t429 = threading.Thread(target=_run_stale_429)
    t429.start()
    assert r429_entered.wait(timeout=2.0)
    with limiter6._lock:
        limiter6._state = LimiterState.UNAVAILABLE
        limiter6._state_generation = 2
    r429_release.set()
    t429.join(timeout=2.0)
    assert isinstance(exc_box[0], RateLimitExceededError)
    assert r429.calls == 1
    assert limiter6.get_state_snapshot().in_process_key_count == 0  # Rolled back!


def test_fastapi_endpoint_ordering_redaction_unlink_and_event_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Covers TC-RL-05, 08, 11, 20, 28, 34, 35, 54, 55, 66."""
    # 1. Structural check: all 5 routes & dependencies are sync def (TC-RL-66).
    for fn in (
        create_ton_proof_challenge,
        verify_and_link_ton_wallet,
        list_linked_ton_wallets,
        unlink_ton_wallet,
        get_linked_ton_wallet_balance,
    ):
        assert not inspect.iscoroutinefunction(fn)
    for route in ton_wallets_router.routes:
        assert not inspect.iscoroutinefunction(route.endpoint)
        for dep in route.dependant.dependencies:
            assert not inspect.iscoroutinefunction(dep.call)

    # 2. Setup FastAPI + PostgreSQL + isolated Redis limiter.
    jwt_secret = "test-jwt-secret-rate-limit-api-32chars"
    monkeypatch.setenv("JWT_SECRET_KEY", jwt_secret)
    get_settings.cache_clear()
    settings = Settings(jwt_secret_key=jwt_secret, tonconnect_expected_domain="staging.mrkt.local")
    redis_client = get_redis_client()
    prefix = _rl_prefix()
    policies = {
        "challenge": OperationPolicy("challenge", 60, 2, 1),
        "verify": OperationPolicy("verify", 60, 2, 1),
        "list": OperationPolicy("list", 60, 2, 1),
        "unlink": OperationPolicy("unlink", 60, 1, 1),
        "balance": OperationPolicy("balance", 60, 2, 1),
    }
    limiter = TonWalletRateLimiter(redis_client=redis_client, policies=policies, key_prefix=prefix)
    call_counter = {"count": 0}
    orig_check = limiter.check_and_consume

    def _counting_check(**kwargs):
        call_counter["count"] += 1
        return orig_check(**kwargs)

    limiter.check_and_consume = _counting_check  # type: ignore[method-assign]
    app.dependency_overrides[get_ton_wallet_rate_limiter] = lambda: limiter

    db = SessionLocal()
    ensure_default_roles(db)
    db.commit()
    created_user_ids: list[int] = []

    def _create_user_headers(role_code: str) -> tuple[User, dict[str, str]]:
        uname = f"rlapi_{role_code.lower()}_{uuid.uuid4().hex[:8]}"
        user = User(
            username=uname,
            email=f"{uname}@mrkt.local",
            password_hash="argon2id$hash",
            is_active=True,
        )
        db.add(user)
        db.flush()
        role = db.scalar(select(Role).where(Role.code == role_code))
        assert role is not None
        db.add(UserRole(user_id=user.id, role_id=role.id))
        db.commit()
        db.refresh(user)
        created_user_ids.append(user.id)
        from app.modules.auth.security import create_access_token

        token = create_access_token(subject_user_id=user.id, roles=[role_code], settings=settings)
        return user, {"Authorization": f"Bearer {token}"}

    try:
        user_op, headers_op = _create_user_headers("OPERATOR")
        _, headers_analyst = _create_user_headers("ANALYST")
        client = TestClient(app)

        # Auth/RBAC executes before user rate limiter (TC-RL-05, TC-RL-28, TC-RL-34).
        assert client.get("/api/v1/wallets/ton/").status_code == 401
        assert client.get("/api/v1/wallets/ton/", headers=headers_analyst).status_code == 403
        assert call_counter["count"] == 0

        # Active wallet linked in DB for DELETE 200 / 429 check (TC-RL-35).
        sk = SigningKey.generate()
        state_cell = StateInit(
            code=load_v4r2_code_cell(),
            data=(
                begin_cell()
                .store_uint(0, 32)
                .store_uint(12345, 32)
                .store_bytes(bytes(sk.verify_key))
                .store_bit(0)
                .end_cell()
            ),
        ).serialize()
        addr = Address((0, state_cell.hash))
        w = LinkedTonWallet(
            user_id=user_op.id,
            public_address=addr.to_str(is_user_friendly=False),
            workchain=0,
            chain_id=-239,
            wallet_version="wallet_v4r2",
            public_key=bytes(sk.verify_key).hex(),
            state_init_hash=state_cell.hash.hex(),
            ton_proof_verified_at=datetime.now(timezone.utc),
            is_active=True,
        )
        db.add(w)
        db.commit()
        db.refresh(w)

        # 2nd DELETE exceeds unlink limit=1 -> 429, Retry-After >= 1, body redacted (TC-RL-11, TC-RL-35).
        w2 = LinkedTonWallet(
            user_id=user_op.id,
            public_address="0:" + "cd" * 32,
            workchain=0,
            chain_id=-3,
            wallet_version="wallet_v4r2",
            public_key="ab" * 32,
            state_init_hash="ef" * 32,
            ton_proof_verified_at=datetime.now(timezone.utc),
            is_active=True,
        )
        db.add(w2)
        db.commit()
        db.refresh(w2)

        assert client.delete(f"/api/v1/wallets/ton/{w.id}", headers=headers_op).status_code == 200
        r_429 = client.delete(f"/api/v1/wallets/ton/{w2.id}", headers=headers_op)
        assert r_429.status_code == 429
        assert int(r_429.headers["retry-after"]) >= 1
        assert r_429.json() == {
            "detail": {"code": "RATE_LIMITED", "message": "Too many requests. Please retry later."}
        }
        assert prefix not in r_429.text
        db.refresh(w2)
        assert w2.is_active is True  # DB untouched on 429!

        # Verify downstream service is NOT called at all when rate limiter rejects 429 (TC-RL-02, TC-RL-08).
        from app.api.v1.ton_wallets import get_challenge_service

        challenge_calls = {"count": 0}

        class _SpyChallengeService:
            def issue_challenge(self, **kwargs):
                challenge_calls["count"] += 1
                raise AssertionError("Should not execute when rate limited")

        app.dependency_overrides[get_challenge_service] = lambda: _SpyChallengeService()
        # Challenge limit=2 in this test fixture; replace with exhausted limiter to prove 0 downstream calls.
        class _Always429Limiter:
            def check_and_consume(self, *, operation: str, user_id: int):
                raise RateLimitExceededError(5)

        app.dependency_overrides[get_ton_wallet_rate_limiter] = lambda: _Always429Limiter()
        r_ch_429 = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_op)
        assert r_ch_429.status_code == 429
        assert challenge_calls["count"] == 0
        app.dependency_overrides[get_ton_wallet_rate_limiter] = lambda: limiter
        app.dependency_overrides.pop(get_challenge_service, None)

        # 3. ASGI event loop non-blocking check with concurrent requests (TC-RL-54, TC-RL-55).
        async def _check_event_loop_ticks() -> int:
            ticks = 0
            stop = False

            async def _ticker() -> None:
                nonlocal ticks
                while not stop:
                    await asyncio.sleep(0.005)
                    ticks += 1

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
                ticker_task = asyncio.create_task(_ticker())
                resps = await asyncio.gather(
                    *[ac.get("/api/v1/wallets/ton/", headers=headers_op) for _ in range(4)]
                )
                stop = True
                await ticker_task
            assert [r.status_code for r in resps].count(200) == 2
            assert [r.status_code for r in resps].count(429) == 2
            return ticks

        assert asyncio.run(_check_event_loop_ticks()) >= 1

        # 4. API-level fail-closed 503 SERVICE_UNAVAILABLE when RateLimiterUnavailableError is raised.
        class _FailClosedLimiter:
            def check_and_consume(self, *, operation: str, user_id: int):
                raise RateLimiterUnavailableError("Rate limiter unavailable.")

        app.dependency_overrides[get_ton_wallet_rate_limiter] = lambda: _FailClosedLimiter()
        r_503 = client.get("/api/v1/wallets/ton/", headers=headers_op)
        assert r_503.status_code == 503
        assert r_503.json()["detail"]["code"] == "SERVICE_UNAVAILABLE"
    finally:
        db.rollback()
        app.dependency_overrides.clear()
        get_settings.cache_clear()
        _cleanup_rl_prefix(redis_client, prefix)
        redis_client.close()
        if created_user_ids:
            db.execute(delete(LinkedTonWallet).where(LinkedTonWallet.user_id.in_(created_user_ids)))
            db.execute(
                delete(SecurityAuditLog).where(
                    SecurityAuditLog.actor_user_id.in_(created_user_ids)
                )
            )
            db.execute(delete(UserRole).where(UserRole.user_id.in_(created_user_ids)))
            db.execute(delete(User).where(User.id.in_(created_user_ids)))
            db.commit()
        db.close()


def test_settings_driven_worker_count_fallback_quotas_and_zero_db_writes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Covers Decision B & TC-RL-07, TC-RL-08, TC-API-29: Settings, validation, multi-worker bounds."""
    from pydantic import ValidationError
    from sqlalchemy import event

    # 1. Defaults match approved conservative per-worker fallback limits and W=None.
    default_settings = Settings(jwt_secret_key="test-jwt-secret-key-at-least-32-bytes")
    default_limiter = TonWalletRateLimiter(settings=default_settings)
    assert default_limiter.worker_count is None
    assert default_limiter.get_policy("challenge").fallback_per_worker_limit == 3
    assert default_limiter.get_policy("verify").fallback_per_worker_limit == 3
    assert default_limiter.get_policy("list").fallback_per_worker_limit == 10
    assert default_limiter.get_policy("unlink").fallback_per_worker_limit == 3
    assert default_limiter.get_policy("balance").fallback_per_worker_limit == 4
    assert default_limiter.effective_aggregate_fallback_ceiling("balance") is None

    # 2. Environment-variable overrides propagate through get_settings() into TonWalletRateLimiter.
    monkeypatch.setenv("JWT_SECRET_KEY", "test-jwt-secret-key-at-least-32-bytes")
    monkeypatch.setenv("TON_WALLET_RL_WORKER_COUNT", "3")
    monkeypatch.setenv("TON_WALLET_RL_FALLBACK_CHALLENGE_LIMIT", "2")
    monkeypatch.setenv("TON_WALLET_RL_FALLBACK_BALANCE_LIMIT", "2")
    get_settings.cache_clear()
    try:
        env_settings = get_settings()

        class _DownRedis:
            def eval(self, *args, **kwargs):
                raise RedisConnectionError("redis down")

            def ping(self):
                return False

        # Multiple independent worker instances share Settings but enforce per_worker_limit locally.
        workers = [
            TonWalletRateLimiter(
                redis_client=_DownRedis(),  # type: ignore[arg-type]
                settings=env_settings,
            )
            for _ in range(3)
        ]
        assert workers[0].worker_count == 3
        assert workers[0].effective_aggregate_fallback_ceiling("balance") == 6
        assert workers[0].get_policy("list").fallback_per_worker_limit == 10  # Isolated!

        # Verify ZERO PostgreSQL queries executed during Redis outage fallback.
        db_queries: list[str] = []

        def _track_sql(conn, cursor, statement, parameters, context, executemany):
            db_queries.append(statement)

        from app.core.database import engine

        event.listen(engine, "before_cursor_execute", _track_sql)
        try:
            total_allowed_balance = 0
            for w in workers:
                for _ in range(2):
                    assert w.check_and_consume(operation="balance", user_id=777).allowed is True
                    total_allowed_balance += 1
                with pytest.raises(RateLimitExceededError):
                    w.check_and_consume(operation="balance", user_id=777)
            assert total_allowed_balance == 6  # Aggregate across W=3 equals 2 * 3.
            # Quota isolation: user 777 on challenge still has its own 2/worker quota.
            assert workers[0].check_and_consume(operation="challenge", user_id=777).allowed is True
            assert db_queries == []
        finally:
            event.remove(engine, "before_cursor_execute", _track_sql)
    finally:
        get_settings.cache_clear()

    # 3. Invalid configuration values fail validation cleanly.
    for invalid_kwargs in (
        {"ton_wallet_rl_worker_count": 0},
        {"ton_wallet_rl_worker_count": -1},
        {"ton_wallet_rl_fallback_balance_limit": 0},
        {"ton_wallet_rl_fallback_challenge_limit": -5},
        {"redis_socket_timeout_seconds": 0},
    ):
        with pytest.raises(ValidationError):
            Settings(jwt_secret_key="test-jwt-secret-key-at-least-32-bytes", **invalid_kwargs)
