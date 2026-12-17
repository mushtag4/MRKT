"""Controlled Market Simulation for Phase 05.

Provides two isolated MOCK_ONLY market data sources (`mock_alpha`, `mock_beta`)
with realistic, deterministic test scenarios (multi-source overlap, price spread,
single-source item, currency separation TON/STARS/GRAM, stale listing, partial
attributes, SOLD/EXPIRED listings, and controlled price updates).

All generated records strictly set `is_test_mock=True` and never touch live APIs.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.marketplaces.contracts import (
    GiftIdentity,
    IntegrationNotApprovedError,
    IntegrationStatus,
    ListingStatus,
    MarketListingDTO,
    MarketplaceReadAdapter,
    PriceObservationDTO,
)
from app.modules.marketplaces.ingestion import IngestionTask, MarketDataIngestionService
from app.modules.marketplaces.models import IngestionRun, MarketDataSource, SourceStatus

SIMULATION_COLLECTION = "MRKT_SIMULATION"

SIMULATION_SOURCES: tuple[tuple[str, str], ...] = (
    ("mock_alpha", "Mock Alpha Market (Simulation)"),
    ("mock_beta", "Mock Beta Market (Simulation)"),
)

SIMULATION_TTL_MAP: dict[str, int] = {
    "mock_alpha": 600,
    "mock_beta": 600,
}


class ControlledMockAdapter(MarketplaceReadAdapter):
    """Deterministic read-only mock adapter for controlled simulation."""

    integration_status = IntegrationStatus.READY

    def __init__(
        self,
        source_code: str,
        *,
        price_round: int = 1,
        now: datetime | None = None,
    ) -> None:
        if source_code not in {"mock_alpha", "mock_beta"}:
            raise ValueError(f"Unsupported simulation source: {source_code!r}")
        self.market_name = source_code
        self.price_round = price_round
        self.now = now or datetime.now(timezone.utc)

    def fetch_listings(self, collection: str) -> list[MarketListingDTO]:
        """Return deterministic synthetic listings for the requested simulation source."""
        now = self.now
        if self.market_name == "mock_alpha":
            pepe_price = Decimal("85.00") if self.price_round == 1 else Decimal("82.50")
            pepe_obs = now - timedelta(seconds=60) if self.price_round == 1 else now
            return [
                # 1) Multi-source exact-match gift (cheaper on alpha)
                MarketListingDTO(
                    market="mock_alpha",
                    listing_id="alpha-pepe-1",
                    gift=GiftIdentity("Plush Pepe", "Gold", "Midnight", "Crown"),
                    price=pepe_price,
                    currency="TON",
                    observed_at=pepe_obs,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=True,
                ),
                MarketListingDTO(
                    market="mock_alpha",
                    listing_id="alpha-pepe-2",
                    gift=GiftIdentity("Plush Pepe", "Gold", "Midnight", "Crown"),
                    price=Decimal("92.00"),
                    currency="TON",
                    observed_at=now,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=True,
                ),
                # 2) Single-source gift (no reference on beta)
                MarketListingDTO(
                    market="mock_alpha",
                    listing_id="alpha-cap-1",
                    gift=GiftIdentity("Durov Cap", "Cobalt", "Neon", "Star"),
                    price=Decimal("40.00"),
                    currency="TON",
                    observed_at=now,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=True,
                ),
                # 3) Currency mismatch pair (TON on alpha vs STARS on beta)
                MarketListingDTO(
                    market="mock_alpha",
                    listing_id="alpha-cigar-ton",
                    gift=GiftIdentity("Vintage Cigar", "Amber", "Velvet", "Flame"),
                    price=Decimal("60.00"),
                    currency="TON",
                    observed_at=now,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=True,
                ),
                # 4) Partial attributes (missing backdrop)
                MarketListingDTO(
                    market="mock_alpha",
                    listing_id="alpha-partial-1",
                    gift=GiftIdentity("Astral Shard", "Silver", None, "Orb"),
                    price=Decimal("30.00"),
                    currency="TON",
                    observed_at=now,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=True,
                ),
                # 5) Inactive listing (SOLD)
                MarketListingDTO(
                    market="mock_alpha",
                    listing_id="alpha-pepe-sold",
                    gift=GiftIdentity("Plush Pepe", "Gold", "Midnight", "Crown"),
                    price=Decimal("70.00"),
                    currency="TON",
                    observed_at=now,
                    status=ListingStatus.SOLD,
                    is_test_mock=True,
                ),
            ]

        # mock_beta
        return [
            # 1) Multi-source exact-match gift (higher reference price on beta)
            MarketListingDTO(
                market="mock_beta",
                listing_id="beta-pepe-1",
                gift=GiftIdentity("Plush Pepe", "Gold", "Midnight", "Crown"),
                price=Decimal("100.00"),
                currency="TON",
                observed_at=now,
                status=ListingStatus.ACTIVE,
                is_test_mock=True,
            ),
            # 3) Currency mismatch pair (STARS on beta)
            MarketListingDTO(
                market="mock_beta",
                listing_id="beta-cigar-stars",
                gift=GiftIdentity("Vintage Cigar", "Amber", "Velvet", "Flame"),
                price=Decimal("4500.00"),
                currency="STARS",
                observed_at=now,
                status=ListingStatus.ACTIVE,
                is_test_mock=True,
            ),
            # Separate GRAM listing
            MarketListingDTO(
                market="mock_beta",
                listing_id="beta-gram-1",
                gift=GiftIdentity("Loot Bag", "Obsidian", "Eclipse", "Key"),
                price=Decimal("1200.00"),
                currency="GRAM",
                observed_at=now,
                status=ListingStatus.ACTIVE,
                is_test_mock=True,
            ),
            # 4) Partial attributes (missing backdrop)
            MarketListingDTO(
                market="mock_beta",
                listing_id="beta-partial-1",
                gift=GiftIdentity("Astral Shard", "Silver", None, "Orb"),
                price=Decimal("45.00"),
                currency="TON",
                observed_at=now,
                status=ListingStatus.ACTIVE,
                is_test_mock=True,
            ),
            # 6) Stale listing (older than 600s TTL; cheap price must be excluded!)
            MarketListingDTO(
                market="mock_beta",
                listing_id="beta-pepe-stale",
                gift=GiftIdentity("Plush Pepe", "Gold", "Midnight", "Crown"),
                price=Decimal("50.00"),
                currency="TON",
                observed_at=now - timedelta(seconds=3600),
                status=ListingStatus.ACTIVE,
                is_test_mock=True,
            ),
            # 7) Inactive listing (EXPIRED)
            MarketListingDTO(
                market="mock_beta",
                listing_id="beta-pepe-expired",
                gift=GiftIdentity("Plush Pepe", "Gold", "Midnight", "Crown"),
                price=Decimal("65.00"),
                currency="TON",
                observed_at=now,
                status=ListingStatus.EXPIRED,
                is_test_mock=True,
            ),
        ]

    def fetch_floor_prices(self, collection: str) -> list[PriceObservationDTO]:
        raise IntegrationNotApprovedError(
            "ControlledMockAdapter only exposes fetch_listings for simulation."
        )


@dataclass(frozen=True, slots=True)
class SimulationRunSummary:
    """Summary of a controlled simulation ingestion pass."""

    runs: list[IngestionRun]
    total_received: int
    total_accepted: int
    total_created: int
    total_updated: int
    total_observations: int


def ensure_simulation_sources(db: Session) -> dict[str, MarketDataSource]:
    """Ensure mock_alpha and mock_beta exist with MOCK_ONLY, read-only status."""
    sources: dict[str, MarketDataSource] = {}
    for code, name in SIMULATION_SOURCES:
        existing = db.scalar(
            select(MarketDataSource).where(MarketDataSource.code == code)
        )
        if existing is None:
            existing = MarketDataSource(
                code=code,
                name=name,
                status=SourceStatus.MOCK_ONLY.value,
                is_read_only=True,
                is_enabled=False,
            )
            db.add(existing)
            db.flush()
        sources[code] = existing
    return sources


def run_controlled_simulation(
    db: Session,
    *,
    price_round: int = 1,
    now: datetime | None = None,
    commit: bool = True,
) -> SimulationRunSummary:
    """Execute one controlled mock ingestion cycle across both mock sources."""
    ensure_simulation_sources(db)
    ref_now = now or datetime.now(timezone.utc)
    service = MarketDataIngestionService()

    tasks = [
        IngestionTask(
            source_code="mock_alpha",
            adapter=ControlledMockAdapter("mock_alpha", price_round=price_round, now=ref_now),
            collection=SIMULATION_COLLECTION,
        ),
        IngestionTask(
            source_code="mock_beta",
            adapter=ControlledMockAdapter("mock_beta", price_round=price_round, now=ref_now),
            collection=SIMULATION_COLLECTION,
        ),
    ]
    runs = service.ingest_many(db, tasks, allow_mock=True, commit=commit)
    return SimulationRunSummary(
        runs=runs,
        total_received=sum(r.records_received for r in runs),
        total_accepted=sum(r.records_accepted for r in runs),
        total_created=sum(r.records_created for r in runs),
        total_updated=sum(r.records_updated for r in runs),
        total_observations=sum(r.observations_recorded for r in runs),
    )
