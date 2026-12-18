"""PostgreSQL + real-Redis + MockTransport tests for TonWalletBalanceService (P8-T1.4-B Step 3.2/2.1)."""

from datetime import datetime, timezone
from decimal import Decimal
import time
import uuid

from fastapi.testclient import TestClient
import httpx
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import delete, select

from app.api.v1.ton_wallets import get_balance_service
from app.core.config import Settings, get_settings
from app.core.database import SessionLocal
from app.core.redis import get_redis_client
from app.main import app
from app.modules.auth.models import SecurityAuditLog
from app.modules.auth.security import create_access_token
from app.modules.users.bootstrap import ensure_default_roles
from app.modules.users.models import Role, User, UserRole
from app.modules.wallets.balance_service import TonWalletBalanceService
from app.modules.wallets.linking_service import WalletLinkingError
from app.modules.wallets.models import LinkedTonWallet


@pytest.fixture
def balance_env(monkeypatch: pytest.MonkeyPatch):
    """Isolated PostgreSQL + real Redis + MockTransport environment for balance tests."""
    jwt_secret = "test-jwt-secret-for-ton-balance-32chars"
    monkeypatch.setenv("JWT_SECRET_KEY", jwt_secret)
    get_settings.cache_clear()

    settings = Settings(
        jwt_secret_key=jwt_secret,
        toncenter_mainnet_rpc_url="https://mainnet-rpc.mock.local/api/v2",
        toncenter_testnet_rpc_url="https://testnet-rpc.mock.local/api/v2",
        ton_rpc_timeout_seconds=5.0,
        ton_balance_cache_ttl_seconds=15,
    )

    redis_client = get_redis_client()
    redis_client.ping()
    prefix = f"test_ton_bal_{uuid.uuid4().hex[:8]}:"

    db = SessionLocal()
    ensure_default_roles(db)
    db.commit()
    created_user_ids: list[int] = []

    def _create_user(role_code: str = "OPERATOR") -> tuple[User, dict[str, str]]:
        uname = f"bal_{role_code.lower()}_{uuid.uuid4().hex[:8]}"
        user = User(
            username=uname,
            email=f"{uname}@mrkt.local",
            password_hash="argon2id$test_hash",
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
        token = create_access_token(
            subject_user_id=user.id,
            roles=[role_code],
            settings=settings,
        )
        return user, {"Authorization": f"Bearer {token}"}

    def _insert_wallet(
        user_id: int,
        *,
        public_address: str,
        chain_id: int = -239,
        is_active: bool = True,
    ) -> LinkedTonWallet:
        now = datetime.now(timezone.utc)
        w = LinkedTonWallet(
            user_id=user_id,
            public_address=public_address,
            workchain=0,
            chain_id=chain_id,
            wallet_version="wallet_v4r2",
            wallet_app="tonkeeper",
            public_key="cd" * 32,
            state_init_hash="ef" * 32,
            ton_proof_verified_at=now,
            is_active=is_active,
            unlinked_at=None if is_active else now,
        )
        db.add(w)
        db.commit()
        db.refresh(w)
        return w

    try:
        yield db, settings, redis_client, prefix, _create_user, _insert_wallet
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
        for key in redis_client.scan_iter(f"{prefix}*"):
            redis_client.delete(key)
        if created_user_ids:
            db.execute(
                delete(LinkedTonWallet).where(LinkedTonWallet.user_id.in_(created_user_ids))
            )
            db.execute(
                delete(SecurityAuditLog).where(
                    SecurityAuditLog.actor_user_id.in_(created_user_ids)
                )
            )
            db.execute(delete(UserRole).where(UserRole.user_id.in_(created_user_ids)))
            db.execute(delete(User).where(User.id.in_(created_user_ids)))
            db.commit()
        db.close()


def test_mainnet_testnet_rpc_and_cache_isolation_and_ttl_expiry(balance_env) -> None:
    db, settings, redis_client, prefix, create_user, insert_wallet = balance_env
    user, headers = create_user("OPERATOR")
    addr = "0:" + ("11" * 32)
    w_main = insert_wallet(user.id, public_address=addr, chain_id=-239)
    w_test = insert_wallet(user.id, public_address=addr, chain_id=-3)

    calls: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if "mainnet-rpc" in str(request.url):
            return httpx.Response(200, json={"ok": True, "result": "1500000000"})
        return httpx.Response(200, json={"ok": True, "result": "2500000000"})

    http_client = httpx.Client(transport=httpx.MockTransport(_handler))
    short_ttl_settings = Settings(
        jwt_secret_key=settings.jwt_secret_key,
        toncenter_mainnet_rpc_url=settings.toncenter_mainnet_rpc_url,
        toncenter_testnet_rpc_url=settings.toncenter_testnet_rpc_url,
        ton_balance_cache_ttl_seconds=1,
    )
    svc = TonWalletBalanceService(
        redis_client=redis_client,
        http_client=http_client,
        settings=short_ttl_settings,
        cache_prefix=prefix,
    )
    app.dependency_overrides[get_balance_service] = lambda: svc
    client = TestClient(app)

    # 1. Mainnet RPC -> cached=False
    r_m1 = client.get(f"/api/v1/wallets/ton/{w_main.id}/balance", headers=headers)
    assert r_m1.status_code == 200
    assert r_m1.json()["balance_ton"] == "1.500000000"
    assert r_m1.json()["balance_nanotons"] == "1500000000"
    assert r_m1.json()["cached"] is False
    assert r_m1.json()["chain_id"] == -239
    assert "public_key" not in r_m1.json()
    assert "state_init_hash" not in r_m1.json()

    # 2. Testnet RPC (same address, separate cache key) -> cached=False
    r_t1 = client.get(f"/api/v1/wallets/ton/{w_test.id}/balance", headers=headers)
    assert r_t1.status_code == 200
    assert r_t1.json()["balance_ton"] == "2.500000000"
    assert r_t1.json()["balance_nanotons"] == "2500000000"
    assert r_t1.json()["cached"] is False
    assert r_t1.json()["chain_id"] == -3
    assert len(calls) == 2

    # 3. Cache hit within TTL
    r_m2 = client.get(f"/api/v1/wallets/ton/{w_main.id}/balance", headers=headers)
    assert r_m2.status_code == 200
    assert r_m2.json()["cached"] is True
    assert r_m2.json()["balance_ton"] == "1.500000000"
    assert r_m2.json()["balance_nanotons"] == "1500000000"
    assert len(calls) == 2

    # 4. TTL expires -> re-fetches from RPC
    time.sleep(1.2)
    r_m3 = client.get(f"/api/v1/wallets/ton/{w_main.id}/balance", headers=headers)
    assert r_m3.status_code == 200
    assert r_m3.json()["cached"] is False
    assert len(calls) == 3


def test_redis_outage_falls_back_to_rpc_and_does_not_write_cache(
    balance_env,
    caplog: pytest.LogCaptureFixture,
) -> None:
    db, settings, _, prefix, create_user, insert_wallet = balance_env
    user, _ = create_user("OPERATOR")
    wallet = insert_wallet(user.id, public_address="0:" + ("22" * 32), chain_id=-239)

    class BrokenRedis:
        set_called = False

        def get(self, *args, **kwargs):
            raise RedisConnectionError("redis down")

        def set(self, *args, **kwargs):
            self.set_called = True
            raise AssertionError("set must not be called when Redis get failed")

    broken_redis = BrokenRedis()
    http_ok = httpx.Client(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={"ok": True, "result": "0"})
        )
    )
    svc_ok = TonWalletBalanceService(
        redis_client=broken_redis,  # type: ignore[arg-type]
        http_client=http_ok,
        settings=settings,
        cache_prefix=prefix,
    )
    with caplog.at_level("WARNING"):
        dto = svc_ok.get_wallet_balance(db, actor_user=user, wallet_id=wallet.id)

    assert dto.balance_ton == Decimal("0.000000000")
    assert format(dto.balance_ton, "f") == "0.000000000"
    assert dto.balance_nanotons == "0"
    assert dto.cached is False
    assert broken_redis.set_called is False
    assert wallet.public_key not in caplog.text

    # Redis down + RPC timeout/error -> 503 SERVICE_UNAVAILABLE & wallet stays active
    def _timeout_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=req)

    svc_fail = TonWalletBalanceService(
        redis_client=broken_redis,  # type: ignore[arg-type]
        http_client=httpx.Client(transport=httpx.MockTransport(_timeout_handler)),
        settings=settings,
        cache_prefix=prefix,
    )
    with pytest.raises(WalletLinkingError) as exc_info:
        svc_fail.get_wallet_balance(db, actor_user=user, wallet_id=wallet.id)
    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "SERVICE_UNAVAILABLE"

    db.refresh(wallet)
    assert wallet.is_active is True


