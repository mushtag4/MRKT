"""Market Data Ingestion Engine (Phase 03.2).

Connects MarketplaceReadAdapter implementations to PostgreSQL with:
- Source status enforcement (ENABLED, DISABLED, NEEDS_APPROVAL, MOCK_ONLY)
- Per-source IngestionRun audit logging
- Per-record SAVEPOINT isolation so one invalid record never aborts a valid batch
- Idempotent listing upsert and change-only PriceObservation recording
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.listings.repository import upsert_listing_detailed
from app.modules.marketplaces.contracts import (
    IntegrationNotApprovedError,
    MarketListingDTO,
    MarketplaceReadAdapter,
)
from app.modules.marketplaces.models import (
    IngestionRun,
    MarketDataSource,
    SourceStatus,
    utcnow,
)


class SourceAccessBlockedError(IntegrationNotApprovedError):
    """Raised internally when a source's status forbids the requested ingestion mode."""


@dataclass(frozen=True, slots=True)
class IngestionTask:
    """Single source ingestion request."""

    source_code: str
    adapter: MarketplaceReadAdapter
    collection: str


DEFAULT_SOURCES: tuple[tuple[str, str, SourceStatus, bool], ...] = (
    ("mrkt", "MRKT Marketplace", SourceStatus.MOCK_ONLY, True),
    ("giftsniper", "GiftSniper Aggregator", SourceStatus.MOCK_ONLY, True),
    ("telegram_native", "Telegram Native Resale", SourceStatus.MOCK_ONLY, True),
)


class MarketDataIngestionService:
    """Coordinates safe, idempotent, error-isolated market data ingestion."""

    @staticmethod
    def ensure_default_sources(db: Session) -> dict[str, MarketDataSource]:
        """Ensure default sources exist with safe MOCK_ONLY status."""
        sources: dict[str, MarketDataSource] = {}
        for code, name, status, is_read_only in DEFAULT_SOURCES:
            existing = db.scalar(
                select(MarketDataSource).where(MarketDataSource.code == code)
            )
            if existing is None:
                existing = MarketDataSource(
                    code=code,
                    name=name,
                    status=status.value,
                    is_read_only=is_read_only,
                    is_enabled=(status == SourceStatus.ENABLED),
                )
                db.add(existing)
                db.flush()
            sources[code] = existing
        return sources

    @staticmethod
    def _validate_source_access(source: MarketDataSource, allow_mock: bool) -> None:
        if source.status == SourceStatus.DISABLED.value:
            raise SourceAccessBlockedError(
                f"Source '{source.code}' is DISABLED."
            )
        if source.status == SourceStatus.NEEDS_APPROVAL.value:
            raise SourceAccessBlockedError(
                f"Source '{source.code}' has status NEEDS_APPROVAL; live connection blocked."
            )
        if source.status == SourceStatus.MOCK_ONLY.value and not allow_mock:
            raise SourceAccessBlockedError(
                f"Source '{source.code}' is MOCK_ONLY; live ingestion is blocked."
            )

    def ingest_from_adapter(
        self,
        db: Session,
        source_code: str,
        adapter: MarketplaceReadAdapter,
        collection: str,
        *,
        allow_mock: bool = False,
        commit: bool = True,
    ) -> IngestionRun:
        """Run a single ingestion cycle for one source and record an IngestionRun."""
        source = db.scalar(
            select(MarketDataSource).where(MarketDataSource.code == source_code)
        )
        if source is None:
            raise ValueError(f"Unknown market data source: {source_code!r}")

        run = IngestionRun(
            source_id=source.id,
            status="RUNNING",
            is_test_mock=allow_mock,
        )
        db.add(run)
        db.flush()

        try:
            self._validate_source_access(source, allow_mock=allow_mock)
            listings = adapter.fetch_listings(collection)
        except Exception as exc:
            run.status = "FAILED"
            run.error_message = f"{type(exc).__name__}: {exc}"
            run.finished_at = utcnow()
            db.flush()
            if commit:
                db.commit()
            return run

        run.records_received = len(listings)

        for item in listings:
            try:
                with db.begin_nested():
                    self._validate_item_for_source(source, item)
                    result = upsert_listing_detailed(
                        db=db,
                        source=source,
                        dto=item,
                        ingestion_run_id=run.id,
                    )
                    run.records_accepted += 1
                    if result.outcome == "created":
                        run.records_created += 1
                        run.records_upserted += 1
                    elif result.outcome == "updated":
                        run.records_updated += 1
                        run.records_upserted += 1
                    if result.observation is not None:
                        run.observations_recorded += 1
            except Exception as exc:
                run.records_rejected += 1
                note = f"{type(exc).__name__}: {exc}"
                run.error_message = (
                    note if not run.error_message else f"{run.error_message}; {note}"
                )

        run.finished_at = utcnow()
        if run.records_received > 0 and run.records_accepted == 0:
            run.status = "FAILED"
        elif run.records_rejected > 0:
            run.status = "PARTIAL"
        else:
            run.status = "SUCCEEDED"

        db.flush()
        if commit:
            db.commit()
        return run

    @staticmethod
    def _validate_item_for_source(source: MarketDataSource, item: MarketListingDTO) -> None:
        if not isinstance(item, MarketListingDTO):
            raise TypeError(f"Expected MarketListingDTO, got {type(item).__name__}")
        if source.status == SourceStatus.MOCK_ONLY.value and not item.is_test_mock:
            raise ValueError(
                f"Source '{source.code}' is MOCK_ONLY and cannot ingest non-mock data."
            )

    def ingest_many(
        self,
        db: Session,
        tasks: Sequence[IngestionTask],
        *,
        allow_mock: bool = False,
        commit: bool = True,
    ) -> list[IngestionRun]:
        """Run ingestion across multiple sources with strict per-source isolation."""
        runs: list[IngestionRun] = []
        for task in tasks:
            run = self.ingest_from_adapter(
                db=db,
                source_code=task.source_code,
                adapter=task.adapter,
                collection=task.collection,
                allow_mock=allow_mock,
                commit=commit,
            )
            runs.append(run)
        return runs
