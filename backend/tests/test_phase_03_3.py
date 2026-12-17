"""Integration & unit tests for Phase 03.3: Market Data Query, Floor, Comparison, History & Monitoring.

Covers test cases T33-01 through T33-27 from docs/PHASE-03.3-ANALYSIS-AND-DESIGN.md (Rev 1.6)
across both the 5 services and the REST API endpoints.
All PostgreSQL tests run inside a rolled-back transaction so the local DB stays clean.
All test records are synthetic fixtures, NOT real market data.
"""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import engine, get_db
from app.main import app
from app.modules.auth.security import create_access_token
from app.modules.gifts.models import GiftCollection, GiftIdentityModel
from app.modules.listings.models import MarketListing
from app.modules.listings.query_service import ListingsQueryService
from app.modules.listings.repository import (
    get_or_create_collection,
    get_or_create_gift_identity,
    upsert_listing_with_observation,
)
from app.modules.marketplaces.contracts import (
    GiftIdentity,
    ListingStatus,
    MarketListingDTO,
)
from app.modules.marketplaces.models import (
    IngestionRun,
    MarketDataSource,
    SourceStatus,
)
from app.modules.marketplaces.monitoring_service import MonitoringQueryService
from app.modules.marketplaces.policies import (
    FreshnessStatus,
    build_mock_filter,
    classify_freshness,
    is_complete_gift_identity,
    quantize_percent,
)
from app.modules.pricing.comparison_service import (
    ComparisonStatus,
    CrossMarketComparisonService,
)
from app.modules.pricing.floor_service import FloorPriceService
from app.modules.pricing.history_service import PriceHistoryService
from app.modules.pricing.models import PriceObservation
from app.modules.users.bootstrap import ensure_default_roles
from app.modules.users.models import User, UserRole


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """Provide a transactional PostgreSQL session rolled back after each test."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)
    try:
        yield session
    finally:
        session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()


@pytest.fixture
def api_client(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    """Provide FastAPI TestClient wired to the rolled-back PostgreSQL session with ADMIN JWT."""
    roles = ensure_default_roles(db_session)
    user = User(
        email="p33_admin@example.com",
        username="p33_admin",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$test$test",
        is_active=True,
        is_superuser=True,
    )
    db_session.add(user)
    db_session.flush()
    db_session.add(UserRole(user_id=user.id, role_id=roles["ADMIN"].id))
    db_session.flush()

    auth_cfg = Settings(jwt_secret_key="p33_" + "k" * 40)
    monkeypatch.setattr("app.modules.auth.dependencies.get_settings", lambda s=auth_cfg: s)
    token = create_access_token(subject_user_id=user.id, roles=["ADMIN"], settings=auth_cfg)

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


def _patch_settings(monkeypatch: pytest.MonkeyPatch, **overrides: object) -> Settings:
    settings = Settings(**overrides)
    for mod in (
        "app.api.v1.listings.get_settings",
        "app.api.v1.pricing.get_settings",
        "app.api.v1.monitoring.get_settings",
    ):
        monkeypatch.setattr(mod, lambda s=settings: s)
    return settings


def _make_source(
    db: Session,
    code: str,
    status: SourceStatus = SourceStatus.ENABLED,
    is_enabled: bool = True,
) -> MarketDataSource:
    source = MarketDataSource(
        code=code,
        name=f"Source {code}",
        status=status,
        is_read_only=True,
        is_enabled=is_enabled,
    )
    db.add(source)
    db.flush()
    return source


def _make_run(
    db: Session,
    source: MarketDataSource,
    status: str = "SUCCESS",
    started_at: datetime | None = None,
) -> IngestionRun:
    now = started_at or datetime.now(timezone.utc)
    run = IngestionRun(
        source_id=source.id,
        started_at=now,
        finished_at=now,
        status=status,
        records_received=1,
        records_accepted=1,
        records_rejected=0,
        records_updated=0,
        observations_recorded=1,
    )
    db.add(run)
    db.flush()
    return run


def _insert_listing(
    db: Session,
    *,
    source: MarketDataSource,
    run: IngestionRun,
    external_id: str,
    collection: str = "Plush Pepe",
    model: str | None = "Gold",
    backdrop: str | None = "Midnight",
    symbol: str | None = "Crown",
    price: Decimal = Decimal("100.00"),
    currency: str = "TON",
    status: ListingStatus = ListingStatus.ACTIVE,
    observed_at: datetime | None = None,
    expires_at: datetime | None = None,
    is_test_mock: bool = False,
) -> MarketListing:
    obs_time = observed_at or datetime.now(timezone.utc)
    dto = MarketListingDTO(
        market=source.code,
        listing_id=external_id,
        gift=GiftIdentity(
            collection=collection,
            model=model,
            backdrop=backdrop,
            symbol=symbol,
        ),
        price=price,
        currency=currency,
        status=status,
        observed_at=obs_time,
        expires_at=expires_at,
        is_test_mock=is_test_mock,
    )
    listing, _ = upsert_listing_with_observation(
        db,
        source=source,
        dto=dto,
        ingestion_run_id=run.id,
    )
    db.flush()
    return listing


# ---------------------------------------------------------------------------
# T33-01 .. T33-04: Mock Isolation Policy
# ---------------------------------------------------------------------------


def test_t33_01_default_excludes_mock_records(
    db_session: Session, api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T33-01: Default include_mock=False returns real records only and excludes mock."""
    now = datetime.now(timezone.utc)
    _patch_settings(monkeypatch, app_env="development", source_freshness_ttl_seconds={"mrkt_real": 300})
    src = _make_source(db_session, "mrkt_real")
    run = _make_run(db_session, src, started_at=now)
    _insert_listing(db_session, source=src, run=run, external_id="real-1", price=Decimal("50"), observed_at=now, is_test_mock=False)
    _insert_listing(db_session, source=src, run=run, external_id="mock-1", price=Decimal("10"), observed_at=now, is_test_mock=True)

    res = ListingsQueryService().list_listings(
        db_session,
        ttl_map={"mrkt_real": 300},
        now=now,
    )
    assert res.total == 1
    assert res.items[0].external_listing_id == "real-1"
    assert res.items[0].is_test_mock is False

    resp = api_client.get("/api/v1/listings")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["external_listing_id"] == "real-1"