def test_rpc_5xx_and_invalid_responses_return_503_distinct_from_zero(balance_env) -> None:
    db, settings, redis_client, prefix, create_user, insert_wallet = balance_env
    user, _ = create_user("OPERATOR")
    wallet = insert_wallet(user.id, public_address="0:" + ("33" * 32), chain_id=-239)

    bad_responses = [
        httpx.Response(502, text="bad gateway"),
        httpx.Response(200, json={"ok": False, "error": "rate limit"}),
        httpx.Response(200, json={"ok": True, "result": None}),
        httpx.Response(200, json={"ok": True, "result": "not-a-number"}),
        httpx.Response(200, json={"ok": True, "result": True}),
    ]
    for resp in bad_responses:
        svc = TonWalletBalanceService(
            redis_client=redis_client,
            http_client=httpx.Client(transport=httpx.MockTransport(lambda req, r=resp: r)),
            settings=settings,
            cache_prefix=prefix,
        )
        with pytest.raises(WalletLinkingError) as exc_info:
            svc.get_wallet_balance(db, actor_user=user, wallet_id=wallet.id)
        assert exc_info.value.status_code == 503
        assert exc_info.value.code == "SERVICE_UNAVAILABLE"

    db.refresh(wallet)
    assert wallet.is_active is True


