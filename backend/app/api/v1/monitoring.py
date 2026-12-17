"""Read-only REST API endpoints for monitoring overview, sources, and ingestion runs."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.modules.auth.dependencies import require_roles
from app.modules.marketplaces.monitoring_service import MonitoringQueryService
from app.modules.users.models import User

router = APIRouter(prefix="/monitoring", tags=["monitoring"])
_service = MonitoringQueryService()


class IngestionErrorSummarySchema(BaseModel):
    run_id: int
    source_code: str
    status: str
    started_at: datetime
    error_message: str | None


class MonitoringOverviewSchema(BaseModel):
    active_listings_total: int
    active_by_source: dict[str, int]
    comparable_listings_count: int
    stale_excluded_count: int
    mock_excluded_count: int
    unknown_freshness_policy_sources: list[str]
    future_timestamp_warnings_count: int
    price_changes_last_24h: int
    recent_rejected_records: int
    recent_ingestion_errors: list[IngestionErrorSummarySchema]


class SourceStatusSchema(BaseModel):
    code: str
    name: str
    status: str
    is_read_only: bool
    freshness_policy_status: str
    freshness_ttl_seconds: int | None
    last_run_status: str | None
    last_observed_at: datetime | None


class IngestionRunSchema(BaseModel):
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


class PaginatedIngestionRunsSchema(BaseModel):
    items: list[IngestionRunSchema]
    total: int
    page: int
    page_size: int


@router.get("/overview", response_model=MonitoringOverviewSchema)
def get_monitoring_overview(
    include_mock: bool = Query(default=False),
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST", "VIEWER")),
    db: Session = Depends(get_db),
) -> MonitoringOverviewSchema:
    """Return system-wide monitoring overview (summary-only for VIEWER)."""
    settings = get_settings()
    try:
        res = _service.get_overview(
            db,
            include_mock=include_mock,
            app_env=settings.app_env,
            ttl_map=settings.source_freshness_ttl_seconds,
            clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    is_privileged = bool(current_user.role_codes & {"ADMIN", "OPERATOR", "ANALYST"})
    return MonitoringOverviewSchema(
        active_listings_total=res.active_listings_total,
        active_by_source=res.active_by_source,
        comparable_listings_count=res.comparable_listings_count,
        stale_excluded_count=res.stale_excluded_count,
        mock_excluded_count=res.mock_excluded_count,
        unknown_freshness_policy_sources=res.unknown_freshness_policy_sources if is_privileged else [],
        future_timestamp_warnings_count=res.future_timestamp_warnings_count,
        price_changes_last_24h=res.price_changes_last_24h,
        recent_rejected_records=res.recent_rejected_records,
        recent_ingestion_errors=[
            IngestionErrorSummarySchema(
                run_id=e.run_id,
                source_code=e.source_code,
                status=e.status,
                started_at=e.started_at,
                error_message=e.error_message,
            )
            for e in res.recent_ingestion_errors
        ]
        if is_privileged
        else [],
    )


@router.get("/sources", response_model=list[SourceStatusSchema])
def get_monitoring_sources(
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    db: Session = Depends(get_db),
) -> list[SourceStatusSchema]:
    """Return registered market data sources and their freshness policies."""
    settings = get_settings()
    items = _service.get_sources(db, ttl_map=settings.source_freshness_ttl_seconds)
    return [
        SourceStatusSchema(
            code=s.code,
            name=s.name,
            status=s.status,
            is_read_only=s.is_read_only,
            freshness_policy_status=s.freshness_policy_status,
            freshness_ttl_seconds=s.freshness_ttl_seconds,
            last_run_status=s.last_run_status,
            last_observed_at=s.last_observed_at,
        )
        for s in items
    ]


@router.get("/ingestion-runs", response_model=PaginatedIngestionRunsSchema)
def get_ingestion_runs(
    source_code: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1),
    page_size: int = Query(default=20),
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    db: Session = Depends(get_db),
) -> PaginatedIngestionRunsSchema:
    """Return paginated ingestion run audit logs."""
    try:
        res = _service.get_ingestion_runs(
            db,
            source_code=source_code,
            status=status,
            page=page,
            page_size=page_size,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return PaginatedIngestionRunsSchema(
        items=[
            IngestionRunSchema(
                id=r.id,
                source_code=r.source_code,
                status=r.status,
                started_at=r.started_at,
                finished_at=r.finished_at,
                records_received=r.records_received,
                records_accepted=r.records_accepted,
                records_rejected=r.records_rejected,
                records_created=r.records_created,
                records_updated=r.records_updated,
                observations_recorded=r.observations_recorded,
                error_message=r.error_message,
                is_test_mock=r.is_test_mock,
            )
            for r in res.items
        ],
        total=res.total,
        page=res.page,
        page_size=res.page_size,
    )
