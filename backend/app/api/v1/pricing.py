"""Read-only REST API endpoints for floors, cross-market comparison, and price history."""

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.v1.listings import ListingViewSchema, _to_schema
from app.core.config import get_settings
from app.core.database import get_db
from app.modules.auth.dependencies import require_roles
from app.modules.pricing.comparison_service import CrossMarketComparisonService
from app.modules.pricing.floor_service import FloorPriceService
from app.modules.pricing.history_service import PriceHistoryService
from app.modules.users.models import User

router = APIRouter(prefix="/pricing", tags=["pricing"])
_floor_service = FloorPriceService()
_comparison_service = CrossMarketComparisonService()
_history_service = PriceHistoryService()


class SourceCurrencyFloorSchema(BaseModel):
    source_code: str
    currency: str
    floor_price: Decimal
    observed_at: datetime
    listing_id: int
    eligible_count: int
    disclaimer: str


class OverallCurrencyFloorSchema(BaseModel):
    currency: str
    floor_price: Decimal
    source_code: str
    observed_at: datetime
    listing_id: int
    disclaimer: str


class FloorPriceResponseSchema(BaseModel):
    level: str
    is_exploratory_indicator: bool
    collection: str
    model: str | None
    backdrop: str | None
    symbol: str | None
    floors_by_source_currency: list[SourceCurrencyFloorSchema]
    overall_min_by_currency: list[OverallCurrencyFloorSchema]
    excluded_stale_or_invalid_count: int


class CrossMarketComparisonSchema(BaseModel):
    candidate_listing: ListingViewSchema
    reference_listing: ListingViewSchema | None
    reference_price: Decimal | None
    price_diff: Decimal | None
    discount_pct: Decimal | None
    currency: str
    status: str
    warnings: list[str]


class PricePointSchema(BaseModel):
    observation_id: int
    listing_id: int | None
    price: Decimal
    currency: str
    source_type: str
    observed_at: datetime
    is_test_mock: bool


class SourceHistorySeriesSchema(BaseModel):
    source_code: str
    source_status: str
    listing_id: int | None
    observation_count: int
    change_count: int | None
    change_count_status: str
    min_price: Decimal | None
    max_price: Decimal | None
    latest_price: Decimal | None
    trend: str
    trend_scope: str
    points: list[PricePointSchema]


class PriceHistoryResponseSchema(BaseModel):
    gift_identity_id: int
    currency: str
    series_by_source: list[SourceHistorySeriesSchema]


