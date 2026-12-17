"""Read-only REST API endpoints for market listings (Phase 03.3)."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.modules.auth.dependencies import require_roles
from app.modules.listings.query_service import ListingsQueryService, ListingView
from app.modules.marketplaces.contracts import ListingStatus
from app.modules.marketplaces.policies import FreshnessStatus
from app.modules.users.models import User

router = APIRouter(prefix="/listings", tags=["listings"])
_service = ListingsQueryService()


class ListingViewSchema(BaseModel):
    """Serialized read-only listing DTO."""

    id: int
    source_code: str
    source_status: str
    external_listing_id: str
    gift_identity_id: int
    collection: str
    model: str | None
    backdrop: str | None
    symbol: str | None
    gift_number: int | None
    price: Decimal
    currency: str
    fees: Decimal | None
    status: str
    observed_at: datetime
    expires_at: datetime | None
    is_test_mock: bool
    freshness_status: FreshnessStatus
    age_seconds: int


class PaginatedListingsSchema(BaseModel):
    """Paginated listings response."""

    items: list[ListingViewSchema]
    total: int
    page: int
    page_size: int


def _to_schema(view: ListingView) -> ListingViewSchema:
    return ListingViewSchema(
        id=view.id,
        source_code=view.source_code,
        source_status=view.source_status,
        external_listing_id=view.external_listing_id,
        gift_identity_id=view.gift_identity_id,
        collection=view.collection,
        model=view.model,
        backdrop=view.backdrop,
        symbol=view.symbol,
        gift_number=view.gift_number,
        price=view.price,
        currency=view.currency,
        fees=view.fees,
        status=view.status,
        observed_at=view.observed_at,
        expires_at=view.expires_at,
        is_test_mock=view.is_test_mock,
        freshness_status=view.freshness_status,
        age_seconds=view.age_seconds,
    )


@router.get("", response_model=PaginatedListingsSchema)
def list_listings(
    collection: str | None = Query(default=None),
    model: str | None = Query(default=None),
    backdrop: str | None = Query(default=None),
    symbol: str | None = Query(default=None),
    source_code: str | None = Query(default=None),
    currency: str | None = Query(default=None),
    min_price: Decimal | None = Query(default=None),
    max_price: Decimal | None = Query(default=None),
    status: ListingStatus = Query(default=ListingStatus.ACTIVE),
    include_stale: bool = Query(default=False),
    include_mock: bool = Query(default=False),
    sort_by: Literal["price", "observed_at"] = Query(default="price"),
    sort_order: Literal["asc", "desc"] = Query(default="asc"),
    page: int = Query(default=1),
    page_size: int = Query(default=20),
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST", "VIEWER")),
    db: Session = Depends(get_db),
) -> PaginatedListingsSchema:
    """Query active market listings with filtering, freshness, and stable pagination."""
    settings = get_settings()
    try:
        result = _service.list_listings(
            db,
            collection=collection,
            model=model,
            backdrop=backdrop,
            symbol=symbol,
            source_code=source_code,
            currency=currency,
            min_price=min_price,
            max_price=max_price,
            status=status,
            include_stale=include_stale,
            include_mock=include_mock,
            sort_by=sort_by,
            sort_order=sort_order,
            page=page,
            page_size=page_size,
            app_env=settings.app_env,
            ttl_map=settings.source_freshness_ttl_seconds,
            clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return PaginatedListingsSchema(
        items=[_to_schema(item) for item in result.items],
        total=result.total,
        page=result.page,
        page_size=result.page_size,
    )


@router.get("/{listing_id}", response_model=ListingViewSchema)
def get_listing(
    listing_id: int,
    include_mock: bool = Query(default=False),
    _: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST", "VIEWER")),
    db: Session = Depends(get_db),
) -> ListingViewSchema:
    """Fetch a single listing by ID."""
    settings = get_settings()
    try:
        view = _service.get_listing_by_id(
            db,
            listing_id,
            include_mock=include_mock,
            app_env=settings.app_env,
            ttl_map=settings.source_freshness_ttl_seconds,
            clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if view is None:
        raise HTTPException(status_code=404, detail="Listing not found.")
    return _to_schema(view)