def test_unlinked_wallet_409_and_non_owned_404_and_admin_access_without_rpc(balance_env) -> None:
    db, settings, redis_client, prefix, create_user, insert_wallet = balance_env
    owner, headers_owner = create_user("OPERATOR")
    other, headers_other = create_user("OPERATOR")
    admin, headers_admin = create_user("ADMIN")

    w_active = insert_wallet(owner.id, public_address="0:" + ("44" * 32), chain_id=-239, is_active=True)
    w_unlinked = insert_wallet(owner.id, public_address="0:" + ("55" * 32), chain_id=-239, is_active=False)

    rpc_calls = {"count": 0}

    def _handler(req: httpx.Request) -> httpx.Response:
        rpc_calls["count"] += 1
        return httpx.Response(200, json={"ok": True, "result": "5000000000"})

    svc = TonWalletBalanceService(
        redis_client=redis_client,
        http_client=httpx.Client(transport=httpx.MockTransport(_handler)),
        settings=settings,
        cache_prefix=prefix,
    )
    app.dependency_overrides[get_balance_service] = lambda: svc
    client = TestClient(app)

    # Unlinked wallet -> 409 WALLET_UNLINKED, zero RPC calls
    r_unlinked = client.get(f"/api/v1/wallets/ton/{w_unlinked.id}/balance", headers=headers_owner)
    assert r_unlinked.status_code == 409
    assert r_unlinked.json()["detail"]["code"] == "WALLET_UNLINKED"
    assert rpc_calls["count"] == 0

    # Non-owned OPERATOR -> 404 WALLET_NOT_FOUND, zero RPC calls, audit logged
    r_other = client.get(f"/api/v1/wallets/ton/{w_active.id}/balance", headers=headers_other)
    assert r_other.status_code == 404
    assert r_other.json()["detail"]["code"] == "WALLET_NOT_FOUND"
    assert rpc_calls["count"] == 0
    unauth = db.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.actor_user_id == other.id,
            SecurityAuditLog.action == "UNAUTHORIZED_WALLET_ACCESS",
        )
    )
    assert unauth is not None

    # ADMIN -> 200 OK
    r_admin = client.get(f"/api/v1/wallets/ton/{w_active.id}/balance", headers=headers_admin)
    assert r_admin.status_code == 200
    assert r_admin.json()["balance_ton"] == "5.000000000"
    assert rpc_calls["count"] == 1


