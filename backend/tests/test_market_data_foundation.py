"""PostgreSQL integration tests for Phase 03.1 Market Data Foundation.

All tests run inside a rolled-back database transaction so the local DB stays clean.
All test records are synthetic fixtures (is_test_mock=True where applicable),
NOT real market data.
"""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import engine
from app.modules.gifts.models import GiftCollection, GiftIdentityModel
from app.modules.listings.models import MarketListing
from app.modules.listings.repository import (
    get_or_create_collection,
    get_or_create_gift_identity,
    list_fresh_active_listings,
    upsert_listing_with_observation,
)
from app.modules.marketplaces.contracts import (
    GiftIdentity,
    ListingStatus,
    MarketListingDTO,
)
from app.modules.marketplaces.models import IngestionRun, MarketDataSource
from app.modules.pricing.models import PriceObservation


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


def _create_test_source(db: Session, code: str = "test_mrkt") -> MarketDataSource:
    source = MarketDataSource(
        code=code,
        name=f"Test Source {code}",
        is_read_only=True,
        is_enabled=False,
    )
    db.add(source)
    db.flush()
    return source


def test_create_collection_and_exact_gift_identity(db_session: Session) -> None:
    """Creating collection & gift identity reuses exact match and separates differing traits."""
    col1 = get_or_create_collection(db_session, "Plush Pepe")
    col2 = get_or_create_collection(db_session, "plush pepe")
    assert col1.id == col2.id

    g_a = get_or_create_gift_identity(
        db_session,
        GiftIdentity(collection="Plush Pepe", model="Cozy", backdrop="Midnight", symbol="Crown"),
    )
    g_a_same = get_or_create_gift_identity(
        db_session,
        GiftIdentity(collection="Plush Pepe", model="Cozy", backdrop="Midnight", symbol="Crown"),
    )
    g_diff_model = get_or_create_gift_identity(
        db_session,
        GiftIdentity(collection="Plush Pepe", model="Golden", backdrop="Midnight", symbol="Crown"),
    )
    g_diff_backdrop = get_or_create_gift_identity(
        db_session,
        GiftIdentity(collection="Plush Pepe", model="Cozy", backdrop="Ruby", symbol="Crown"),
    )
    g_diff_symbol = get_or_create_gift_identity(
        db_session,
        GiftIdentity(collection="Plush Pepe", model="Cozy", backdrop="Midnight", symbol="Star"),
    )

    assert g_a.id == g_a_same.id
    assert len({g_a.id, g_diff_model.id, g_diff_backdrop.id, g_diff_symbol.id}) == 4


def test_nulls_not_distinct_prevents_duplicate_null_trait_identity(db_session: Session) -> None:
    """PostgreSQL NULLS NOT DISTINCT prevents duplicate identities across all NULL combinations."""
    col = get_or_create_collection(db_session, "Null Trait Test")
    combos = [
        (None, "Midnight", "Crown"),  # Model NULL
        ("Cozy", None, "Crown"),      # Backdrop NULL
        ("Cozy", "Midnight", None),   # Symbol NULL
        (None, None, "Crown"),        # Multiple NULLs
        (None, None, None),           # All NULLs
    ]
    for model, backdrop, symbol in combos:
        with db_session.begin_nested():
            db_session.add(
                GiftIdentityModel(collection_id=col.id, model=model, backdrop=backdrop, symbol=symbol)
            )
            db_session.flush()

        with pytest.raises(IntegrityError):
            with db_session.begin_nested():
                db_session.add(
                    GiftIdentityModel(collection_id=col.id, model=model, backdrop=backdrop, symbol=symbol)
                )
                db_session.flush()


