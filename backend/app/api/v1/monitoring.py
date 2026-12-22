"""Read-only REST API endpoints for monitoring overview, sources, and ingestion runs."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status as http_status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.modules.auth.audit import AuditService
from app.modules.auth.dependencies import get_client_ip, require_roles
from app.modules.marketplaces.adapters.portals import (
    PortalsAdapter,
    PortalsApiError,
    PortalsAuthError,
    PortalsRateLimitError,
)
from app.modules.marketplaces.ingestion import MarketDataIngestionService
from app.modules.marketplaces.models import MarketDataSource, SourceStatus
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


class PortalsStatusSchema(BaseModel):
    api_key_configured: bool
    base_url: str
    read_only: bool = True
    connected: bool
    error_code: str | None = None
    error_message: str | None = None
    commission: str | None = None
    withdrawal_fee: str | None = None
    usd_course: str | None = None


class PortalsSyncRequestSchema(BaseModel):
    collection: str = Field(..., min_length=1, max_length=128)
    limit: int = Field(default=50, ge=1, le=100)
    max_pages: int = Field(default=5, ge=1, le=20)


@router.get("/portals/status", response_model=PortalsStatusSchema)
def get_portals_status(
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
) -> PortalsStatusSchema:
    """Check Portals Partner API connectivity via GET /partners/market/config (never exposes API key)."""
    settings = get_settings()
    configured = bool((settings.portals_partner_api_key or "").strip())
    if not configured:
        return PortalsStatusSchema(
            api_key_configured=False,
            base_url=settings.portals_base_url,
            connected=False,
            error_code="PARTNER_KEY_MISSING",
            error_message="PORTALS_PARTNER_API_KEY is not configured.",
        )
    adapter = PortalsAdapter()
    try:
        cfg = adapter.check_connection()
        return PortalsStatusSchema(
            api_key_configured=True,
            base_url=settings.portals_base_url,
            connected=True,
            commission=str(cfg.get("commission")) if cfg.get("commission") is not None else None,
            withdrawal_fee=str(cfg.get("withdrawal_fee")) if cfg.get("withdrawal_fee") is not None else None,
            usd_course=str(cfg.get("usd_course")) if cfg.get("usd_course") is not None else None,
        )
    except PortalsApiError as exc:
        return PortalsStatusSchema(
            api_key_configured=True,
            base_url=settings.portals_base_url,
            connected=False,
            error_code=exc.error_code,
            error_message=str(exc),
        )


@router.post("/portals/sync", response_model=IngestionRunSchema)
def sync_portals_collection(
    payload: PortalsSyncRequestSchema,
    request: Request,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
) -> IngestionRunSchema:
    """Run a read-only GET ingestion cycle from Portals for a collection (GRAM currency)."""
    source = db.scalar(select(MarketDataSource).where(MarketDataSource.code == "portals"))
    if source is None:
        source = MarketDataSource(
            code="portals",
            name="Portals",
            status=SourceStatus.ENABLED.value,
            is_read_only=True,
            is_enabled=True,
        )
        db.add(source)
        db.commit()
        db.refresh(source)

    adapter = PortalsAdapter(page_limit=payload.limit, max_pages=payload.max_pages)
    try:
        run = MarketDataIngestionService().ingest_from_adapter(
            db=db,
            source_code="portals",
            adapter=adapter,
            collection=payload.collection.strip(),
            allow_mock=False,
            commit=True,
        )
    except PortalsAuthError as exc:
        raise HTTPException(
            status_code=http_status.HTTP_502_BAD_GATEWAY,
            detail=f"Portals auth/subscription error ({exc.error_code or exc.status_code}): {exc}",
        ) from exc
    except PortalsRateLimitError as exc:
        raise HTTPException(
            status_code=http_status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    except PortalsApiError as exc:
        raise HTTPException(
            status_code=http_status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    AuditService.log_event(
        db,
        actor_user_id=current_user.id,
        action="PORTALS_SYNC_RUN",
        status="SUCCESS" if run.status == "SUCCEEDED" else "FAILURE",
        target_type="market_data_source",
        target_id="portals",
        ip_address=get_client_ip(request),
        details={
            "collection": payload.collection.strip(),
            "run_id": run.id,
            "records_accepted": run.records_accepted,
            "records_created": run.records_created,
            "records_updated": run.records_updated,
        },
    )
    db.commit()
    return IngestionRunSchema(
        id=run.id,
        source_code="portals",
        status=run.status,
        started_at=run.started_at,
        finished_at=run.finished_at,
        records_received=run.records_received,
        records_accepted=run.records_accepted,
        records_rejected=run.records_rejected,
        records_created=run.records_created,
        records_updated=run.records_updated,
        observations_recorded=run.observations_recorded,
        error_message=run.error_message,
        is_test_mock=run.is_test_mock,
    )