@pytest.mark.parametrize(
    ("raw_nanotons", "expected_ton", "expected_nanotons"),
    [
        ("0", "0.000000000", "0"),
        ("1", "0.000000001", "1"),
        ("123456789", "0.123456789", "123456789"),
        ("12500000000", "12.500000000", "12500000000"),
        ("5000000000", "5.000000000", "5000000000"),
        ("5000000000000000000", "5000000000.000000000", "5000000000000000000"),
    ],
)
def test_balance_fixed_nine_decimal_precision_via_http(
    balance_env,
    raw_nanotons: str,
    expected_ton: str,
    expected_nanotons: str,
) -> None:
    _, settings, redis_client, prefix, create_user, insert_wallet = balance_env
    user, headers = create_user("OPERATOR")
    wallet = insert_wallet(
        user.id,
        public_address="0:" + f"{uuid.uuid4().hex}{uuid.uuid4().hex}",
        chain_id=-239,
    )
    svc = TonWalletBalanceService(
        redis_client=redis_client,
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json={"ok": True, "result": raw_nanotons})
            )
        ),
        settings=settings,
        cache_prefix=prefix,
    )
    app.dependency_overrides[get_balance_service] = lambda: svc
    client = TestClient(app)

    r1 = client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers)
    assert r1.status_code == 200
    assert r1.json()["balance_ton"] == expected_ton
    assert r1.json()["balance_nanotons"] == expected_nanotons
    assert r1.json()["cached"] is False

    # Cached response must also preserve exact 9-decimal format and nanotons.
    r2 = client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers)
    assert r2.status_code == 200
    assert r2.json()["balance_ton"] == expected_ton
    assert r2.json()["balance_nanotons"] == expected_nanotons
    assert r2.json()["cached"] is True


