"""PostgreSQL integration tests for Phase 03.2 Market Data Ingestion Engine.

All tests run inside a rolled-back transaction (commit=False) or isolated test records
and use strictly synthetic Mock adapters/data (is_test_mock=True).
"""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import engine
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.contracts import (
    GiftIdentity,
    IntegrationStatus,
    ListingStatus,
    MarketListingDTO,
    MarketplaceReadAdapter,
    PriceObservationDTO,
)
from app.modules.marketplaces.ingestion import IngestionTask, MarketDataIngestionService
from app.modules.marketplaces.models import IngestionRun, MarketDataSource, SourceStatus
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


class _StubMockAdapter(MarketplaceReadAdapter):
    """Test-only adapter returning predefined synthetic DTOs or raising errors."""

    integration_status = IntegrationStatus.NEEDS_APPROVAL

    def __init__(
        self,
        market_name: str,
        items: list[MarketListingDTO] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.market_name = market_name
        self._items = items or []
        self._error = error
        self.called = False

    def fetch_listings(self, collection: str) -> list[MarketListingDTO]:
        self.called = True
        if self._error is not None:
            raise self._error
        return list(self._items)

    def fetch_floor_prices(self, collection: str) -> list[PriceObservationDTO]:
        return []


def _make_dto(
    market: str,
    listing_id: str,
    price: str,
    observed_at: datetime,
    *,
    is_test_mock: bool = True,
    status: ListingStatus = ListingStatus.ACTIVE,
) -> MarketListingDTO:
    return MarketListingDTO(
        market=market,
        listing_id=listing_id,
        gift=GiftIdentity(
            collection="Plush Pepe",
            model="Cozy",
            backdrop="Midnight",
            symbol="Crown",
            gift_number=42,
        ),
        price=Decimal(price),
        currency="TON",
        observed_at=observed_at,
        status=status,
        is_test_mock=is_test_mock,
    )


def test_ingest_mock_batch_idempotency_and_price_update(db_session: Session) -> None:
    """Ingesting mock batch creates listings, deduplicates repeats, and tracks price changes."""
    service = MarketDataIngestionService()
    sources = service.ensure_default_sources(db_session)
    mrkt_source = sources["mrkt"]
    assert mrkt_source.status == SourceStatus.MOCK_ONLY.value

    t1 = datetime(2026, 12, 17, 10, 0, 0, tzinfo=timezone.utc)
    batch1 = [
        _make_dto("mrkt", "ING-1", "15.00", t1),
        _make_dto("mrkt", "ING-2", "18.50", t1),
    ]
    run1 = service.ingest_from_adapter(
        db_session,
        "mrkt",
        _StubMockAdapter("mrkt", batch1),
        "Plush Pepe",
        allow_mock=True,
        commit=False,
    )
    assert run1.status == "SUCCEEDED"
    assert run1.records_received == 2
    assert run1.records_accepted == 2
    assert run1.records_rejected == 0
    assert run1.records_created == 2
    assert run1.records_updated == 0
    assert run1.observations_recorded == 2

    # Repeat exact same data -> idempotent (no new listings, no duplicate observations)
    run2 = service.ingest_from_adapter(
        db_session,
        "mrkt",
        _StubMockAdapter("mrkt", batch1),
        "Plush Pepe",
        allow_mock=True,
        commit=False,
    )
    assert run2.status == "SUCCEEDED"
    assert run2.records_created == 0
    assert run2.records_updated == 0
    assert run2.observations_recorded == 0

    # Price update on ING-1 -> updates listing without duplicating, records 1 observation
    t2 = t1 + timedelta(minutes=2)
    batch3 = [_make_dto("mrkt", "ING-1", "14.25", t2)]
    run3 = service.ingest_from_adapter(
        db_session,
        "mrkt",
        _StubMockAdapter("mrkt", batch3),
        "Plush Pepe",
        allow_mock=True,
        commit=False,
    )
    assert run3.status == "SUCCEEDED"
    assert run3.records_updated == 1
    assert run3.observations_recorded == 1

    listings = db_session.scalars(
        select(MarketListing).where(MarketListing.source_id == mrkt_source.id)
    ).all()
    assert len(listings) == 2

    obs_ing1 = db_session.scalars(
        select(PriceObservation)
        .join(MarketListing, PriceObservation.listing_id == MarketListing.id)
        .where(
            MarketListing.source_id == mrkt_source.id,
            MarketListing.external_listing_id == "ING-1",
        )
    ).all()
    assert len(obs_ing1) == 2


def test_ingest_ignores_stale_out_of_order_record(db_session: Session) -> None:
    """Older observed_at does not overwrite newer listing price or add observation."""
    service = MarketDataIngestionService()
    sources = service.ensure_default_sources(db_session)
    mrkt_source = sources["mrkt"]

    t_new = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)
    t_old = t_new - timedelta(minutes=10)

    service.ingest_from_adapter(
        db_session,
        "mrkt",
        _StubMockAdapter("mrkt", [_make_dto("mrkt", "ING-STALE", "20.00", t_new)]),
        "Plush Pepe",
        allow_mock=True,
        commit=False,
    )
    run_old = service.ingest_from_adapter(
        db_session,
        "mrkt",
        _StubMockAdapter("mrkt", [_make_dto("mrkt", "ING-STALE", "10.00", t_old)]),
        "Plush Pepe",
        allow_mock=True,
        commit=False,
    )

    assert run_old.records_accepted == 1
    assert run_old.records_updated == 0
    assert run_old.observations_recorded == 0

    listing = db_session.scalar(
        select(MarketListing).where(
            MarketListing.source_id == mrkt_source.id,
            MarketListing.external_listing_id == "ING-STALE",
        )
    )
    assert listing is not None
    assert listing.price == Decimal("20.000000000")


