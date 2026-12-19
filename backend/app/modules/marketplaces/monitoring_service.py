"""Monitoring query service for dashboard overview, sources, and ingestion runs."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, joinedload

from app.modules.gifts.models import GiftIdentityModel
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.models import IngestionRun, MarketDataSource, SourceStatus
from app.modules.marketplaces.contracts import ListingStatus
from app.modules.marketplaces.policies import (
    DataOriginState,
    FreshnessStatus,
    build_mock_filter,
    classify_data_origin,
    classify_freshness,
    ensure_utc,
    is_complete_gift_identity,
    validate_mock_inclusion,
)
from app.modules.pricing.models import PriceObservation


@dataclass(frozen=True, slots=True)
class IngestionErrorSummaryDTO:
    """Summary of a failed or partial ingestion run."""

    run_id: int
    source_code: str
    status: str
    started_at: datetime
    error_message: str | None


@dataclass(frozen=True, slots=True)
class MonitoringOverviewResult:
    """System-wide monitoring overview for Phase 03.3."""

    active_listings_total: int
    active_by_source: dict[str, int]
    comparable_listings_count: int
    stale_excluded_count: int
    mock_excluded_count: int
    unknown_freshness_policy_sources: list[str]
    future_timestamp_warnings_count: int
    price_changes_last_24h: int
    recent_rejected_records: int
    recent_ingestion_errors: list[IngestionErrorSummaryDTO]


@dataclass(frozen=True, slots=True)
class SourceStatusDTO:
    """Current status and freshness policy for a market data source."""

    code: str
    name: str
    status: str
    is_read_only: bool
    freshness_policy_status: str
    freshness_ttl_seconds: int | None
    last_run_status: str | None
    last_observed_at: datetime | None


@dataclass(frozen=True, slots=True)
class IngestionRunDTO:
    """Paginated ingestion run audit record."""

    id: int
    source_code: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    records_received: int
    records_accepted: int
    records_rejected: int
    records_created: int
    records_updated: int
    observations_recorded: int
    error_message: str | None
    is_test_mock: bool


@dataclass(frozen=True, slots=True)
class PaginatedIngestionRunsResult:
    """Paginated ingestion runs response."""

    items: list[IngestionRunDTO]
    total: int
    page: int
    page_size: int


class MonitoringQueryService:
    """Read-only monitoring queries across sources, listings, and ingestion runs."""

    def get_overview(
        self,
        db: Session,
        *,
        include_mock: bool = False,
        app_env: str = "development",
        ttl_map: Mapping[str, int] | None = None,
        clock_skew_tolerance_seconds: int = 0,
        now: datetime | None = None,
    ) -> MonitoringOverviewResult:
        """Compute monitoring overview metrics with strict Mock & freshness accounting."""
        validate_mock_inclusion(include_mock, app_env)
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        effective_ttl = ttl_map or {}

        all_sources = list(db.scalars(select(MarketDataSource)).all())
        unknown_ttl_sources = sorted(
            s.code
            for s in all_sources
            if effective_ttl.get(s.code) is None or effective_ttl.get(s.code, 0) <= 0
        )

        # Count mock-excluded active listings when include_mock=False
        mock_excluded_count = 0
        if not include_mock:
            mock_rows = list(
                db.scalars(
                    select(MarketListing.id).where(
                        MarketListing.status == ListingStatus.ACTIVE.value,
                        or_(
                            MarketListing.is_test_mock.is_(True),
                            MarketListing.is_test_mock.is_(None),
                        ),
                    )
                ).all()
            )
            mock_excluded_count = len(mock_rows)

        # Inspect active listings from non-disabled sources matching Mock policy
        active_stmt = (
            select(MarketListing)
            .join(MarketListing.source)
            .join(MarketListing.gift_identity)
            .join(GiftIdentityModel.collection)
            .options(
                joinedload(MarketListing.source),
                joinedload(MarketListing.gift_identity).joinedload(GiftIdentityModel.collection),
            )
            .where(
                build_mock_filter(MarketListing.is_test_mock, include_mock),
                MarketDataSource.status != SourceStatus.DISABLED.value,
                MarketListing.status == ListingStatus.ACTIVE.value,
                or_(MarketListing.expires_at.is_(None), MarketListing.expires_at > now_utc),
            )
        )
        active_rows = list(db.scalars(active_stmt).all())

        active_by_source: dict[str, int] = defaultdict(int)
        fresh_rows: list[MarketListing] = []
        stale_excluded_count = 0
        future_timestamp_warnings_count = 0

        for row in active_rows:
            freshness, _ = classify_freshness(
                observed_at=row.observed_at,
                source_code=row.source.code,
                ttl_map=effective_ttl,
                now=now_utc,
                clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
            )
            if freshness == FreshnessStatus.FRESH:
                fresh_rows.append(row)
                active_by_source[row.source.code] += 1
            elif freshness == FreshnessStatus.STALE:
                stale_excluded_count += 1
            elif freshness == FreshnessStatus.FUTURE_TIMESTAMP:
                future_timestamp_warnings_count += 1
            else:
                stale_excluded_count += 1

        # Count comparable_listings_count: fresh complete-identity listings with >=1 fresh
        # listing in another source with the same currency.
        by_identity_currency: dict[tuple[int, str], set[int]] = defaultdict(set)
        for row in fresh_rows:
            if is_complete_gift_identity(row.gift_identity):
                by_identity_currency[(row.gift_identity_id, row.currency)].add(row.source_id)

        comparable_listings_count = sum(
            1
            for row in fresh_rows
            if is_complete_gift_identity(row.gift_identity)
            and len(by_identity_currency[(row.gift_identity_id, row.currency)]) >= 2
        )

        # Observations in last 24h
        since_24h = now_utc - timedelta(hours=24)
        obs_24h = list(
            db.scalars(
                select(PriceObservation.id).where(
                    PriceObservation.observed_at >= since_24h,
                    PriceObservation.observed_at <= now_utc + timedelta(seconds=clock_skew_tolerance_seconds),
                    build_mock_filter(PriceObservation.is_test_mock, include_mock),
                )
            ).all()
        )

        # Recent ingestion runs (last 50)
        recent_runs = list(
            db.scalars(
                select(IngestionRun)
                .options(joinedload(IngestionRun.source))
                .order_by(IngestionRun.started_at.desc(), IngestionRun.id.desc())
                .limit(50)
            ).all()
        )
        recent_rejected_records = sum(r.records_rejected for r in recent_runs)
        recent_errors = [
            IngestionErrorSummaryDTO(
                run_id=r.id,
                source_code=r.source.code,
                status=r.status,
                started_at=ensure_utc(r.started_at),
                error_message=r.error_message,
            )
            for r in recent_runs
            if r.status in {"FAILED", "PARTIAL"}
        ][:10]

        return MonitoringOverviewResult(
            active_listings_total=len(fresh_rows),
            active_by_source=dict(sorted(active_by_source.items())),
            comparable_listings_count=comparable_listings_count,
            stale_excluded_count=stale_excluded_count,
            mock_excluded_count=mock_excluded_count,
            unknown_freshness_policy_sources=unknown_ttl_sources,
            future_timestamp_warnings_count=future_timestamp_warnings_count,
            price_changes_last_24h=len(obs_24h),
            recent_rejected_records=recent_rejected_records,
            recent_ingestion_errors=recent_errors,
        )

    def get_sources(
        self,
        db: Session,
        *,
        ttl_map: Mapping[str, int] | None = None,
    ) -> list[SourceStatusDTO]:
        """Return all registered sources with freshness policy and latest run status."""
        effective_ttl = ttl_map or {}
        sources = list(
            db.scalars(select(MarketDataSource).order_by(MarketDataSource.code.asc())).all()
        )
        results: list[SourceStatusDTO] = []

        for src in sources:
            ttl = effective_ttl.get(src.code)
            has_ttl = ttl is not None and ttl > 0
            last_run = db.scalar(
                select(IngestionRun)
                .where(IngestionRun.source_id == src.id)
                .order_by(IngestionRun.started_at.desc(), IngestionRun.id.desc())
                .limit(1)
            )
            last_obs = db.scalar(
                select(MarketListing.observed_at)
                .where(MarketListing.source_id == src.id)
                .order_by(MarketListing.observed_at.desc(), MarketListing.id.desc())
                .limit(1)
            )
            results.append(
                SourceStatusDTO(
                    code=src.code,
                    name=src.name,
                    status=src.status,
                    is_read_only=src.is_read_only,
                    freshness_policy_status=(
                        "CONFIGURED" if has_ttl else "UNKNOWN_FRESHNESS_POLICY"
                    ),
                    freshness_ttl_seconds=ttl if has_ttl else None,
                    last_run_status=last_run.status if last_run else None,
                    last_observed_at=ensure_utc(last_obs) if last_obs else None,
                )
            )
        return results

    def get_ingestion_runs(
        self,
        db: Session,
        *,
        source_code: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> PaginatedIngestionRunsResult:
        """Return paginated IngestionRun audit logs."""
        if page < 1:
            raise ValueError("page must be >= 1.")
        if page_size < 1 or page_size > 100:
            raise ValueError("page_size must be between 1 and 100.")

        stmt = (
            select(IngestionRun)
            .join(IngestionRun.source)
            .options(joinedload(IngestionRun.source))
        )
        conditions = []
        if source_code:
            conditions.append(MarketDataSource.code == source_code.strip())
        if status:
            conditions.append(IngestionRun.status == status.strip().upper())

        if conditions:
            stmt = stmt.where(and_(*conditions))

        all_rows = list(
            db.scalars(
                stmt.order_by(IngestionRun.started_at.desc(), IngestionRun.id.desc())
            ).all()
        )
        total = len(all_rows)
        start = (page - 1) * page_size
        page_rows = all_rows[start : start + page_size]

        return PaginatedIngestionRunsResult(
            items=[
                IngestionRunDTO(
                    id=r.id,
                    source_code=r.source.code,
                    status=r.status,
                    started_at=ensure_utc(r.started_at),
                    finished_at=ensure_utc(r.finished_at) if r.finished_at else None,
                    records_received=r.records_received,
                    records_accepted=r.records_accepted,
                    records_rejected=r.records_rejected,
                    records_created=r.records_created,
                    records_updated=r.records_updated,
                    observations_recorded=r.observations_recorded,
                    error_message=r.error_message,
                    is_test_mock=r.is_test_mock,
                )
                for r in page_rows
            ],
            total=total,
            page=page,
            page_size=page_size,
        )

    def get_data_origin_summary(
        self,
        db: Session,
        *,
        ttl_map: Mapping[str, int] | None = None,
        clock_skew_tolerance_seconds: int = 0,
        now: datetime | None = None,
    ) -> dict[str, int]:
        """Count listings grouped strictly by DataOriginState (LIVE, MOCK, STALE, FAILED)."""
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        effective_ttl = ttl_map or {}
        counts = {state.value: 0 for state in DataOriginState}

        rows = list(
            db.scalars(
                select(MarketListing).options(joinedload(MarketListing.source))
            ).all()
        )
        for row in rows:
            origin = classify_data_origin(
                is_test_mock=row.is_test_mock,
                observed_at=row.observed_at,
                source_code=row.source.code,
                ttl_map=effective_ttl,
                now=now_utc,
                clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
            )
            counts[origin.value] += 1

        failed_runs = list(
            db.scalars(
                select(IngestionRun.id).where(IngestionRun.status == "FAILED")
            ).all()
        )
        counts[DataOriginState.FAILED.value] = len(failed_runs)
        return counts