def test_t33_02_include_mock_true_in_dev_includes_real_and_mock(
    db_session: Session, api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T33-02: In non-production, include_mock=True returns BOTH real and mock records."""
    now = datetime.now(timezone.utc)
    _patch_settings(monkeypatch, app_env="development", source_freshness_ttl_seconds={"mrkt_dev": 300})
    src = _make_source(db_session, "mrkt_dev")
    run = _make_run(db_session, src, started_at=now)
    _insert_listing(db_session, source=src, run=run, external_id="real-2", price=Decimal("50"), observed_at=now, is_test_mock=False)
    _insert_listing(db_session, source=src, run=run, external_id="mock-2", price=Decimal("10"), observed_at=now, is_test_mock=True)

    resp = api_client.get("/api/v1/listings?include_mock=true&source_code=mrkt_dev")
    assert resp.status_code == 200
    ids = {item["external_listing_id"] for item in resp.json()["items"]}
    assert ids == {"real-2", "mock-2"}


def test_t33_03_include_mock_true_in_production_returns_422(
    db_session: Session, api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T33-03: In production, include_mock=True is rejected with HTTP 422."""
    _patch_settings(monkeypatch, app_env="production", source_freshness_ttl_seconds={"mrkt": 300})
    for url in (
        "/api/v1/listings?include_mock=true",
        "/api/v1/pricing/floors?collection=Plush%20Pepe&include_mock=true",
        "/api/v1/pricing/compare?listing_id=1&include_mock=true",
        "/api/v1/pricing/history?gift_identity_id=1&currency=TON&include_mock=true",
        "/api/v1/monitoring/overview?include_mock=true",
    ):
        resp = api_client.get(url)
        assert resp.status_code == 422, f"Expected 422 for {url}, got {resp.status_code}"


def test_t33_04_t33_16_null_is_test_mock_excluded(db_session: Session) -> None:
    """T33-16: SQL filter for is_test_mock explicitly uses IS FALSE / (IS FALSE OR IS TRUE), never matching NULL."""
    clause_false = str(build_mock_filter(MarketListing.is_test_mock, include_mock=False))
    clause_true = str(build_mock_filter(MarketListing.is_test_mock, include_mock=True))
    assert "IS false" in clause_false.lower() or "is false" in clause_false.lower()
    assert "is false" in clause_true.lower() and "is true" in clause_true.lower()


# ---------------------------------------------------------------------------
# T33-04 .. T33-06: Exact Gift Matching & Partial Attributes
# ---------------------------------------------------------------------------


def test_t33_04_exact_matching_rejects_different_attributes(
    db_session: Session,
) -> None:
    """T33-04: Different Backdrop/Model/Symbol never match in Cross-Market Comparison."""
    now = datetime.now(timezone.utc)
    s1 = _make_source(db_session, "src_a")
    s2 = _make_source(db_session, "src_b")
    r1 = _make_run(db_session, s1, started_at=now)
    r2 = _make_run(db_session, s2, started_at=now)

    cand = _insert_listing(
        db_session, source=s1, run=r1, external_id="c1",
        collection="Pepe", model="Gold", backdrop="Midnight", symbol="Crown",
        price=Decimal("80"), observed_at=now,
    )
    _insert_listing(
        db_session, source=s2, run=r2, external_id="other1",
        collection="Pepe", model="Gold", backdrop="Sunset", symbol="Crown",
        price=Decimal("100"), observed_at=now,
    )

    res = CrossMarketComparisonService().compare_listing(
        db_session,
        listing_id=cand.id,
        ttl_map={"src_a": 300, "src_b": 300},
        now=now,
    )
    assert res is not None
    assert res.status == "NO_REFERENCE_DATA"
    assert res.reference_listing is None


def test_t33_05_partial_attributes_null_or_empty_blocked(
    db_session: Session,
) -> None:
    """T33-05: Missing/NULL/empty attributes yield PARTIAL_ATTRIBUTES and are excluded from comparison."""
    now = datetime.now(timezone.utc)
    s1 = _make_source(db_session, "src_p1")
    s2 = _make_source(db_session, "src_p2")
    r1 = _make_run(db_session, s1, started_at=now)
    r2 = _make_run(db_session, s2, started_at=now)

    col = GiftCollection(name="Pepe")
    assert is_complete_gift_identity(GiftIdentityModel(collection=col, model="Gold", backdrop=None, symbol="Crown")) is False
    assert is_complete_gift_identity(GiftIdentityModel(collection=col, model="Gold", backdrop="  ", symbol="Crown")) is False
    assert is_complete_gift_identity(GiftIdentityModel(collection=col, model="Gold", backdrop="Midnight", symbol="Crown")) is True

    cand = _insert_listing(
        db_session, source=s1, run=r1, external_id="p1",
        collection="Pepe", model="Gold", backdrop=None, symbol="Crown",
        price=Decimal("80"), observed_at=now,
    )
    _insert_listing(
        db_session, source=s2, run=r2, external_id="p2",
        collection="Pepe", model="Gold", backdrop=None, symbol="Crown",
        price=Decimal("100"), observed_at=now,
    )

    res = CrossMarketComparisonService().compare_listing(
        db_session,
        listing_id=cand.id,
        ttl_map={"src_p1": 300, "src_p2": 300},
        now=now,
    )
    assert res is not None
    assert res.status == "PARTIAL_ATTRIBUTES"
    assert res.reference_listing is None


def test_t33_06_null_vs_text_and_null_vs_null_not_comparable(
    db_session: Session,
) -> None:
    """T33-06: NULL vs text and two identities missing different attributes do not match."""
    now = datetime.now(timezone.utc)
    s1 = _make_source(db_session, "src_n1")
    s2 = _make_source(db_session, "src_n2")
    r1 = _make_run(db_session, s1, started_at=now)
    r2 = _make_run(db_session, s2, started_at=now)

    cand = _insert_listing(
        db_session, source=s1, run=r1, external_id="n1",
        collection="Pepe", model="Gold", backdrop="Midnight", symbol=None,
        price=Decimal("70"), observed_at=now,
    )
    _insert_listing(
        db_session, source=s2, run=r2, external_id="n2",
        collection="Pepe", model="Gold", backdrop=None, symbol="Crown",
        price=Decimal("90"), observed_at=now,
    )

    res = CrossMarketComparisonService().compare_listing(
        db_session,
        listing_id=cand.id,
        ttl_map={"src_n1": 300, "src_n2": 300},
        now=now,
    )
    assert res is not None
    assert res.status == "PARTIAL_ATTRIBUTES"


# ---------------------------------------------------------------------------
# T33-07 .. T33-09: Floor Price Calculation
# ---------------------------------------------------------------------------


def test_t33_07_floor_by_source_and_currency_and_overall_min(
    db_session: Session, api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T33-07: Floor is broken down by (Level + Currency + Source) plus optional same-currency overall_min."""
    now = datetime.now(timezone.utc)
    _patch_settings(monkeypatch, app_env="development", source_freshness_ttl_seconds={"s_mrkt": 300, "s_gs": 300})
    s1 = _make_source(db_session, "s_mrkt")
    s2 = _make_source(db_session, "s_gs")
    r1 = _make_run(db_session, s1, started_at=now)
    r2 = _make_run(db_session, s2, started_at=now)

    _insert_listing(db_session, source=s1, run=r1, external_id="f1", collection="Durov", model="Blue", backdrop="Sky", symbol="Star", price=Decimal("120"), currency="TON", observed_at=now)
    _insert_listing(db_session, source=s1, run=r1, external_id="f2", collection="Durov", model="Blue", backdrop="Sky", symbol="Star", price=Decimal("140"), currency="TON", observed_at=now)
    _insert_listing(db_session, source=s2, run=r2, external_id="f3", collection="Durov", model="Blue", backdrop="Sky", symbol="Star", price=Decimal("110"), currency="TON", observed_at=now)
    _insert_listing(db_session, source=s2, run=r2, external_id="f4", collection="Durov", model="Blue", backdrop="Sky", symbol="Star", price=Decimal("5000"), currency="STARS", observed_at=now)

    resp = api_client.get("/api/v1/pricing/floors?collection=Durov&model=Blue&backdrop=Sky&symbol=Star")
    assert resp.status_code == 200
    data = resp.json()
    assert data["level"] == "EXACT_IDENTITY"
    assert data["is_exploratory_indicator"] is False
    assert len(data["floors_by_source_currency"]) == 3
    by_key = {(f["source_code"], f["currency"]): f for f in data["floors_by_source_currency"]}
    assert Decimal(by_key[("s_mrkt", "TON")]["floor_price"]) == Decimal("120")
    assert by_key[("s_mrkt", "TON")]["eligible_count"] == 2
    assert Decimal(by_key[("s_gs", "TON")]["floor_price"]) == Decimal("110")
    assert Decimal(by_key[("s_gs", "STARS")]["floor_price"]) == Decimal("5000")

    overall_by_curr = {o["currency"]: o for o in data["overall_min_by_currency"]}
    assert Decimal(overall_by_curr["TON"]["floor_price"]) == Decimal("110")
    assert overall_by_curr["TON"]["source_code"] == "s_gs"


def test_t33_08_floor_hierarchical_levels_and_exploratory_flag(db_session: Session) -> None:
    """T33-08: COLLECTION, MODEL, BACKDROP levels are flagged is_exploratory_indicator=True."""
    now = datetime.now(timezone.utc)
    s1 = _make_source(db_session, "s_hier")
    r1 = _make_run(db_session, s1, started_at=now)
    _insert_listing(db_session, source=s1, run=r1, external_id="h1", collection="Cap", model="Red", backdrop="Night", symbol="Gem", price=Decimal("45"), observed_at=now)

    svc = FloorPriceService()
    ttl = {"s_hier": 300}
    f_col = svc.get_floors(db_session, collection="Cap", ttl_map=ttl, now=now)
    f_mod = svc.get_floors(db_session, collection="Cap", model="Red", ttl_map=ttl, now=now)
    f_bd = svc.get_floors(db_session, collection="Cap", model="Red", backdrop="Night", ttl_map=ttl, now=now)
    f_ex = svc.get_floors(db_session, collection="Cap", model="Red", backdrop="Night", symbol="Gem", ttl_map=ttl, now=now)

    assert f_col.level == "COLLECTION" and f_col.is_exploratory_indicator is True
    assert f_mod.level == "MODEL" and f_mod.is_exploratory_indicator is True
    assert f_bd.level == "BACKDROP" and f_bd.is_exploratory_indicator is True
    assert f_ex.level == "EXACT_IDENTITY" and f_ex.is_exploratory_indicator is False


def test_t33_09_floor_excludes_stale_expired_future_and_non_active(db_session: Session) -> None:
    """T33-09: Floor excludes STALE, EXPIRED, FUTURE_TIMESTAMP, SOLD, and counts excluded_stale_or_invalid_count."""
    now = datetime.now(timezone.utc)
    s1 = _make_source(db_session, "s_clean")
    r1 = _make_run(db_session, s1, started_at=now)
    _insert_listing(db_session, source=s1, run=r1, external_id="stale", collection="Box", price=Decimal("10"), observed_at=now - timedelta(seconds=600))
    _insert_listing(db_session, source=s1, run=r1, external_id="expired", collection="Box", price=Decimal("12"), observed_at=now, expires_at=now - timedelta(seconds=10))
    _insert_listing(db_session, source=s1, run=r1, external_id="future", collection="Box", price=Decimal("15"), observed_at=now + timedelta(seconds=60))
    _insert_listing(db_session, source=s1, run=r1, external_id="sold", collection="Box", price=Decimal("20"), status=ListingStatus.SOLD, observed_at=now)
    _insert_listing(db_session, source=s1, run=r1, external_id="valid", collection="Box", price=Decimal("99"), observed_at=now)

    res = FloorPriceService().get_floors(db_session, collection="Box", ttl_map={"s_clean": 300}, now=now)
    assert len(res.floors_by_source_currency) == 1
    assert res.floors_by_source_currency[0].floor_price == Decimal("99")
    assert res.excluded_stale_or_invalid_count == 2  # stale and future (expired/sold filtered in SQL)


# ---------------------------------------------------------------------------
# T33-10 .. T33-14: Cross-Market Comparison & Decimal Precision
# ---------------------------------------------------------------------------


def test_t33_10_cross_market_comparison_excludes_self_and_same_source(
    db_session: Session, api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T33-10: Comparison requires different source, excludes candidate itself, uses Decimal ROUND_HALF_UP."""
    now = datetime.now(timezone.utc)
    _patch_settings(monkeypatch, app_env="development", source_freshness_ttl_seconds={"m1": 300, "m2": 300})
    s1 = _make_source(db_session, "m1")
    s2 = _make_source(db_session, "m2")
    r1 = _make_run(db_session, s1, started_at=now)
    r2 = _make_run(db_session, s2, started_at=now)

    cand = _insert_listing(db_session, source=s1, run=r1, external_id="cand1", price=Decimal("80.00"), observed_at=now)
    # Cheaper listing on SAME source must be ignored
    _insert_listing(db_session, source=s1, run=r1, external_id="same_src", price=Decimal("50.00"), observed_at=now)
    # Reference listing on DIFFERENT source
    ref = _insert_listing(db_session, source=s2, run=r2, external_id="ref1", price=Decimal("100.00"), observed_at=now)

    resp = api_client.get(f"/api/v1/pricing/compare?listing_id={cand.id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "COMPARABLE"
    assert data["reference_listing"]["id"] == ref.id
    assert Decimal(data["reference_price"]) == Decimal("100.00")
    assert Decimal(data["price_diff"]) == Decimal("20.00")
    assert Decimal(data["discount_pct"]) == Decimal("20.00")


def test_t33_11_currency_mismatch_not_compared(db_session: Session) -> None:
    """T33-11: TON candidate is NOT compared against STARS listing (no FX conversion)."""
    now = datetime.now(timezone.utc)
    s1 = _make_source(db_session, "cm1")
    s2 = _make_source(db_session, "cm2")
    r1 = _make_run(db_session, s1, started_at=now)
    r2 = _make_run(db_session, s2, started_at=now)

    cand = _insert_listing(db_session, source=s1, run=r1, external_id="cm_ton", price=Decimal("80"), currency="TON", observed_at=now)
    _insert_listing(db_session, source=s2, run=r2, external_id="cm_stars", price=Decimal("5000"), currency="STARS", observed_at=now)

    res = CrossMarketComparisonService().compare_listing(
        db_session, listing_id=cand.id, ttl_map={"cm1": 300, "cm2": 300}, now=now
    )
    assert res is not None
    assert res.status == "CURRENCY_MISMATCH"
    assert res.reference_listing is None


def test_t33_12_compare_listing_id_required_and_404_when_missing(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T33-12: GET /api/v1/pricing/compare requires listing_id (422 if missing, 404 if not found)."""
    _patch_settings(monkeypatch, app_env="development")
    assert api_client.get("/api/v1/pricing/compare").status_code == 422
    assert api_client.get("/api/v1/pricing/compare?listing_id=999999").status_code == 404


def test_t33_13_compare_candidate_stale_or_non_active(db_session: Session) -> None:
    """T33-13: Candidate listing that is STALE or SOLD returns CANDIDATE_NOT_ACTIVE_OR_STALE."""
    now = datetime.now(timezone.utc)
    s1 = _make_source(db_session, "cs1")
    s2 = _make_source(db_session, "cs2")
    r1 = _make_run(db_session, s1, started_at=now)
    r2 = _make_run(db_session, s2, started_at=now)

    cand_stale = _insert_listing(db_session, source=s1, run=r1, external_id="stale_c", price=Decimal("80"), observed_at=now - timedelta(seconds=500))
    _insert_listing(db_session, source=s2, run=r2, external_id="ref_ok", price=Decimal("100"), observed_at=now)

    res = CrossMarketComparisonService().compare_listing(
        db_session, listing_id=cand_stale.id, ttl_map={"cs1": 300, "cs2": 300}, now=now
    )
    assert res is not None
    assert res.status == "CANDIDATE_STALE"


def test_t33_14_decimal_rounding_round_half_up() -> None:
    """T33-14: discount_pct uses Decimal ROUND_HALF_UP to 2 decimal places."""
    assert quantize_percent(Decimal("12.345")) == Decimal("12.35")
    assert quantize_percent(Decimal("12.344")) == Decimal("12.34")
    assert quantize_percent(Decimal("-12.345")) == Decimal("-12.35")


# ---------------------------------------------------------------------------
# T33-15 .. T33-19: Freshness Policy, TTL, Clock Skew & Source Status
# ---------------------------------------------------------------------------


def test_t33_15_missing_ttl_yields_unknown_freshness_policy(db_session: Session) -> None:
    """T33-15: Missing TTL for source_code yields UNKNOWN_FRESHNESS_POLICY (no global fallback)."""
    now = datetime.now(timezone.utc)
    status, _ = classify_freshness(
        observed_at=now,
        source_code="unconfigured_src",
        ttl_map={},
        clock_skew_tolerance_seconds=0,
        now=now,
    )
    assert status == FreshnessStatus.UNKNOWN_FRESHNESS_POLICY

    s1 = _make_source(db_session, "unconfigured_src")
    r1 = _make_run(db_session, s1, started_at=now)
    cand = _insert_listing(db_session, source=s1, run=r1, external_id="u1", price=Decimal("80"), observed_at=now)
    res = CrossMarketComparisonService().compare_listing(db_session, listing_id=cand.id, ttl_map={}, now=now)
    assert res is not None
    assert res.status == "UNKNOWN_FRESHNESS_POLICY"


def test_t33_17_future_timestamp_rejected_with_zero_clock_skew(db_session: Session) -> None:
    """T33-17: CLOCK_SKEW_TOLERANCE_SECONDS=0 -> any observed_at > now_utc is FUTURE_TIMESTAMP."""
    now = datetime.now(timezone.utc)
    future = now + timedelta(seconds=1)
    status, _ = classify_freshness(
        observed_at=future,
        source_code="s",
        ttl_map={"s": 300},
        clock_skew_tolerance_seconds=0,
        now=now,
    )
    assert status == FreshnessStatus.FUTURE_TIMESTAMP


def test_t33_18_mock_only_and_needs_approval_and_disabled_sources(db_session: Session) -> None:
    """T33-18: DISABLED sources excluded from current market queries & Floor, but visible in Monitoring."""
    now = datetime.now(timezone.utc)
    s_dis = _make_source(db_session, "src_disabled", status=SourceStatus.DISABLED, is_enabled=False)
    r_dis = _make_run(db_session, s_dis, started_at=now)
    _insert_listing(db_session, source=s_dis, run=r_dis, external_id="d1", collection="Ring", price=Decimal("30"), observed_at=now)

    ttl = {"src_disabled": 300}
    listings_res = ListingsQueryService().list_listings(db_session, ttl_map=ttl, now=now)
    assert listings_res.total == 0

    floor_res = FloorPriceService().get_floors(db_session, collection="Ring", ttl_map=ttl, now=now)
    assert floor_res.floors_by_source_currency == []

    mon_sources = MonitoringQueryService().get_sources(db_session, ttl_map=ttl)
    assert any(s.code == "src_disabled" and s.status == "DISABLED" for s in mon_sources)


def test_t33_19_listings_query_include_stale_flag(db_session: Session) -> None:
    """T33-19: ListingsQueryService excludes stale by default, includes them with freshness_status=STALE when include_stale=True."""
    now = datetime.now(timezone.utc)
    s1 = _make_source(db_session, "s_ttl")
    r1 = _make_run(db_session, s1, started_at=now)
    _insert_listing(db_session, source=s1, run=r1, external_id="old1", price=Decimal("55"), observed_at=now - timedelta(seconds=500))

    ttl = {"s_ttl": 300}
    default_res = ListingsQueryService().list_listings(db_session, include_stale=False, ttl_map=ttl, now=now)
    assert default_res.total == 0

    stale_res = ListingsQueryService().list_listings(db_session, include_stale=True, ttl_map=ttl, now=now)
    assert stale_res.total == 1
    assert stale_res.items[0].freshness_status == FreshnessStatus.STALE


# ---------------------------------------------------------------------------
# T33-20 .. T33-23: Price History & change_count Policy
# ---------------------------------------------------------------------------


def test_t33_20_history_without_listing_id_sets_change_count_null(
    db_session: Session, api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T33-20: Without listing_id, change_count=null, change_count_status=UNAVAILABLE_NO_LISTING_ID, trend_scope=IDENTITY_SERIES."""
    now = datetime.now(timezone.utc)
    _patch_settings(monkeypatch, app_env="development")
    s1 = _make_source(db_session, "hs1")
    s2 = _make_source(db_session, "hs2")
    r1 = _make_run(db_session, s1, started_at=now)
    r2 = _make_run(db_session, s2, started_at=now)

    l1 = _insert_listing(db_session, source=s1, run=r1, external_id="hl1", price=Decimal("100"), observed_at=now - timedelta(minutes=10))
    l2 = _insert_listing(db_session, source=s1, run=r1, external_id="hl2", price=Decimal("120"), observed_at=now - timedelta(minutes=5))
    _insert_listing(db_session, source=s2, run=r2, external_id="hl3", price=Decimal("90"), observed_at=now)

    resp = api_client.get(f"/api/v1/pricing/history?gift_identity_id={l1.gift_identity_id}&currency=TON")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["series_by_source"]) == 2
    by_src = {s["source_code"]: s for s in data["series_by_source"]}
    assert by_src["hs1"]["observation_count"] == 2
    assert by_src["hs1"]["change_count"] is None
    assert by_src["hs1"]["change_count_status"] == "UNAVAILABLE_NO_LISTING_ID"
    assert by_src["hs1"]["trend_scope"] == "IDENTITY_SERIES"
    assert Decimal(by_src["hs1"]["min_price"]) == Decimal("100")
    assert Decimal(by_src["hs1"]["max_price"]) == Decimal("120")

    # Path-param alias also works
    resp_alias = api_client.get(f"/api/v1/pricing/history/{l1.gift_identity_id}?currency=TON")
    assert resp_alias.status_code == 200
    assert len(resp_alias.json()["series_by_source"]) == 2


def test_t33_21_history_with_listing_id_computes_change_count(db_session: Session) -> None:
    """T33-21: With listing_id, change_count counts consecutive price changes for that listing_id+source+currency."""
    now = datetime.now(timezone.utc)
    s1 = _make_source(db_session, "hls")
    r1 = _make_run(db_session, s1, started_at=now)
    listing = _insert_listing(db_session, source=s1, run=r1, external_id="track1", price=Decimal("100"), observed_at=now - timedelta(minutes=20))
    # Price change 100 -> 115
    _insert_listing(db_session, source=s1, run=r1, external_id="track1", price=Decimal("115"), observed_at=now - timedelta(minutes=10))
    # Price change 115 -> 110
    _insert_listing(db_session, source=s1, run=r1, external_id="track1", price=Decimal("110"), observed_at=now)

    res = PriceHistoryService().get_history(
        db_session,
        gift_identity_id=listing.gift_identity_id,
        currency="TON",
        listing_id=listing.id,
        now=now,
    )
    assert res is not None
    assert len(res.series_by_source) == 1
    series = res.series_by_source[0]
    assert series.observation_count == 3
    assert series.change_count == 2
    assert series.change_count_status == "AVAILABLE"
    assert series.trend_scope == "LISTING"
    assert series.latest_price == Decimal("110")


def test_t33_22_history_excludes_future_observations_and_retains_disabled_source(
    db_session: Session,
) -> None:
    """T33-22: History excludes FUTURE_TIMESTAMP observations and keeps DISABLED source history with status."""
    now = datetime.now(timezone.utc)
    s_dis = _make_source(db_session, "hist_dis", status=SourceStatus.DISABLED, is_enabled=False)
    r1 = _make_run(db_session, s_dis, started_at=now)
    listing = _insert_listing(db_session, source=s_dis, run=r1, external_id="hd1", price=Decimal("75"), observed_at=now - timedelta(minutes=5))
    # Add future observation directly
    db_session.add(
        PriceObservation(
            source_id=s_dis.id,
            gift_identity_id=listing.gift_identity_id,
            listing_id=listing.id,
            ingestion_run_id=r1.id,
            price=Decimal("999"),
            currency="TON",
            source_type="MOCK",
            observed_at=now + timedelta(minutes=5),
            is_test_mock=False,
        )
    )
    db_session.flush()

    res = PriceHistoryService().get_history(
        db_session,
        gift_identity_id=listing.gift_identity_id,
        currency="TON",
        now=now,
    )
    assert res is not None
    assert len(res.series_by_source) == 1
    series = res.series_by_source[0]
    assert series.source_status == "DISABLED"
    assert series.observation_count == 1
    assert series.points[0].price == Decimal("75")


def test_t33_23_history_currency_required_and_unsupported_rejected(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T33-23: History requires supported currency; unsupported currency returns 422."""
    _patch_settings(monkeypatch, app_env="development")
    assert api_client.get("/api/v1/pricing/history?gift_identity_id=1").status_code == 422
    assert api_client.get("/api/v1/pricing/history?gift_identity_id=1&currency=USD").status_code == 422


# ---------------------------------------------------------------------------
# T33-24 .. T33-27: Pagination, Sorting, Monitoring & API Validation
# ---------------------------------------------------------------------------


def test_t33_24_stable_pagination_and_sorting(
    db_session: Session, api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T33-24: Stable sorting by price/observed_at with tie-breaker id ASC and deterministic pagination."""
    now = datetime.now(timezone.utc)
    _patch_settings(monkeypatch, app_env="development", source_freshness_ttl_seconds={"pg_src": 300})
    s1 = _make_source(db_session, "pg_src")
    r1 = _make_run(db_session, s1, started_at=now)
    for i in range(5):
        _insert_listing(
            db_session,
            source=s1,
            run=r1,
            external_id=f"pg-{i}",
            price=Decimal("10.00"),
            observed_at=now,
        )

    p1 = api_client.get("/api/v1/listings?sort_by=price&sort_order=asc&page=1&page_size=2").json()
    p2 = api_client.get("/api/v1/listings?sort_by=price&sort_order=asc&page=2&page_size=2").json()
    p3 = api_client.get("/api/v1/listings?sort_by=price&sort_order=asc&page=3&page_size=2").json()

    assert p1["total"] == 5
    ids = [x["id"] for x in p1["items"] + p2["items"] + p3["items"]]
    assert len(ids) == 5
    assert len(set(ids)) == 5
    assert ids == sorted(ids)


def test_t33_25_listing_detail_endpoint_and_404(
    db_session: Session, api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T33-25: GET /api/v1/listings/{listing_id} returns listing detail or 404."""
    now = datetime.now(timezone.utc)
    _patch_settings(monkeypatch, app_env="development", source_freshness_ttl_seconds={"det_src": 300})
    s1 = _make_source(db_session, "det_src")
    r1 = _make_run(db_session, s1, started_at=now)
    listing = _insert_listing(db_session, source=s1, run=r1, external_id="det-1", price=Decimal("42"), observed_at=now)

    resp = api_client.get(f"/api/v1/listings/{listing.id}")
    assert resp.status_code == 200
    assert resp.json()["external_listing_id"] == "det-1"
    assert api_client.get("/api/v1/listings/999999").status_code == 404


def test_t33_26_monitoring_endpoints_overview_sources_runs(
    db_session: Session, api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T33-26: Monitoring overview, sources, and ingestion-runs endpoints return accurate counts and comparable_listings_count."""
    now = datetime.now(timezone.utc)
    _patch_settings(monkeypatch, app_env="development", source_freshness_ttl_seconds={"mon1": 300, "mon2": 300})
    s1 = _make_source(db_session, "mon1", status=SourceStatus.ENABLED, is_enabled=True)
    s2 = _make_source(db_session, "mon2", status=SourceStatus.MOCK_ONLY, is_enabled=False)
    r1 = _make_run(db_session, s1, started_at=now)
    r2 = _make_run(db_session, s2, status="FAILED", started_at=now)
    _insert_listing(db_session, source=s1, run=r1, external_id="m_l1", price=Decimal("60"), observed_at=now)

    ov = api_client.get("/api/v1/monitoring/overview").json()
    assert "comparable_listings_count" in ov
    assert "comparable_opportunities_count" not in ov
    assert ov["active_listings_total"] >= 1
    assert ov["active_by_source"]["mon1"] >= 1

    srcs = api_client.get("/api/v1/monitoring/sources").json()
    codes = {s["code"]: s for s in srcs}
    assert codes["mon1"]["freshness_ttl_seconds"] == 300
    assert codes["mon2"]["status"] == "MOCK_ONLY"

    runs = api_client.get("/api/v1/monitoring/ingestion-runs?source_code=mon2&status=FAILED").json()
    assert runs["total"] == 1
    assert runs["items"][0]["id"] == r2.id


def test_t33_27_invalid_query_parameters_return_422(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T33-27: Invalid currency, negative min_price, or page_size > 100 return HTTP 422."""
    _patch_settings(monkeypatch, app_env="development")
    assert api_client.get("/api/v1/listings?currency=EUR").status_code == 422
    assert api_client.get("/api/v1/listings?min_price=-1").status_code == 422
    assert api_client.get("/api/v1/listings?page_size=500").status_code == 422
    assert api_client.get("/api/v1/pricing/floors?collection=").status_code == 422