@router.get("/floors", response_model=FloorPriceResponseSchema)
def get_floors(
    collection: str = Query(..., min_length=1),
    model: str | None = Query(default=None),
    backdrop: str | None = Query(default=None),
    symbol: str | None = Query(default=None),
    currency: str | None = Query(default=None),
    source_code: str | None = Query(default=None),
    include_mock: bool = Query(default=False),
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST", "VIEWER")),
    db: Session = Depends(get_db),
) -> FloorPriceResponseSchema:
    """Calculate floor prices grouped by (Aggregation Level + Currency + Source)."""
    settings = get_settings()
    try:
        res = _floor_service.get_floors(
            db,
            collection=collection,
            model=model,
            backdrop=backdrop,
            symbol=symbol,
            currency=currency,
            source_code=source_code,
            include_mock=include_mock,
            app_env=settings.app_env,
            ttl_map=settings.source_freshness_ttl_seconds,
            clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return FloorPriceResponseSchema(
        level=res.level,
        is_exploratory_indicator=res.is_exploratory_indicator,
        collection=res.collection,
        model=res.model,
        backdrop=res.backdrop,
        symbol=res.symbol,
        floors_by_source_currency=[
            SourceCurrencyFloorSchema(
                source_code=f.source_code,
                currency=f.currency,
                floor_price=f.floor_price,
                observed_at=f.observed_at,
                listing_id=f.listing_id,
                eligible_count=f.eligible_count,
                disclaimer=f.disclaimer,
            )
            for f in res.floors_by_source_currency
        ],
        overall_min_by_currency=[
            OverallCurrencyFloorSchema(
                currency=o.currency,
                floor_price=o.floor_price,
                source_code=o.source_code,
                observed_at=o.observed_at,
                listing_id=o.listing_id,
                disclaimer=o.disclaimer,
            )
            for o in res.overall_min_by_currency
        ],
        excluded_stale_or_invalid_count=res.excluded_stale_or_invalid_count,
    )


@router.get("/compare", response_model=CrossMarketComparisonSchema)
def compare_listing(
    listing_id: int = Query(..., ge=1),
    reference_sources: list[str] | None = Query(default=None),
    include_mock: bool = Query(default=False),
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST", "VIEWER")),
    db: Session = Depends(get_db),
) -> CrossMarketComparisonSchema:
    """Compare a candidate listing against fresh exact-matched listings in other sources."""
    settings = get_settings()
    try:
        res = _comparison_service.compare_listing(
            db,
            listing_id=listing_id,
            reference_sources=reference_sources,
            include_mock=include_mock,
            app_env=settings.app_env,
            ttl_map=settings.source_freshness_ttl_seconds,
            clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if res is None:
        raise HTTPException(status_code=404, detail="Candidate listing not found.")

    return CrossMarketComparisonSchema(
        candidate_listing=_to_schema(res.candidate_listing),
        reference_listing=_to_schema(res.reference_listing) if res.reference_listing else None,
        reference_price=res.reference_price,
        price_diff=res.price_diff,
        discount_pct=res.discount_pct,
        currency=res.currency,
        status=res.status,
        warnings=res.warnings,
    )


def _serve_history(
    gift_identity_id: int,
    currency: str,
    source_code: str | None,
    listing_id: int | None,
    from_ts: datetime | None,
    to_ts: datetime | None,
    include_mock: bool,
    limit: int,
    db: Session,
) -> PriceHistoryResponseSchema:
    settings = get_settings()
    try:
        res = _history_service.get_history(
            db,
            gift_identity_id=gift_identity_id,
            currency=currency,
            source_code=source_code,
            listing_id=listing_id,
            from_ts=from_ts,
            to_ts=to_ts,
            include_mock=include_mock,
            limit=limit,
            app_env=settings.app_env,
            clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if res is None:
        raise HTTPException(status_code=404, detail="Gift identity not found.")

    return PriceHistoryResponseSchema(
        gift_identity_id=res.gift_identity_id,
        currency=res.currency,
        series_by_source=[
            SourceHistorySeriesSchema(
                source_code=s.source_code,
                source_status=s.source_status,
                listing_id=s.listing_id,
                observation_count=s.observation_count,
                change_count=s.change_count,
                change_count_status=s.change_count_status,
                min_price=s.min_price,
                max_price=s.max_price,
                latest_price=s.latest_price,
                trend=s.trend,
                trend_scope=s.trend_scope,
                points=[
                    PricePointSchema(
                        observation_id=p.observation_id,
                        listing_id=p.listing_id,
                        price=p.price,
                        currency=p.currency,
                        source_type=p.source_type,
                        observed_at=p.observed_at,
                        is_test_mock=p.is_test_mock,
                    )
                    for p in s.points
                ],
            )
            for s in res.series_by_source
        ],
    )


@router.get("/history", response_model=PriceHistoryResponseSchema)
def get_history_query(
    gift_identity_id: int = Query(..., ge=1),
    currency: str = Query(...),
    source_code: str | None = Query(default=None),
    listing_id: int | None = Query(default=None),
    from_ts: datetime | None = Query(default=None),
    to_ts: datetime | None = Query(default=None),
    include_mock: bool = Query(default=False),
    limit: int = Query(default=100),
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST", "VIEWER")),
    db: Session = Depends(get_db),
) -> PriceHistoryResponseSchema:
    """Return price history separated by source and currency (query param variant)."""
    return _serve_history(
        gift_identity_id=gift_identity_id,
        currency=currency,
        source_code=source_code,
        listing_id=listing_id,
        from_ts=from_ts,
        to_ts=to_ts,
        include_mock=include_mock,
        limit=limit,
        db=db,
    )


@router.get("/history/{gift_identity_id}", response_model=PriceHistoryResponseSchema)
def get_history_path(
    gift_identity_id: int,
    currency: str = Query(...),
    source_code: str | None = Query(default=None),
    listing_id: int | None = Query(default=None),
    from_ts: datetime | None = Query(default=None),
    to_ts: datetime | None = Query(default=None),
    include_mock: bool = Query(default=False),
    limit: int = Query(default=100),
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST", "VIEWER")),
    db: Session = Depends(get_db),
) -> PriceHistoryResponseSchema:
    """Return price history separated by source and currency (path param variant)."""
    return _serve_history(
        gift_identity_id=gift_identity_id,
        currency=currency,
        source_code=source_code,
        listing_id=listing_id,
        from_ts=from_ts,
        to_ts=to_ts,
        include_mock=include_mock,
        limit=limit,
        db=db,
    )