def test_upsert_listing_deduplicates_and_preserves_price_history(db_session: Session) -> None:
    """Re-ingesting same (source, external_id) updates listing and appends PriceObservation."""
    source = _create_test_source(db_session, "test_tg")
    run = IngestionRun(source_id=source.id, status="SUCCEEDED", is_test_mock=True)
    db_session.add(run)
    db_session.flush()

    t1 = datetime(2026, 12, 17, 1, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 17, 1, 5, 0, tzinfo=timezone.utc)

    dto1 = MarketListingDTO(
        market="test_tg",
        listing_id="EXT-1001",
        gift=GiftIdentity(
            collection="Plush Pepe",
            model="Cozy",
            backdrop="Midnight",
            symbol="Crown",
            gift_number=101,
        ),
        price=Decimal("25.500000000"),
        currency="TON",
        observed_at=t1,
        is_test_mock=True,
    )
    listing1, obs1 = upsert_listing_with_observation(db_session, source, dto1, ingestion_run_id=run.id)

    dto2 = MarketListingDTO(
        market="test_tg",
        listing_id="EXT-1001",
        gift=dto1.gift,
        price=Decimal("21.250000000"),
        currency="TON",
        observed_at=t2,
        is_test_mock=True,
    )
    listing2, obs2 = upsert_listing_with_observation(db_session, source, dto2, ingestion_run_id=run.id)

    assert listing1.id == listing2.id
    assert listing2.price == Decimal("21.250000000")
    assert obs1 is not None and obs2 is not None and obs1.id != obs2.id

    # Re-ingesting identical price, currency, and status must NOT create duplicate observation
    t3 = datetime(2026, 12, 17, 1, 10, 0, tzinfo=timezone.utc)
    dto3_same = MarketListingDTO(
        market="test_tg",
        listing_id="EXT-1001",
        gift=dto1.gift,
        price=Decimal("21.250000000"),
        currency="TON",
        observed_at=t3,
        is_test_mock=True,
    )
    listing3, obs3 = upsert_listing_with_observation(db_session, source, dto3_same, ingestion_run_id=run.id)
    assert listing3.id == listing1.id
    assert obs3 is None

    # Status change (e.g. ACTIVE -> SOLD) DOES record a new observation
    t4 = datetime(2026, 12, 17, 1, 15, 0, tzinfo=timezone.utc)
    dto4_sold = MarketListingDTO(
        market="test_tg",
        listing_id="EXT-1001",
        gift=dto1.gift,
        price=Decimal("21.250000000"),
        currency="TON",
        status=ListingStatus.SOLD,
        observed_at=t4,
        is_test_mock=True,
    )
    _, obs4 = upsert_listing_with_observation(db_session, source, dto4_sold, ingestion_run_id=run.id)
    assert obs4 is not None

    all_listings = db_session.scalars(
        select(MarketListing).where(MarketListing.source_id == source.id)
    ).all()
    all_obs = db_session.scalars(
        select(PriceObservation)
        .where(PriceObservation.listing_id == listing1.id)
        .order_by(PriceObservation.observed_at.asc())
    ).all()

    assert len(all_listings) == 1
    assert len(all_obs) == 3
    assert [o.price for o in all_obs] == [
        Decimal("25.500000000"),
        Decimal("21.250000000"),
        Decimal("21.250000000"),
    ]


def test_db_rejects_duplicate_listing_direct_insert(db_session: Session) -> None:
    """UniqueConstraint (source_id, external_listing_id) blocks duplicate listings at DB level."""
    source = _create_test_source(db_session, "test_dup")
    identity = get_or_create_gift_identity(db_session, GiftIdentity(collection="Plush Pepe"))
    now = datetime.now(timezone.utc)

    db_session.add(
        MarketListing(
            source_id=source.id,
            external_listing_id="DUP-1",
            gift_identity_id=identity.id,
            price=Decimal("10"),
            currency="TON",
            status="ACTIVE",
            observed_at=now,
            is_test_mock=True,
        )
    )
    db_session.flush()

    db_session.add(
        MarketListing(
            source_id=source.id,
            external_listing_id="DUP-1",
            gift_identity_id=identity.id,
            price=Decimal("11"),
            currency="TON",
            status="ACTIVE",
            observed_at=now,
            is_test_mock=True,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()


def test_db_check_constraints_reject_invalid_price_currency_and_fk(db_session: Session) -> None:
    """PostgreSQL CheckConstraints and ForeignKeys enforce price > 0, currency, and valid source."""
    source = _create_test_source(db_session, "test_ck")
    identity = get_or_create_gift_identity(db_session, GiftIdentity(collection="Plush Pepe"))
    now = datetime.now(timezone.utc)

    # Negative price rejected by DB
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                MarketListing(
                    source_id=source.id,
                    external_listing_id="NEG-1",
                    gift_identity_id=identity.id,
                    price=Decimal("-5"),
                    currency="TON",
                    status="ACTIVE",
                    observed_at=now,
                    is_test_mock=True,
                )
            )
            db_session.flush()

    # Unsupported currency rejected by DB
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                MarketListing(
                    source_id=source.id,
                    external_listing_id="CUR-1",
                    gift_identity_id=identity.id,
                    price=Decimal("5"),
                    currency="USD",
                    status="ACTIVE",
                    observed_at=now,
                    is_test_mock=True,
                )
            )
            db_session.flush()

    # Invalid foreign key rejected by DB
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                MarketListing(
                    source_id=999999999,
                    external_listing_id="FK-1",
                    gift_identity_id=identity.id,
                    price=Decimal("5"),
                    currency="TON",
                    status="ACTIVE",
                    observed_at=now,
                    is_test_mock=True,
                )
            )
            db_session.flush()