def test_ingest_rejects_invalid_record_without_aborting_valid_batch(db_session: Session) -> None:
    """One invalid/non-mock record in a MOCK_ONLY batch is rejected; valid items survive."""
    service = MarketDataIngestionService()
    sources = service.ensure_default_sources(db_session)
    mrkt_source = sources["mrkt"]

    t1 = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)
    mixed_batch = [
        _make_dto("mrkt", "VALID-1", "11.00", t1, is_test_mock=True),
        _make_dto("mrkt", "INVALID-NON-MOCK", "12.00", t1, is_test_mock=False),
        _make_dto("mrkt", "VALID-2", "13.00", t1, is_test_mock=True),
    ]

    run = service.ingest_from_adapter(
        db_session,
        "mrkt",
        _StubMockAdapter("mrkt", mixed_batch),
        "Plush Pepe",
        allow_mock=True,
        commit=False,
    )

    assert run.status == "PARTIAL"
    assert run.records_received == 3
    assert run.records_accepted == 2
    assert run.records_rejected == 1
    assert run.records_created == 2
    assert run.error_message is not None

    saved = db_session.scalars(
        select(MarketListing).where(MarketListing.source_id == mrkt_source.id)
    ).all()
    assert sorted(x.external_listing_id for x in saved) == ["VALID-1", "VALID-2"]


def test_ingest_many_isolates_source_failure(db_session: Session) -> None:
    """Failure in one source is recorded independently without blocking other sources."""
    service = MarketDataIngestionService()
    service.ensure_default_sources(db_session)

    # Use an isolated MOCK_ONLY test source so live-promoted sources (e.g. telegram_native)
    # retain strict live-only enforcement without altering test isolation.
    healthy_source_code = "mock_iso_healthy"
    if (
        db_session.scalar(
            select(MarketDataSource).where(MarketDataSource.code == healthy_source_code)
        )
        is None
    ):
        db_session.add(
            MarketDataSource(
                code=healthy_source_code,
                name="Isolated Mock Healthy Source",
                status=SourceStatus.MOCK_ONLY.value,
                is_read_only=True,
                is_enabled=False,
            )
        )
        db_session.flush()

    t1 = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)
    failing_adapter = _StubMockAdapter("mrkt", error=RuntimeError("Simulated source timeout"))
    healthy_adapter = _StubMockAdapter(
        healthy_source_code,
        items=[_make_dto(healthy_source_code, "TG-OK-1", "30.00", t1, is_test_mock=True)],
    )

    runs = service.ingest_many(
        db_session,
        tasks=[
            IngestionTask("mrkt", failing_adapter, "Plush Pepe"),
            IngestionTask(healthy_source_code, healthy_adapter, "Plush Pepe"),
        ],
        allow_mock=True,
        commit=False,
    )

    assert len(runs) == 2
    assert runs[0].status == "FAILED"
    assert "Simulated source timeout" in (runs[0].error_message or "")
    assert runs[1].status == "SUCCEEDED"
    assert runs[1].records_created == 1


def test_blocks_live_ingestion_for_needs_approval_and_mock_only(db_session: Session) -> None:
    """NEEDS_APPROVAL and MOCK_ONLY sources block live ingestion (allow_mock=False)."""
    service = MarketDataIngestionService()
    sources = service.ensure_default_sources(db_session)

    # 1. MOCK_ONLY with allow_mock=False -> blocked before calling adapter
    adapter_mock_only = _StubMockAdapter("mrkt")
    run_mock_only = service.ingest_from_adapter(
        db_session,
        "mrkt",
        adapter_mock_only,
        "Plush Pepe",
        allow_mock=False,
        commit=False,
    )
    assert run_mock_only.status == "FAILED"
    assert adapter_mock_only.called is False
    assert "MOCK_ONLY" in (run_mock_only.error_message or "")

    # 2. NEEDS_APPROVAL even with allow_mock=True -> blocked before calling adapter
    sources["giftsniper"].status = SourceStatus.NEEDS_APPROVAL.value
    db_session.flush()
    adapter_needs_approval = _StubMockAdapter("giftsniper")
    run_needs_approval = service.ingest_from_adapter(
        db_session,
        "giftsniper",
        adapter_needs_approval,
        "Plush Pepe",
        allow_mock=True,
        commit=False,
    )
    assert run_needs_approval.status == "FAILED"
    assert adapter_needs_approval.called is False
    assert "NEEDS_APPROVAL" in (run_needs_approval.error_message or "")


def test_transaction_integrity_on_failure_leaves_no_partial_state() -> None:
    """If an outer DB transaction fails and rolls back, no partial listings remain."""
    service = MarketDataIngestionService()
    t1 = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)

    with Session(engine) as session:
        service.ensure_default_sources(session)
        service.ingest_from_adapter(
            session,
            "mrkt",
            _StubMockAdapter("mrkt", [_make_dto("mrkt", "TX-ROLLBACK-1", "19.00", t1)]),
            "Plush Pepe",
            allow_mock=True,
            commit=False,
        )
        session.rollback()

    with Session(engine) as verify_session:
        found = verify_session.scalar(
            select(MarketListing).where(MarketListing.external_listing_id == "TX-ROLLBACK-1")
        )
        assert found is None