def test_redis_client_pool_lifecycle_and_cleanup_on_errors(
    balance_env,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Task 4: Verify shared pool reuse, injected client non-closure, owned cleanup on errors, and lifespan close."""
    from unittest.mock import patch

    from app.core.redis import borrow_redis_client, close_redis_pools, get_redis_client, get_redis_pool
    from app.modules.wallets.ton_proof import TonProofChallengeService

    db, settings, injected_redis, prefix, create_user, insert_wallet = balance_env
    user, _ = create_user("OPERATOR")
    wallet = insert_wallet(user.id, public_address="0:" + ("77" * 32), chain_id=-239)

    # 1. Shared pool is reused across get_redis_client() calls and uses auto_close_connection_pool=False.
    close_redis_pools()
    p1 = get_redis_pool()
    p2 = get_redis_pool()
    assert p1 is p2
    c1 = get_redis_client()
    c2 = get_redis_client()
    assert c1.connection_pool is p1
    assert c2.connection_pool is p1
    assert c1.auto_close_connection_pool is False
    c1.close()
    c2.close()

    # 2. Injected client is NEVER closed by borrow_redis_client or services.
    close_calls = {"injected": 0, "owned": 0}

    class _SpyInjectedRedis:
        def get(self, *args, **kwargs):
            return None

        def set(self, *args, **kwargs):
            raise RedisConnectionError("write failed")

        def delete(self, *args, **kwargs):
            raise RedisConnectionError("delete failed")

        def close(self) -> None:
            close_calls["injected"] += 1

    injected = _SpyInjectedRedis()
    svc_injected = TonWalletBalanceService(
        redis_client=injected,  # type: ignore[arg-type]
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json={"ok": True, "result": "1000000000"})
            )
        ),
        settings=settings,
        cache_prefix=prefix,
    )
    dto = svc_injected.get_wallet_balance(db, actor_user=user, wallet_id=wallet.id)
    assert dto.balance_nanotons == "1000000000"
    assert close_calls["injected"] == 0

    # 3. Internally borrowed clients ARE closed deterministically, including exception paths.
    class _SpyOwnedClient:
        def __init__(self, fail_cmd: bool = False) -> None:
            self.fail_cmd = fail_cmd

        def get(self, *args, **kwargs):
            raise RedisConnectionError("owned get failed")

        def set(self, *args, **kwargs):
            if self.fail_cmd:
                raise RedisConnectionError("owned set failed")
            return True

        def delete(self, *args, **kwargs):
            raise RedisConnectionError("owned delete failed")

        def close(self) -> None:
            close_calls["owned"] += 1

    with patch("app.core.redis.get_redis_client", side_effect=lambda **kw: _SpyOwnedClient(fail_cmd=True)):
        svc_owned = TonWalletBalanceService(
            http_client=httpx.Client(
                transport=httpx.MockTransport(
                    lambda req: httpx.Response(200, json={"ok": True, "result": "2000000000"})
                )
            ),
            settings=settings,
            cache_prefix=prefix,
        )
        dto2 = svc_owned.get_wallet_balance(db, actor_user=user, wallet_id=wallet.id)
        assert dto2.balance_nanotons == "2000000000"
        assert close_calls["owned"] == 1

        ch_svc = TonProofChallengeService(key_prefix=prefix)
        ch_svc.revoke_challenge("dummy-nonce")
        assert close_calls["owned"] == 2
        with pytest.raises(Exception):
            ch_svc.issue_challenge(user_id=user.id, chain="-239")
        assert close_calls["owned"] == 3

    # 4. borrow_redis_client closes owned client even when body raises.
    with patch("app.core.redis.get_redis_client", side_effect=lambda **kw: _SpyOwnedClient()):
        with pytest.raises(RuntimeError):
            with borrow_redis_client():
                raise RuntimeError("boom")
        assert close_calls["owned"] == 4

    # 5. Repeated requests do not leak pools, and lifespan TestClient shutdown closes shared pools cleanly.
    for _ in range(5):
        client_rep = get_redis_client()
        assert client_rep.ping() is True
        client_rep.close()
    assert get_redis_pool() is p1

    with TestClient(app):
        assert get_redis_client().ping() is True
    # After lifespan exit, _REDIS_POOLS was disconnected and cleared.
    p_after = get_redis_pool()
    assert p_after is not p1
    close_redis_pools()


def test_http_balance_rpc_failures_redis_outage_fallback_and_recovery_lifecycle(
    balance_env,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Covers HTTP-level TC-API-18, TC-API-21, TC-API-22, TC-API-23, TC-API-24, TC-API-28."""
    from app.api.v1.ton_wallets import get_ton_wallet_rate_limiter
    from app.modules.wallets.rate_limit import (
        LimiterState,
        OperationPolicy,
        TonWalletRateLimiter,
        build_policies_from_settings,
    )

    db, settings, real_redis, prefix, create_user, insert_wallet = balance_env
    user, headers = create_user("OPERATOR")
    wallet = insert_wallet(user.id, public_address="0:" + ("88" * 32), chain_id=-239)
    client = TestClient(app)

    # 1. TC-API-18: HTTP GET /balance on RPC timeout, 5xx, and invalid payload -> 503 SERVICE_UNAVAILABLE.
    rl_healthy = TonWalletRateLimiter(
        redis_client=real_redis,
        settings=settings,
        key_prefix=prefix + "rl1",
        policies={"balance": OperationPolicy("balance", 60, 20, 2)},
    )
    app.dependency_overrides[get_ton_wallet_rate_limiter] = lambda: rl_healthy

    def _timeout_transport(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=req)

    def _set_balance_override(service_obj: TonWalletBalanceService) -> None:
        app.dependency_overrides[get_balance_service] = lambda: service_obj

    for transport in (
        httpx.MockTransport(_timeout_transport),
        httpx.MockTransport(lambda req: httpx.Response(502, text="bad gateway")),
        httpx.MockTransport(lambda req: httpx.Response(200, json={"ok": True, "result": "bad"})),
    ):
        svc_err = TonWalletBalanceService(
            redis_client=real_redis,
            http_client=httpx.Client(transport=transport),
            settings=settings,
            cache_prefix=prefix,
        )
        _set_balance_override(svc_err)
        r_err = client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers)
        assert r_err.status_code == 503
        assert r_err.json()["detail"]["code"] == "SERVICE_UNAVAILABLE"

    db.refresh(wallet)
    assert wallet.is_active is True

    # 2. TC-API-21, TC-API-22, TC-API-23, TC-API-24, TC-API-28:
    # Full HTTP HEALTHY (20/60s -> 429) -> UNAVAILABLE (4/60s -> 429) -> RECOVERY_GRACE -> HEALTHY (20/60s -> 429).
    clock_val = {"t": 100.0}

    class _ToggleOutageRedis:
        def __init__(self, real) -> None:
            self._real = real
            self.down = False
            self.set_calls_while_down = 0

        def get(self, *args, **kwargs):
            if self.down:
                raise RedisConnectionError("redis down")
            return self._real.get(*args, **kwargs)

        def set(self, *args, **kwargs):
            if self.down:
                self.set_calls_while_down += 1
                raise AssertionError("set must not be called when Redis is down")
            return self._real.set(*args, **kwargs)

        def eval(self, *args, **kwargs):
            if self.down:
                raise RedisConnectionError("redis down")
            return self._real.eval(*args, **kwargs)

        def ping(self):
            if self.down:
                raise RedisConnectionError("redis down")
            return self._real.ping()

    toggle_redis = _ToggleOutageRedis(real_redis)
    rl_prefix = prefix + "rl_life"
    lifecycle_limiter = TonWalletRateLimiter(
        redis_client=toggle_redis,  # type: ignore[arg-type]
        settings=settings,
        key_prefix=rl_prefix,
        monotonic_fn=lambda: clock_val["t"],
        policies=build_policies_from_settings(settings),  # balance: 20/60s Redis, 4/60s fallback
        probe_interval_seconds=5.0,
        grace_period_seconds=60.0,
    )
    app.dependency_overrides[get_ton_wallet_rate_limiter] = lambda: lifecycle_limiter

    rpc_state = {"fail": False}

    def _rpc_handler(req: httpx.Request) -> httpx.Response:
        if rpc_state["fail"]:
            raise httpx.ReadTimeout("rpc timeout", request=req)
        return httpx.Response(200, json={"ok": True, "result": "3000000000"})

    svc_life = TonWalletBalanceService(
        redis_client=toggle_redis,  # type: ignore[arg-type]
        http_client=httpx.Client(transport=httpx.MockTransport(_rpc_handler)),
        settings=settings,
        cache_prefix=prefix + "bal:",
    )
    app.dependency_overrides[get_balance_service] = lambda: svc_life

    # Phase A (HEALTHY): Exhaust actual 20/60s Redis primary quota over HTTP, then verify 21st -> 429 RATE_LIMITED.
    for _ in range(20):
        assert client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers).status_code == 200
    r_healthy_429 = client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers)
    assert r_healthy_429.status_code == 429
    assert r_healthy_429.json()["detail"]["code"] == "RATE_LIMITED"
    assert int(r_healthy_429.headers["retry-after"]) >= 1
    assert lifecycle_limiter.get_state_snapshot().state == LimiterState.HEALTHY

    # Phase B (UNAVAILABLE): Redis outage begins; clear cache key to exercise live RPC bypass & fallback 4/60s.
    real_redis.delete(f"{prefix}bal:{wallet.chain_id}:{wallet.public_address}")
    toggle_redis.down = True
    with caplog.at_level("WARNING"):
        # 1/4 local fallback: transitions HEALTHY -> UNAVAILABLE, bypasses cache (TC-API-21).
        r_out_ok = client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers)
        assert r_out_ok.status_code == 200
        assert r_out_ok.json()["cached"] is False
        assert r_out_ok.json()["balance_ton"] == "3.000000000"
        assert toggle_redis.set_calls_while_down == 0
        assert lifecycle_limiter.get_state_snapshot().state == LimiterState.UNAVAILABLE

        # 2/4 local fallback: TC-API-22 (Redis down + RPC timeout -> 503 SERVICE_UNAVAILABLE).
        rpc_state["fail"] = True
        r_out_503 = client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers)
        assert r_out_503.status_code == 503
        assert r_out_503.json()["detail"]["code"] == "SERVICE_UNAVAILABLE"

        # 3/4 & 4/4 local fallback with RPC healthy again.
        rpc_state["fail"] = False
        assert client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers).status_code == 200
        assert client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers).status_code == 200

        # TC-API-23: 5th request hits In-Process fallback 429 RATE_LIMITED despite Redis down.
        r_out_429 = client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers)
        assert r_out_429.status_code == 429
        assert r_out_429.json()["detail"]["code"] == "RATE_LIMITED"
        assert int(r_out_429.headers["retry-after"]) >= 1

    # TC-API-24: Operational warning emitted without sensitive wallet/RPC secrets.
    assert "Redis unavailable during TON balance lookup" in caplog.text
    assert wallet.public_key not in caplog.text
    assert wallet.state_init_hash not in caplog.text
    assert settings.jwt_secret_key not in caplog.text

    # Phase C (RECOVERY_GRACE): Restore Redis, advance past probe_interval (6s); Probe Leader enters RECOVERY_GRACE.
    toggle_redis.down = False
    real_redis.delete(f"{rl_prefix}:balance:{user.id}")
    clock_val["t"] += 6.0
    # Probe Leader request uses In-Process (still at 4/4 -> 429), while PING probe transitions to RECOVERY_GRACE.
    r_probe = client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers)
    assert r_probe.status_code == 429
    assert lifecycle_limiter.get_state_snapshot().state == LimiterState.RECOVERY_GRACE

    # Second request during RECOVERY_GRACE (before grace_until = 106 + 60 = 166): must remain in RECOVERY_GRACE
    # and stay blocked by local fallback (4/4) even though Redis has 0 entries!
    clock_val["t"] += 10.0
    r_grace_2 = client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers)
    assert r_grace_2.status_code == 429
    assert lifecycle_limiter.get_state_snapshot().state == LimiterState.RECOVERY_GRACE

    # Phase D (Return to HEALTHY): Advance clock past grace_until (166.0) -> verified Redis Lua exit to HEALTHY.
    clock_val["t"] += 55.0  # t = 171.0 > 166.0 (grace_until) and local 60s window expired
    r_rec_1 = client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers)
    assert r_rec_1.status_code == 200
    assert r_rec_1.json()["cached"] is False  # First call populates Redis cache again
    assert lifecycle_limiter.get_state_snapshot().state == LimiterState.HEALTHY

    r_rec_2 = client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers)
    assert r_rec_2.status_code == 200
    assert r_rec_2.json()["cached"] is True  # Redis cache hit after recovery

    # Exhaust remaining 18/20 Redis primary quota in recovered HEALTHY (proving fallback cap 4 no longer restricts!)
    for _ in range(18):
        assert client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers).status_code == 200
    r_rec_429 = client.get(f"/api/v1/wallets/ton/{wallet.id}/balance", headers=headers)
    assert r_rec_429.status_code == 429
    assert r_rec_429.json()["detail"]["code"] == "RATE_LIMITED"
    assert int(r_rec_429.headers["retry-after"]) >= 1

    db.refresh(wallet)
    assert wallet.is_active is True
