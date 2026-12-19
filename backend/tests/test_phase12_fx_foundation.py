"""Phase 12 FX Foundation test suite (P12-T8).

Covers:
- P12-T2: Frozen contracts, DTOs, backward-compatible convert_currency_amount (with expires_at/effective_from).
- P12-T3: FxProviderRegistry strict isolation (no cross-type/region/variant fallback) & real health telemetry.
- P12-T4: FxRateCache (DEC-12-03: 900s OFFICIAL / 60s MARKET, never overrides expires_at/freshness, Redis outage degradation).
- P12-T4/T5/T7: FxRateService + FastAPI /api/v1/fx/* endpoints + RBAC + AuditLog + DEC-12-01 (same-user approve allowed)
  + DEC-12-02 (currency_variant optional, never auto-inferred) + Immutability + Transaction links + Health Monitoring.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from typing import Any

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import CheckConstraint, BigInteger, ForeignKey, Index, Numeric, String, Text, UniqueConstraint, create_engine, event, select
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.modules.auth.dependencies import get_current_active_user
from app.modules.auth.models import SecurityAuditLog
from app.modules.pricing.fx import FxConversionError, FxRateQuote, convert_currency_amount
from app.modules.pricing.fx_cache import FxRateCache
from app.modules.pricing.fx_contracts import (
    FX_CACHE_TTL_SECONDS,
    MANUAL_AUDITED_PROVIDER_CODE,
    FxCurrencyVariant,
    FxLinkPurpose,
    FxProviderError,
    FxProviderStatus,
    FxRateRecord,
    FxRateRequest,
    FxRateType,
    FxRegion,
    FxRetryPolicy,
    FxSnapshotStatus,
    FxTransactionType,
)
from app.modules.pricing.fx_health import FxHealthMonitor
from app.modules.pricing.fx_registry import FxProviderRegistry
from app.modules.pricing.fx_service import FxRateService, FxServiceError, record_to_quote
from app.modules.pricing.models import FxRateSnapshot, FxTransactionLink
from app.modules.users.models import Role, User, UserRole


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(element: Any, compiler: Any, **kw: Any) -> str:
    """Allow BigInteger AUTOINCREMENT primary keys in SQLite test DBs."""
    return "INTEGER"


NOW = datetime(2026, 12, 19, 12, 0, 0, tzinfo=timezone.utc)


class _FakeRedis:
    """Minimal in-memory Redis stub for testing FxRateCache TTL & expiry invariants."""

    def __init__(self, *, fail_get: bool = False, fail_set: bool = False) -> None:
        self.store: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.fail_get = fail_get
        self.fail_set = fail_set

    def get(self, key: str) -> str | None:
        if self.fail_get:
            raise ConnectionError("Redis unavailable")
        return self.store.get(key)

    def setex(self, key: str, ttl: int, value: str) -> bool:
        if self.fail_set:
            raise ConnectionError("Redis unavailable")
        self.store[key] = value
        self.ttls[key] = ttl
        return True

    def delete(self, key: str) -> int:
        return 1 if self.store.pop(key, None) is not None else 0


class _StubProvider:
    def __init__(
        self,
        code: str,
        rate_type: FxRateType,
        *,
        region: FxRegion | None = None,
        currency_variant: FxCurrencyVariant | None = None,
        enabled: bool = True,
        pairs: frozenset[tuple[str, str]] = frozenset({("USD", "YER")}),
        rate: Decimal = Decimal("535.00"),
        expires_at: datetime | None = None,
        raise_exc: Exception | None = None,
    ) -> None:
        self.code = code
        self.rate_type = rate_type
        self.region = region
        self.currency_variant = currency_variant
        self.enabled = enabled
        self.supported_pairs = pairs
        self._rate = rate
        self._expires_at = expires_at
        self._raise_exc = raise_exc
        self.calls = 0

    def fetch_rate(self, request: FxRateRequest, *, timeout_seconds: float) -> FxRateRecord:
        self.calls += 1
        if self._raise_exc is not None:
            raise self._raise_exc
        base, quote = request.normalized_pair()
        return FxRateRecord(
            base_currency=base,
            quote_currency=quote,
            rate_value=self._rate,
            rate_type=self.rate_type,
            provider=self.code,
            region=self.region,
            currency_variant=self.currency_variant,
            quoted_at=NOW,
            fetched_at=NOW,
            effective_from=NOW - timedelta(minutes=1),
            expires_at=self._expires_at,
            status=FxSnapshotStatus.ACTIVE,
        )


def _make_sqlite_session_factory() -> tuple[Any, sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn: Any, _rec: Any) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    tables = [
        User.__table__,
        Role.__table__,
        UserRole.__table__,
        SecurityAuditLog.__table__,
        FxRateSnapshot.__table__,
        FxTransactionLink.__table__,
    ]
    Base.metadata.create_all(bind=engine, tables=tables)
    return engine, sessionmaker(bind=engine, autocommit=False, autoflush=False)


def _seed_user(db: Session, role_code: str, suffix: str) -> User:
    role = db.scalar(select(Role).where(Role.code == role_code))
    if role is None:
        role = Role(code=role_code, name=role_code)
        db.add(role)
        db.flush()
    user = User(
        email=f"fx_{role_code.lower()}_{suffix}@mrkt.local",
        username=f"fx_{role_code.lower()}_{suffix}",
        password_hash="argon2id$dummy$hash",
        is_active=True,
    )
    db.add(user)
    db.flush()
    db.add(UserRole(user_id=user.id, role_id=role.id))
    db.commit()
    db.refresh(user)
    # Eagerly access role_codes so FastAPI dependency checks work smoothly
    _ = user.role_codes
    return user


# --- Unit Tests: Contracts & Backward Compatibility (P12-T2) ---


def test_cache_ttl_constants_match_dec_12_03() -> None:
    assert FX_CACHE_TTL_SECONDS[FxRateType.OFFICIAL_RATE] == 900
    assert FX_CACHE_TTL_SECONDS[FxRateType.MARKET_RATE] == 60


def test_convert_currency_amount_fiat_and_expires_at() -> None:
    quote = FxRateQuote(
        base_currency="USD",
        quote_currency="YER",
        rate=Decimal("535.50"),
        source="manual_audited",
        observed_at=NOW,
        max_age_seconds=3600,
        rate_type=FxRateType.MARKET_RATE,
        region=FxRegion.SANA_A,
        effective_from=NOW - timedelta(minutes=10),
        expires_at=NOW + timedelta(minutes=10),
    )
    assert convert_currency_amount(
        Decimal("10"), from_currency="USD", to_currency="YER", fx_rate=quote, now=NOW
    ) == Decimal("5355.000000000")

    # Expired snapshot MUST fail even if within max_age_seconds
    expired = FxRateQuote(
        base_currency="USD",
        quote_currency="YER",
        rate=Decimal("535.50"),
        source="manual_audited",
        observed_at=NOW,
        max_age_seconds=3600,
        expires_at=NOW - timedelta(seconds=1),
    )
    with pytest.raises(FxConversionError) as exc_info:
        convert_currency_amount(
            Decimal("10"), from_currency="USD", to_currency="YER", fx_rate=expired, now=NOW
        )
    assert exc_info.value.code == "FX_RATE_STALE"


# --- Unit Tests: Registry Strict Isolation & Health (P12-T3) ---


def test_registry_never_healthy_before_fetch_and_strict_isolation() -> None:
    registry = FxProviderRegistry()
    sanaa_provider = _StubProvider(
        "sanaa_stub",
        FxRateType.MARKET_RATE,
        region=FxRegion.SANA_A,
        currency_variant=None,
    )
    official_provider = _StubProvider(
        "official_stub",
        FxRateType.OFFICIAL_RATE,
        region=None,
        currency_variant=None,
    )
    registry.register(sanaa_provider, priority=10)
    registry.register(official_provider, priority=10)

    # Providers are NOT HEALTHY merely by being registered
    health_map = {h.provider_code: h for h in registry.get_health()}
    assert health_map["sanaa_stub"].status == FxProviderStatus.UNAVAILABLE
    assert health_map["official_stub"].status == FxProviderStatus.UNAVAILABLE

    # Requesting ADEN must NEVER fall back to SANA_A or OFFICIAL_RATE
    with pytest.raises(FxProviderError) as exc:
        registry.fetch_rate(
            FxRateRequest(
                rate_type=FxRateType.MARKET_RATE,
                base_currency="USD",
                quote_currency="YER",
                region=FxRegion.ADEN,
            ),
            now=NOW,
        )
    assert exc.value.code == "FX_REGION_RATE_MISSING"
    assert sanaa_provider.calls == 0
    assert official_provider.calls == 0

    # Requesting OLD_NOTES must NEVER fall back to None variant
    with pytest.raises(FxProviderError) as exc2:
        registry.fetch_rate(
            FxRateRequest(
                rate_type=FxRateType.MARKET_RATE,
                base_currency="USD",
                quote_currency="YER",
                region=FxRegion.SANA_A,
                currency_variant=FxCurrencyVariant.OLD_NOTES,
            ),
            now=NOW,
        )
    assert exc2.value.code == "FX_VARIANT_RATE_MISSING"

    # Matching request succeeds and transitions provider to HEALTHY
    rec = registry.fetch_rate(
        FxRateRequest(
            rate_type=FxRateType.MARKET_RATE,
            base_currency="USD",
            quote_currency="YER",
            region=FxRegion.SANA_A,
        ),
        now=NOW,
    )
    assert rec.rate_value == Decimal("535.00")
    assert registry.get_health("sanaa_stub")[0].status == FxProviderStatus.HEALTHY


def test_registry_handles_timeout_and_stale_rate() -> None:
    registry = FxProviderRegistry()
    timeout_provider = _StubProvider(
        "timeout_p",
        FxRateType.OFFICIAL_RATE,
        raise_exc=TimeoutError("network timeout"),
    )
    registry.register(
        timeout_provider,
        retry_policy=FxRetryPolicy(timeout_seconds=1.0, max_retries=0),
    )
    with pytest.raises(FxProviderError) as exc:
        registry.fetch_rate(
            FxRateRequest(
                rate_type=FxRateType.OFFICIAL_RATE,
                base_currency="USD",
                quote_currency="YER",
            ),
            now=NOW,
        )
    assert exc.value.code == "FX_PROVIDER_TIMEOUT"
    h = registry.get_health("timeout_p")[0]
    assert h.status == FxProviderStatus.DEGRADED
    assert h.timeout_count == 1
    assert h.total_errors == 1


# --- Unit Tests: Cache TTL vs expires_at (DEC-12-03) ---


def test_cache_ttl_and_expiry_separation_and_outage_fallback() -> None:
    fake_redis = _FakeRedis()
    cache = FxRateCache(redis_client=fake_redis)

    official_req = FxRateRequest(
        rate_type=FxRateType.OFFICIAL_RATE,
        base_currency="USD",
        quote_currency="SAR",
    )
    official_rec = FxRateRecord(
        snapshot_id=1,
        base_currency="USD",
        quote_currency="SAR",
        rate_value=Decimal("3.75"),
        rate_type=FxRateType.OFFICIAL_RATE,
        provider="official_stub",
        quoted_at=NOW,
        fetched_at=NOW,
        effective_from=NOW - timedelta(minutes=5),
        expires_at=NOW + timedelta(hours=2),
        status=FxSnapshotStatus.ACTIVE,
    )
    assert cache.set(official_req, official_rec, now=NOW) is True
    assert fake_redis.ttls[official_req.cache_key()] == 900

    market_req = FxRateRequest(
        rate_type=FxRateType.MARKET_RATE,
        base_currency="USD",
        quote_currency="YER",
        region=FxRegion.SANA_A,
    )
    market_rec = FxRateRecord(
        snapshot_id=2,
        base_currency="USD",
        quote_currency="YER",
        rate_value=Decimal("535.00"),
        rate_type=FxRateType.MARKET_RATE,
        provider=MANUAL_AUDITED_PROVIDER_CODE,
        region=FxRegion.SANA_A,
        quoted_at=NOW,
        fetched_at=NOW,
        effective_from=NOW - timedelta(minutes=1),
        expires_at=NOW + timedelta(minutes=30),
        status=FxSnapshotStatus.ACTIVE,
    )
    assert cache.set(market_req, market_rec, now=NOW) is True
    assert fake_redis.ttls[market_req.cache_key()] == 60

    # Even if Redis still holds the entry, expired expires_at MUST NOT be served
    soon_expiring = FxRateRecord(
        snapshot_id=3,
        base_currency="USD",
        quote_currency="YER",
        rate_value=Decimal("536.00"),
        rate_type=FxRateType.MARKET_RATE,
        provider=MANUAL_AUDITED_PROVIDER_CODE,
        region=FxRegion.ADEN,
        quoted_at=NOW,
        fetched_at=NOW,
        effective_from=NOW - timedelta(minutes=1),
        expires_at=NOW + timedelta(seconds=10),
        status=FxSnapshotStatus.ACTIVE,
    )
    aden_req = FxRateRequest(
        rate_type=FxRateType.MARKET_RATE,
        base_currency="USD",
        quote_currency="YER",
        region=FxRegion.ADEN,
    )
    assert cache.set(aden_req, soon_expiring, now=NOW) is True
    assert fake_redis.ttls[aden_req.cache_key()] == 10
    assert cache.get(aden_req, now=NOW + timedelta(seconds=11)) is None

    # Redis outage degrades gracefully
    down_cache = FxRateCache(redis_client=_FakeRedis(fail_get=True, fail_set=True))
    assert down_cache.set(official_req, official_rec, now=NOW) is False
    assert down_cache.get(official_req, now=NOW) is None


# --- Full Service + API + RBAC + AuditLog + Immutability Tests ---


def test_fx_service_dec12_workflow_immutability_and_health() -> None:
    engine, SessionFactory = _make_sqlite_session_factory()
    fake_redis = _FakeRedis()
    service = FxRateService(cache=FxRateCache(redis_client=fake_redis))
    monitor = FxHealthMonitor()

    with SessionFactory() as db:
        admin = _seed_user(db, "ADMIN", "1")
        # Before any active snapshot, manual_audited is NOT HEALTHY
        health_before = {h.provider_code: h for h in monitor.get_providers_health(db, now=NOW)}
        assert health_before[MANUAL_AUDITED_PROVIDER_CODE].status == FxProviderStatus.UNAVAILABLE

        # 1. Submit YER MARKET_RATE without currency_variant (DEC-12-02: OPTIONAL, never auto-inferred)
        pending = service.submit_market_rate(
            db,
            actor=admin,
            base_currency="USD",
            quote_currency="YER",
            rate_value=Decimal("535.25"),
            region=FxRegion.SANA_A,
            currency_variant=None,
            source_reference="bulletin-2026-12-19",
            effective_from=NOW - timedelta(minutes=5),
            expires_at=NOW + timedelta(hours=1),
            now=NOW,
        )
        assert pending.status == FxSnapshotStatus.PENDING
        assert pending.currency_variant is None
        assert pending.snapshot_id is not None

        # 2. DEC-12-01 (Dual-Control = NO): same ADMIN user may approve own submission
        active = service.approve_market_rate(
            db,
            actor=admin,
            snapshot_id=pending.snapshot_id,
        )
        assert active.status == FxSnapshotStatus.ACTIVE
        assert active.created_by == admin.id
        assert active.approved_by == admin.id

        # Mandatory AuditLog entries exist for both submit & approve
        logs = list(
            db.scalars(
                select(SecurityAuditLog).order_by(SecurityAuditLog.id.asc())
            ).all()
        )
        assert [l.action for l in logs] == [
            "FX_MARKET_RATE_SUBMITTED",
            "FX_MARKET_RATE_APPROVED",
        ]
        approve_details = json.loads(logs[1].details_json)
        assert approve_details["same_actor_submit_and_approve"] is True

        # 3. Regional isolation: ADEN must return FX_REGION_RATE_MISSING
        with pytest.raises(FxServiceError) as exc_reg:
            service.get_active_rate(
                db,
                FxRateRequest(
                    rate_type=FxRateType.MARKET_RATE,
                    base_currency="USD",
                    quote_currency="YER",
                    region=FxRegion.ADEN,
                ),
                now=NOW,
            )
        assert exc_reg.value.code == "FX_REGION_RATE_MISSING"

        # 4. Variant isolation: requesting OLD_NOTES when only None exists MUST fail
        with pytest.raises(FxServiceError) as exc_var:
            service.get_active_rate(
                db,
                FxRateRequest(
                    rate_type=FxRateType.MARKET_RATE,
                    base_currency="USD",
                    quote_currency="YER",
                    region=FxRegion.SANA_A,
                    currency_variant=FxCurrencyVariant.OLD_NOTES,
                ),
                now=NOW,
            )
        assert exc_var.value.code == "FX_VARIANT_RATE_MISSING"

        # 5. Exact lookup succeeds and adapts cleanly to FxRateQuote
        found = service.get_active_rate(
            db,
            FxRateRequest(
                rate_type=FxRateType.MARKET_RATE,
                base_currency="USD",
                quote_currency="YER",
                region=FxRegion.SANA_A,
                currency_variant=None,
            ),
            now=NOW,
        )
        assert found.rate_value == Decimal("535.25")
        quote = record_to_quote(found)
        assert quote.snapshot_id == active.snapshot_id

        # Health now reflects HEALTHY for manual_audited
        health_after = {h.provider_code: h for h in monitor.get_providers_health(db, now=NOW)}
        assert health_after[MANUAL_AUDITED_PROVIDER_CODE].status == FxProviderStatus.HEALTHY

        # 6. Transaction link uniqueness & snapshot immutability
        link = service.link_snapshot_to_transaction(
            db,
            snapshot_id=active.snapshot_id,
            transaction_type=FxTransactionType.DRY_RUN,
            transaction_id=101,
            purpose=FxLinkPurpose.COMPARISON,
            now=NOW,
        )
        assert link.snapshot_id == active.snapshot_id

        with pytest.raises(FxServiceError) as exc_dup:
            service.link_snapshot_to_transaction(
                db,
                snapshot_id=active.snapshot_id,
                transaction_type=FxTransactionType.DRY_RUN,
                transaction_id=101,
                purpose=FxLinkPurpose.COMPARISON,
                now=NOW,
            )
        assert exc_dup.value.code == "FX_LINK_CONFLICT"

        with pytest.raises(FxServiceError) as exc_imm:
            service.ensure_snapshot_mutable(db, active.snapshot_id)
        assert exc_imm.value.code == "FX_SNAPSHOT_IMMUTABLE"

        # 7. Missing region for YER MARKET_RATE is rejected
        with pytest.raises(FxServiceError) as exc_missing_reg:
            service.submit_market_rate(
                db,
                actor=admin,
                base_currency="USD",
                quote_currency="YER",
                rate_value=Decimal("535.00"),
                region=None,
                currency_variant=None,
                source_reference="missing-region",
                effective_from=NOW,
                expires_at=NOW + timedelta(hours=1),
                now=NOW,
            )
        assert exc_missing_reg.value.code == "FX_REGION_REQUIRED"

    engine.dispose()


def test_fx_api_rbac_extra_forbid_and_lifecycle() -> None:
    engine, SessionFactory = _make_sqlite_session_factory()
    fake_redis = _FakeRedis()
    service = FxRateService(cache=FxRateCache(redis_client=fake_redis))

    with SessionFactory() as db:
        admin = _seed_user(db, "ADMIN", "api1")
        operator = _seed_user(db, "OPERATOR", "api2")
        analyst = _seed_user(db, "ANALYST", "api3")
        viewer = _seed_user(db, "VIEWER", "api4")

        active_user: dict[str, User] = {"u": operator}

        def _override_db() -> Any:
            with SessionFactory() as session:
                yield session

        def _override_user() -> User:
            return active_user["u"]

        def _override_service() -> FxRateService:
            return service

        from app.api.v1.fx import get_fx_rate_service

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_active_user] = _override_user
        app.dependency_overrides[get_fx_rate_service] = _override_service

        try:
            client = TestClient(app)
            payload = {
                "base_currency": "USD",
                "quote_currency": "YER",
                "rate_value": "540.00",
                "region": "ADEN",
                "source_reference": "aden-desk-1",
                "effective_from": (NOW - timedelta(minutes=5)).isoformat(),
                "expires_at": (NOW + timedelta(hours=2)).isoformat(),
            }

            # extra="forbid" rejects unknown field
            bad = client.post("/api/v1/fx/market-rates", json={**payload, "extra_field": 1})
            assert bad.status_code == 422

            # OPERATOR submits -> 201
            r_submit = client.post("/api/v1/fx/market-rates", json=payload)
            assert r_submit.status_code == 201
            snap_id = r_submit.json()["snapshot_id"]
            assert r_submit.json()["currency_variant"] is None

            # OPERATOR cannot approve -> 403
            r_op_approve = client.post(f"/api/v1/fx/market-rates/{snap_id}/approve")
            assert r_op_approve.status_code == 403

            # VIEWER cannot read -> 403
            active_user["u"] = viewer
            assert client.get("/api/v1/fx/snapshots").status_code == 403

            # ANALYST can read -> 200, cannot write -> 403
            active_user["u"] = analyst
            assert client.get("/api/v1/fx/snapshots").status_code == 200
            assert client.post("/api/v1/fx/market-rates", json=payload).status_code == 403

            # ADMIN approves -> 200
            active_user["u"] = admin
            r_approve = client.post(f"/api/v1/fx/market-rates/{snap_id}/approve")
            assert r_approve.status_code == 200
            assert r_approve.json()["status"] == "ACTIVE"
            assert r_approve.json()["cache_ttl_seconds"] == 60

            # ADMIN rejects a second pending snapshot -> 200
            r_submit2 = client.post(
                "/api/v1/fx/market-rates",
                json={**payload, "region": "SANA_A", "rate_value": "530.00"},
            )
            assert r_submit2.status_code == 201
            snap_id2 = r_submit2.json()["snapshot_id"]
            r_reject = client.post(
                f"/api/v1/fx/market-rates/{snap_id2}/reject",
                json={"reason": "Unverified quote"},
            )
            assert r_reject.status_code == 200
            assert r_reject.json()["status"] == "REJECTED"

            # Health endpoint works
            r_health = client.get("/api/v1/fx/providers/health")
            assert r_health.status_code == 200
            assert len(r_health.json()["items"]) >= 1
        finally:
            app.dependency_overrides.clear()

    engine.dispose()