def test_list_fresh_active_listings_filters_stale_expired_sold_and_mock(db_session: Session) -> None:
    """Freshness query excludes stale, expired, sold, and mock listings by default."""
    source = _create_test_source(db_session, "test_fresh")
    gift = GiftIdentity(collection="Plush Pepe", model="Cozy")
    now = datetime.now(timezone.utc)

    # 1. Fresh, active, non-mock -> SHOULD BE RETURNED
    fresh_dto = MarketListingDTO(
        market="test_fresh",
        listing_id="FRESH-1",
        gift=gift,
        price=Decimal("10"),
        currency="TON",
        observed_at=now - timedelta(seconds=10),
        status=ListingStatus.ACTIVE,
        is_test_mock=False,
    )
    fresh_listing, _ = upsert_listing_with_observation(db_session, source, fresh_dto)

    # 2. Stale -> excluded
    upsert_listing_with_observation(
        db_session,
        source,
        MarketListingDTO(
            market="test_fresh",
            listing_id="STALE-1",
            gift=gift,
            price=Decimal("8"),
            currency="TON",
            observed_at=now - timedelta(seconds=120),
            status=ListingStatus.ACTIVE,
            is_test_mock=False,
        ),
    )

    # 3. Expired -> excluded
    upsert_listing_with_observation(
        db_session,
        source,
        MarketListingDTO(
            market="test_fresh",
            listing_id="EXP-1",
            gift=gift,
            price=Decimal("7"),
            currency="TON",
            observed_at=now - timedelta(seconds=5),
            expires_at=now - timedelta(seconds=1),
            status=ListingStatus.ACTIVE,
            is_test_mock=False,
        ),
    )

    # 4. Sold -> excluded
    upsert_listing_with_observation(
        db_session,
        source,
        MarketListingDTO(
            market="test_fresh",
            listing_id="SOLD-1",
            gift=gift,
            price=Decimal("6"),
            currency="TON",
            observed_at=now - timedelta(seconds=5),
            status=ListingStatus.SOLD,
            is_test_mock=False,
        ),
    )

    # 5. Mock -> excluded when include_test_mock=False
    upsert_listing_with_observation(
        db_session,
        source,
        MarketListingDTO(
            market="test_fresh",
            listing_id="MOCK-1",
            gift=gift,
            price=Decimal("5"),
            currency="TON",
            observed_at=now - timedelta(seconds=5),
            status=ListingStatus.ACTIVE,
            is_test_mock=True,
        ),
    )

    results = list_fresh_active_listings(
        db_session,
        gift_identity_id=fresh_listing.gift_identity_id,
        ttl_seconds=30,
        now=now,
        include_test_mock=False,
    )
    assert [r.external_listing_id for r in results] == ["FRESH-1"]



def test_freshness_ttl_boundary_and_timezone_utc_handling(db_session: Session) -> None:
    """Exact TTL boundary and non-UTC timezone-aware datetimes behave consistently in UTC."""
    source = _create_test_source(db_session, "test_tz")
    gift = GiftIdentity(collection="Plush Pepe", model="Cozy")
    now_utc = datetime(2026, 12, 17, 12, 0, 30, tzinfo=timezone.utc)
    plus_3 = timezone(timedelta(hours=3))

    # 15:00:00+03:00 == 12:00:00+00:00 -> exactly 30s old (at TTL=30 boundary -> fresh)
    at_boundary = datetime(2026, 12, 17, 15, 0, 0, tzinfo=plus_3)
    l_ok, _ = upsert_listing_with_observation(
        db_session,
        source,
        MarketListingDTO(
            market="test_tz",
            listing_id="TZ-BOUNDARY-OK",
            gift=gift,
            price=Decimal("10"),
            currency="TON",
            observed_at=at_boundary,
            is_test_mock=False,
        ),
    )

    # 1 second past TTL -> stale
    past_ttl = datetime(2026, 12, 17, 14, 59, 59, tzinfo=plus_3)
    upsert_listing_with_observation(
        db_session,
        source,
        MarketListingDTO(
            market="test_tz",
            listing_id="TZ-BOUNDARY-STALE",
            gift=gift,
            price=Decimal("9"),
            currency="TON",
            observed_at=past_ttl,
            is_test_mock=False,
        ),
    )

    results = list_fresh_active_listings(
        db_session,
        gift_identity_id=l_ok.gift_identity_id,
        ttl_seconds=30,
        now=now_utc,
        include_test_mock=False,
    )
    assert [r.external_listing_id for r in results] == ["TZ-BOUNDARY-OK"]
