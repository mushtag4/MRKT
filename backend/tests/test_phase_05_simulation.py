"""End-to-end tests for Phase 05 Controlled Market Simulation.

Verifies the full cycle:
Mock Sources -> Ingestion Engine -> PostgreSQL -> Listings API -> Floor API
-> Comparison API -> Price History API -> Monitoring API
inside a rolled-back PostgreSQL transaction.
"""

from collections.abc import Generator
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import engine, get_db
from app.main import app
from app.modules.auth.security import create_access_token
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.models import IngestionRun, MarketDataSource, SourceStatus
from app.modules.marketplaces.simulation import (
    SIMULATION_TTL_MAP,
    run_controlled_simulation,
)
from app.modules.pricing.models import PriceObservation
from app.modules.users.bootstrap import ensure_default_roles
from app.modules.users.models import User, UserRole


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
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
    settings = Settings(
        app_env="development",
        source_freshness_ttl_seconds=SIMULATION_TTL_MAP,
        clock_skew_tolerance_seconds=0,
        jwt_secret_key="p05_" + "k" * 40,
    )
    for mod in (
        "app.api.v1.listings.get_settings",
        "app.api.v1.pricing.get_settings",
        "app.api.v1.monitoring.get_settings",
        "app.modules.auth.dependencies.get_settings",
    ):
        monkeypatch.setattr(mod, lambda s=settings: s)

    roles = ensure_default_roles(db_session)
    user = User(
        email="p05_admin@example.com",
        username="p05_admin",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$test$test",
        is_active=True,
        is_superuser=True,
    )
    db_session.add(user)
    db_session.flush()
    db_session.add(UserRole(user_id=user.id, role_id=roles["ADMIN"].id))
    db_session.flush()
    token = create_access_token(subject_user_id=user.id, roles=["ADMIN"], settings=settings)

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_phase_05_full_simulation_cycle_and_idempotency(
    db_session: Session, api_client: TestClient
) -> None:
    now = datetime.now(timezone.utc)

    # Isolate simulation sources inside this rolled-back test transaction
    sim_source_ids = list(
        db_session.scalars(
            select(MarketDataSource.id).where(MarketDataSource.code.in_(["mock_alpha", "mock_beta"]))
        ).all()
    )
    if sim_source_ids:
        db_session.execute(delete(PriceObservation).where(PriceObservation.source_id.in_(sim_source_ids)))
        db_session.execute(delete(MarketListing).where(MarketListing.source_id.in_(sim_source_ids)))
        db_session.execute(delete(IngestionRun).where(IngestionRun.source_id.in_(sim_source_ids)))
        db_session.execute(delete(MarketDataSource).where(MarketDataSource.id.in_(sim_source_ids)))
        db_session.flush()

    # Pass 1: Initial ingestion (12 records across 2 MOCK_ONLY sources)
    p1 = run_controlled_simulation(db_session, price_round=1, now=now, commit=False)
    assert len(p1.runs) == 2
    assert p1.total_received == 12
    assert p1.total_accepted == 12
    assert p1.total_created == 12
    assert p1.total_observations == 12

    # Sources must be MOCK_ONLY and read-only
    srcs = list(
        db_session.scalars(
            select(MarketDataSource).where(MarketDataSource.code.in_(["mock_alpha", "mock_beta"]))
        ).all()
    )
    assert len(srcs) == 2
    assert all(s.status == SourceStatus.MOCK_ONLY.value and s.is_read_only for s in srcs)

    # Pass 2: Re-running same data is strictly idempotent
    p2 = run_controlled_simulation(db_session, price_round=1, now=now, commit=False)
    assert p2.total_created == 0
    assert p2.total_updated == 0
    assert p2.total_observations == 0

    # Pass 3: Price update on alpha-pepe-1 (85.00 -> 82.50) adds 1 observation only
    p3 = run_controlled_simulation(db_session, price_round=2, now=now, commit=False)
    assert p3.total_updated == 1
    assert p3.total_observations == 1

    # Mock Isolation: default include_mock=False returns 0 simulation listings
    assert api_client.get("/api/v1/listings?source_code=mock_alpha").json()["total"] == 0

    # With include_mock=true: active fresh listings only (excludes SOLD, EXPIRED, STALE)
    listings_resp = api_client.get("/api/v1/listings?include_mock=true&page_size=50").json()
    ext_ids = {item["external_listing_id"]: item for item in listings_resp["items"]}
    assert "alpha-pepe-1" in ext_ids
    assert Decimal(ext_ids["alpha-pepe-1"]["price"]) == Decimal("82.50")
    assert "beta-pepe-stale" not in ext_ids
    assert "alpha-pepe-sold" not in ext_ids
    assert "beta-pepe-expired" not in ext_ids

    # Floor Price API: Plush Pepe exact identity excludes stale (50.00) and SOLD/EXPIRED
    floor_resp = api_client.get(
        "/api/v1/pricing/floors?collection=Plush%20Pepe&model=Gold&backdrop=Midnight&symbol=Crown&include_mock=true"
    ).json()
    assert floor_resp["level"] == "EXACT_IDENTITY"
    assert floor_resp["excluded_stale_or_invalid_count"] == 1
    by_src = {f["source_code"]: f for f in floor_resp["floors_by_source_currency"]}
    assert Decimal(by_src["mock_alpha"]["floor_price"]) == Decimal("82.50")
    assert Decimal(by_src["mock_beta"]["floor_price"]) == Decimal("100.00")

    # Comparison API:
    # 1) Comparable pair (alpha-pepe-1 @ 82.50 vs beta-pepe-1 @ 100.00 -> 17.50% discount)
    alpha_pepe_id = ext_ids["alpha-pepe-1"]["id"]
    cmp_ok = api_client.get(f"/api/v1/pricing/compare?listing_id={alpha_pepe_id}&include_mock=true").json()
    assert cmp_ok["status"] == "COMPARABLE"
    assert Decimal(cmp_ok["price_diff"]) == Decimal("17.50")
    assert Decimal(cmp_ok["discount_pct"]) == Decimal("17.50")

    # 2) Single-source item -> NO_REFERENCE_DATA
    cap_id = ext_ids["alpha-cap-1"]["id"]
    assert (
        api_client.get(f"/api/v1/pricing/compare?listing_id={cap_id}&include_mock=true").json()["status"]
        == "NO_REFERENCE_DATA"
    )

    # 3) Currency mismatch (TON vs STARS) -> CURRENCY_MISMATCH
    cigar_id = ext_ids["alpha-cigar-ton"]["id"]
    assert (
        api_client.get(f"/api/v1/pricing/compare?listing_id={cigar_id}&include_mock=true").json()["status"]
        == "CURRENCY_MISMATCH"
    )

    # 4) Partial attributes -> PARTIAL_ATTRIBUTES
    partial_id = ext_ids["alpha-partial-1"]["id"]
    assert (
        api_client.get(f"/api/v1/pricing/compare?listing_id={partial_id}&include_mock=true").json()["status"]
        == "PARTIAL_ATTRIBUTES"
    )

    # Price History API: alpha-pepe-1 has 2 observations (85.00 -> 82.50) and change_count=1
    pepe_gid = ext_ids["alpha-pepe-1"]["gift_identity_id"]
    hist_resp = api_client.get(
        f"/api/v1/pricing/history?gift_identity_id={pepe_gid}&currency=TON&listing_id={alpha_pepe_id}&include_mock=true"
    ).json()
    alpha_series = next(s for s in hist_resp["series_by_source"] if s["source_code"] == "mock_alpha")
    assert alpha_series["observation_count"] == 2
    assert alpha_series["change_count"] == 1
    assert alpha_series["trend"] == "DOWN"

    # Monitoring API: overview + sources + runs
    ov = api_client.get("/api/v1/monitoring/overview?include_mock=true").json()
    assert ov["active_listings_total"] >= 9
    assert ov["stale_excluded_count"] >= 1
    assert ov["comparable_listings_count"] >= 3
