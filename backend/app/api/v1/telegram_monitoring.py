"""REST API endpoints for Telegram Native live monitoring, controls, activity, and live listings."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, cast, func, or_, select, String
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.database import get_db
from app.modules.auth.dependencies import require_roles
from app.modules.gifts.models import GiftCollection, GiftIdentityModel
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.models import (
    MarketDataSource,
    TelegramPollCycle,
    utcnow,
)
from app.modules.marketplaces.policies import (
    DataOriginState,
    FreshnessStatus,
    classify_data_origin,
    classify_freshness,
    ensure_utc,
    validate_supported_currency,
)
from app.modules.marketplaces.telegram_monitor import (
    MonitorConflictError,
    MonitorConnectionError,
    SOURCE_CODE,
    TelegramMonitoringManager,
    TelegramMonitorStatusDTO,
    get_telegram_monitoring_manager,
)
from app.modules.pricing.history_service import PriceHistoryService
from app.modules.users.models import User

router = APIRouter(prefix="/monitoring/telegram", tags=["telegram-monitoring"])
_history_service = PriceHistoryService()


class TelegramMonitorStartRequest(BaseModel):
    collection: str = Field(default="Plush Pepe", min_length=1, max_length=128)
    poll_interval_seconds: float | None = Field(default=None, ge=5.0, le=3600.0)
    page_limit: int | None = Field(default=None, ge=1, le=100)
    max_pages_per_poll: int = Field(default=10, ge=1, le=50)


class TelegramMonitorStatusSchema(BaseModel):
    source_code: str
    desired_state: str
    worker_status: str
    worker_running: bool
    connection_state: str
    is_connected: bool
    account_label: str | None
    collection_target: str
    poll_interval_seconds: float
    page_limit: int
    max_pages_per_poll: int
    freshness_ttl_seconds: int | None
    freshness_policy_status: str
    last_connected_at: datetime | None
    last_poll_started_at: datetime | None
    last_poll_finished_at: datetime | None
    last_poll_duration_ms: float | None
    last_response_latency_ms: float | None
    last_listing_observed_at: datetime | None
    last_pages_processed: int
    last_total_available_count: int | None
    last_error_code: str | None
    last_error_message: str | None
    retry_after_seconds: int | None
    total_polls_completed: int
    total_errors: int
    total_live_listings: int
    fresh_live_listings: int
    stale_live_listings: int
    total_observations: int
    latest_cycle_id: int | None
    latest_cycle_status: str | None
    latest_cycle_received: int
    latest_cycle_created: int
    latest_cycle_updated: int
    latest_cycle_duplicates_skipped: int


class TelegramPollPageSchema(BaseModel):
    id: int
    ingestion_run_id: int | None
    page_index: int
    offset_used: str
    next_offset_present: bool
    status: str
    records_received: int
    records_accepted: int
    records_rejected: int
    records_created: int
    records_updated: int
    duplicates_skipped: int
    observations_recorded: int
    latency_ms: float
    error_message: str | None
    created_at: datetime


class TelegramPollCycleSchema(BaseModel):
    id: int
    source_code: str
    collection_target: str
    status: str
    connection_state: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: float | None
    avg_latency_ms: float | None
    pages_processed: int
    total_available_count: int | None
    exhausted: bool
    truncated_by_safety_cap: bool
    records_received: int
    records_accepted: int
    records_rejected: int
    records_created: int
    records_updated: int
    duplicates_skipped: int
    observations_recorded: int
    error_code: str | None
    error_message: str | None
    pages: list[TelegramPollPageSchema]


class PaginatedTelegramActivitySchema(BaseModel):
    items: list[TelegramPollCycleSchema]
    total: int
    page: int
    page_size: int


class TelegramLiveListingSchema(BaseModel):
    id: int
    source_code: str
    external_listing_id: str
    gift_identity_id: int
    collection: str
    model: str | None
    backdrop: str | None
    symbol: str | None
    gift_number: int | None
    price: Decimal
    currency: str
    status: str
    observed_at: datetime
    is_test_mock: bool
    freshness_status: FreshnessStatus
    origin_status: DataOriginState
    age_seconds: int


class PaginatedTelegramListingsSchema(BaseModel):
    items: list[TelegramLiveListingSchema]
    total: int
    page: int
    page_size: int
    fresh_count: int
    stale_count: int


class TelegramListingPricePointSchema(BaseModel):
    observation_id: int
    price: Decimal
    currency: str
    source_type: str
    observed_at: datetime


class TelegramListingDetailSchema(BaseModel):
    listing: TelegramLiveListingSchema
    observation_count: int
    change_count: int | None
    min_price: Decimal | None
    max_price: Decimal | None
    latest_price: Decimal | None
    trend: str
    points: list[TelegramListingPricePointSchema]


def _status_to_schema(dto: TelegramMonitorStatusDTO) -> TelegramMonitorStatusSchema:
    return TelegramMonitorStatusSchema(
        source_code=dto.source_code,
        desired_state=dto.desired_state,
        worker_status=dto.worker_status,
        worker_running=dto.worker_running,
        connection_state=dto.connection_state,
        is_connected=dto.is_connected,
        account_label=dto.account_label,
        collection_target=dto.collection_target,
        poll_interval_seconds=dto.poll_interval_seconds,
        page_limit=dto.page_limit,
        max_pages_per_poll=dto.max_pages_per_poll,
        freshness_ttl_seconds=dto.freshness_ttl_seconds,
        freshness_policy_status=dto.freshness_policy_status,
        last_connected_at=dto.last_connected_at,
        last_poll_started_at=dto.last_poll_started_at,
        last_poll_finished_at=dto.last_poll_finished_at,
        last_poll_duration_ms=dto.last_poll_duration_ms,
        last_response_latency_ms=dto.last_response_latency_ms,
        last_listing_observed_at=dto.last_listing_observed_at,
        last_pages_processed=dto.last_pages_processed,
        last_total_available_count=dto.last_total_available_count,
        last_error_code=dto.last_error_code,
        last_error_message=dto.last_error_message,
        retry_after_seconds=dto.retry_after_seconds,
        total_polls_completed=dto.total_polls_completed,
        total_errors=dto.total_errors,
        total_live_listings=dto.total_live_listings,
        fresh_live_listings=dto.fresh_live_listings,
        stale_live_listings=dto.stale_live_listings,
        total_observations=dto.total_observations,
        latest_cycle_id=dto.latest_cycle_id,
        latest_cycle_status=dto.latest_cycle_status,
        latest_cycle_received=dto.latest_cycle_received,
        latest_cycle_created=dto.latest_cycle_created,
        latest_cycle_updated=dto.latest_cycle_updated,
        latest_cycle_duplicates_skipped=dto.latest_cycle_duplicates_skipped,
    )


def _to_live_listing_schema(
    row: MarketListing,
    *,
    ttl_map: dict[str, int],
    now_utc: datetime,
    clock_skew_tolerance_seconds: int,
    last_run_status: str | None = None,
) -> TelegramLiveListingSchema:
    freshness, age_seconds = classify_freshness(
        observed_at=row.observed_at,
        source_code=row.source.code,
        ttl_map=ttl_map,
        now=now_utc,
        clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
    )
    origin = classify_data_origin(
        is_test_mock=row.is_test_mock,
        observed_at=row.observed_at,
        source_code=row.source.code,
        ttl_map=ttl_map,
        now=now_utc,
        last_run_status=last_run_status,
        clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
    )
    return TelegramLiveListingSchema(
        id=row.id,
        source_code=row.source.code,
        external_listing_id=row.external_listing_id,
        gift_identity_id=row.gift_identity_id,
        collection=row.gift_identity.collection.name,
        model=row.gift_identity.model,
        backdrop=row.gift_identity.backdrop,
        symbol=row.gift_identity.symbol,
        gift_number=row.gift_number,
        price=row.price,
        currency=row.currency,
        status=row.status,
        observed_at=ensure_utc(row.observed_at),
        is_test_mock=row.is_test_mock,
        freshness_status=freshness,
        origin_status=origin,
        age_seconds=age_seconds,
    )


@router.get("/status", response_model=TelegramMonitorStatusSchema)
def get_telegram_monitor_status(
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST", "VIEWER")),
    db: Session = Depends(get_db),
    manager: TelegramMonitoringManager = Depends(get_telegram_monitoring_manager),
) -> TelegramMonitorStatusSchema:
    """Return authoritative live status of the Telegram Native monitor and MTProto connection."""
    return _status_to_schema(manager.build_status(db))


@router.post("/start", response_model=TelegramMonitorStatusSchema)
async def start_telegram_monitor(
    payload: TelegramMonitorStartRequest,
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    manager: TelegramMonitoringManager = Depends(get_telegram_monitoring_manager),
) -> TelegramMonitorStatusSchema:
    """Start the single Telegram Native background polling worker after verifying MTProto auth."""
    try:
        dto = await manager.start(
            collection=payload.collection,
            poll_interval_seconds=payload.poll_interval_seconds,
            page_limit=payload.page_limit,
            max_pages_per_poll=payload.max_pages_per_poll,
            actor_user_id=current_user.id,
        )
        return _status_to_schema(dto)
    except MonitorConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except MonitorConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"{exc.code}: {exc}",
        ) from exc


@router.post("/stop", response_model=TelegramMonitorStatusSchema)
async def stop_telegram_monitor(
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    manager: TelegramMonitoringManager = Depends(get_telegram_monitoring_manager),
) -> TelegramMonitorStatusSchema:
    """Stop the running Telegram Native worker and wait for full MTProto disconnect."""
    dto = await manager.stop(actor_user_id=current_user.id)
    return _status_to_schema(dto)


@router.post("/reconnect", response_model=TelegramMonitorStatusSchema)
async def reconnect_telegram_monitor(
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    manager: TelegramMonitoringManager = Depends(get_telegram_monitoring_manager),
) -> TelegramMonitorStatusSchema:
    """Reconnect Telegram MTProto using the encrypted session file and verify auth."""
    try:
        dto = await manager.reconnect(actor_user_id=current_user.id)
        return _status_to_schema(dto)
    except MonitorConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"{exc.code}: {exc}",
        ) from exc


@router.get("/collections", response_model=list[str])
async def get_telegram_collections(
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST", "VIEWER")),
    db: Session = Depends(get_db),
    manager: TelegramMonitoringManager = Depends(get_telegram_monitoring_manager),
) -> list[str]:
    """Return available collectible gift collection names for monitoring."""
    return await manager.get_available_collections(db)


@router.get("/activity", response_model=PaginatedTelegramActivitySchema)
def get_telegram_activity(
    status_filter: str | None = Query(default=None, alias="status"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    db: Session = Depends(get_db),
) -> PaginatedTelegramActivitySchema:
    """Return persisted poll cycles and per-page execution logs."""
    conditions = [TelegramPollCycle.source_code == SOURCE_CODE]
    if status_filter and status_filter.strip():
        conditions.append(TelegramPollCycle.status == status_filter.strip().upper())

    total = int(
        db.scalar(select(func.count(TelegramPollCycle.id)).where(and_(*conditions))) or 0
    )
    rows = list(
        db.scalars(
            select(TelegramPollCycle)
            .options(joinedload(TelegramPollCycle.pages))
            .where(and_(*conditions))
            .order_by(TelegramPollCycle.started_at.desc(), TelegramPollCycle.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )

    return PaginatedTelegramActivitySchema(
        items=[
            TelegramPollCycleSchema(
                id=c.id,
                source_code=c.source_code,
                collection_target=c.collection_target,
                status=c.status,
                connection_state=c.connection_state,
                started_at=ensure_utc(c.started_at),
                finished_at=ensure_utc(c.finished_at) if c.finished_at else None,
                duration_ms=c.duration_ms,
                avg_latency_ms=c.avg_latency_ms,
                pages_processed=c.pages_processed,
                total_available_count=c.total_available_count,
                exhausted=c.exhausted,
                truncated_by_safety_cap=c.truncated_by_safety_cap,
                records_received=c.records_received,
                records_accepted=c.records_accepted,
                records_rejected=c.records_rejected,
                records_created=c.records_created,
                records_updated=c.records_updated,
                duplicates_skipped=c.duplicates_skipped,
                observations_recorded=c.observations_recorded,
                error_code=c.error_code,
                error_message=c.error_message,
                pages=[
                    TelegramPollPageSchema(
                        id=p.id,
                        ingestion_run_id=p.ingestion_run_id,
                        page_index=p.page_index,
                        offset_used=p.offset_used,
                        next_offset_present=p.next_offset_present,
                        status=p.status,
                        records_received=p.records_received,
                        records_accepted=p.records_accepted,
                        records_rejected=p.records_rejected,
                        records_created=p.records_created,
                        records_updated=p.records_updated,
                        duplicates_skipped=p.duplicates_skipped,
                        observations_recorded=p.observations_recorded,
                        latency_ms=p.latency_ms,
                        error_message=p.error_message,
                        created_at=ensure_utc(p.created_at),
                    )
                    for p in c.pages
                ],
            )
            for c in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/listings", response_model=PaginatedTelegramListingsSchema)
def get_telegram_live_listings(
    search: str | None = Query(default=None),
    collection: str | None = Query(default=None),
    model: str | None = Query(default=None),
    backdrop: str | None = Query(default=None),
    symbol: str | None = Query(default=None),
    currency: str | None = Query(default=None),
    freshness: Literal["ALL", "LIVE", "STALE"] = Query(default="ALL"),
    sort_by: Literal["observed_at", "price", "gift_number"] = Query(default="observed_at"),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST", "VIEWER")),
    db: Session = Depends(get_db),
) -> PaginatedTelegramListingsSchema:
    """Return real non-mock telegram_native listings with search, filters, sorting, and freshness."""
    settings = get_settings()
    try:
        normalized_currency = validate_supported_currency(currency) if currency else None
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    conditions = [
        MarketDataSource.code == SOURCE_CODE,
        MarketListing.is_test_mock.is_(False),
    ]
    if collection and collection.strip():
        conditions.append(GiftCollection.name == collection.strip())
    if model and model.strip():
        conditions.append(GiftIdentityModel.model.ilike(f"%{model.strip()}%"))
    if backdrop and backdrop.strip():
        conditions.append(GiftIdentityModel.backdrop.ilike(f"%{backdrop.strip()}%"))
    if symbol and symbol.strip():
        conditions.append(GiftIdentityModel.symbol.ilike(f"%{symbol.strip()}%"))
    if normalized_currency:
        conditions.append(MarketListing.currency == normalized_currency)
    if search and search.strip():
        term = f"%{search.strip()}%"
        conditions.append(
            or_(
                GiftCollection.name.ilike(term),
                GiftIdentityModel.model.ilike(term),
                GiftIdentityModel.backdrop.ilike(term),
                GiftIdentityModel.symbol.ilike(term),
                MarketListing.external_listing_id.ilike(term),
                cast(MarketListing.gift_number, String).ilike(term),
            )
        )

    sort_col = {
        "observed_at": MarketListing.observed_at,
        "price": MarketListing.price,
        "gift_number": MarketListing.gift_number,
    }[sort_by]
    order_clauses = (
        (sort_col.desc().nulls_last(), MarketListing.id.desc())
        if sort_order == "desc"
        else (sort_col.asc().nulls_last(), MarketListing.id.asc())
    )

    rows = list(
        db.scalars(
            select(MarketListing)
            .join(MarketListing.source)
            .join(MarketListing.gift_identity)
            .join(GiftIdentityModel.collection)
            .options(
                joinedload(MarketListing.source),
                joinedload(MarketListing.gift_identity).joinedload(GiftIdentityModel.collection),
            )
            .where(and_(*conditions))
            .order_by(*order_clauses)
        ).all()
    )

    now_utc = utcnow()
    ttl_map = settings.source_freshness_ttl_seconds
    all_views = [
        _to_live_listing_schema(
            row,
            ttl_map=ttl_map,
            now_utc=now_utc,
            clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
        )
        for row in rows
    ]

    fresh_count = sum(1 for item in all_views if item.origin_status == DataOriginState.LIVE)
    stale_count = sum(1 for item in all_views if item.origin_status == DataOriginState.STALE)

    if freshness == "LIVE":
        filtered = [item for item in all_views if item.origin_status == DataOriginState.LIVE]
    elif freshness == "STALE":
        filtered = [item for item in all_views if item.origin_status != DataOriginState.LIVE]
    else:
        filtered = all_views

    total = len(filtered)
    start = (page - 1) * page_size
    return PaginatedTelegramListingsSchema(
        items=filtered[start : start + page_size],
        total=total,
        page=page,
        page_size=page_size,
        fresh_count=fresh_count,
        stale_count=stale_count,
    )


@router.get("/listings/{listing_id}", response_model=TelegramListingDetailSchema)
def get_telegram_live_listing_detail(
    listing_id: int,
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST", "VIEWER")),
    db: Session = Depends(get_db),
) -> TelegramListingDetailSchema:
    """Return one real telegram_native listing and its observed price history."""
    settings = get_settings()
    row = db.scalar(
        select(MarketListing)
        .join(MarketListing.source)
        .join(MarketListing.gift_identity)
        .join(GiftIdentityModel.collection)
        .options(
            joinedload(MarketListing.source),
            joinedload(MarketListing.gift_identity).joinedload(GiftIdentityModel.collection),
        )
        .where(
            MarketListing.id == listing_id,
            MarketDataSource.code == SOURCE_CODE,
            MarketListing.is_test_mock.is_(False),
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Telegram listing not found.")

    listing_schema = _to_live_listing_schema(
        row,
        ttl_map=settings.source_freshness_ttl_seconds,
        now_utc=utcnow(),
        clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
    )
    history = _history_service.get_history(
        db,
        gift_identity_id=row.gift_identity_id,
        currency=row.currency,
        source_code=SOURCE_CODE,
        listing_id=row.id,
        include_mock=False,
        limit=100,
        app_env=settings.app_env,
        clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
    )

    series = history.series_by_source[0] if history and history.series_by_source else None
    return TelegramListingDetailSchema(
        listing=listing_schema,
        observation_count=series.observation_count if series else 0,
        change_count=series.change_count if series else 0,
        min_price=series.min_price if series else None,
        max_price=series.max_price if series else None,
        latest_price=series.latest_price if series else None,
        trend=series.trend if series else "INSUFFICIENT_DATA",
        points=[
            TelegramListingPricePointSchema(
                observation_id=p.observation_id,
                price=p.price,
                currency=p.currency,
                source_type=p.source_type,
                observed_at=p.observed_at,
            )
            for p in (series.points if series else [])
        ],
    )
