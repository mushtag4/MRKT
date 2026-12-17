"""Query service for active, filtered, paginated market listings (Phase 03.3)."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, joinedload

from app.modules.gifts.models import GiftCollection, GiftIdentityModel
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.contracts import ListingStatus
from app.modules.marketplaces.models import MarketDataSource, SourceStatus
from app.modules.marketplaces.policies import (
    FreshnessStatus,
    build_mock_filter,
    classify_freshness,
    ensure_utc,
    validate_mock_inclusion,
    validate_supported_currency,
)


@dataclass(frozen=True, slots=True)
class ListingView:
    """Read-only listing projection with computed freshness metadata."""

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


@dataclass(frozen=True, slots=True)
class PaginatedListingsResult:
    """Paginated listing query result."""

    items: list[ListingView]
    total: int
    page: int
    page_size: int


def to_listing_view(
    row: MarketListing,
    ttl_map: Mapping[str, int],
    now_utc: datetime,
    clock_skew_tolerance_seconds: int = 0,
) -> ListingView:
    """Convert ORM MarketListing (with loaded source and gift_identity) to ListingView."""
    freshness, age_seconds = classify_freshness(
        observed_at=row.observed_at,
        source_code=row.source.code,
        ttl_map=ttl_map,
        now=now_utc,
        clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
    )
    return ListingView(
        id=row.id,
        source_code=row.source.code,
        source_status=row.source.status,
        external_listing_id=row.external_listing_id,
        gift_identity_id=row.gift_identity_id,
        collection=row.gift_identity.collection.name,
        model=row.gift_identity.model,
        backdrop=row.gift_identity.backdrop,
        symbol=row.gift_identity.symbol,
        gift_number=row.gift_number,
        price=row.price,
        currency=row.currency,
        fees=row.fees,
        status=row.status,
        observed_at=ensure_utc(row.observed_at),
        expires_at=ensure_utc(row.expires_at) if row.expires_at is not None else None,
        is_test_mock=row.is_test_mock,
        freshness_status=freshness,
        age_seconds=age_seconds,
    )


class ListingsQueryService:
    """Read-only query service for MarketListing records."""

    def list_listings(
        self,
        db: Session,
        *,
        collection: str | None = None,
        model: str | None = None,
        backdrop: str | None = None,
        symbol: str | None = None,
        source_code: str | None = None,
        currency: str | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        status: ListingStatus = ListingStatus.ACTIVE,
        include_stale: bool = False,
        include_mock: bool = False,
        sort_by: Literal["price", "observed_at"] = "price",
        sort_order: Literal["asc", "desc"] = "asc",
        page: int = 1,
        page_size: int = 20,
        app_env: str = "development",
        ttl_map: Mapping[str, int] | None = None,
        clock_skew_tolerance_seconds: int = 0,
        now: datetime | None = None,
    ) -> PaginatedListingsResult:
        """Query market listings with filtering, freshness enforcement, and stable pagination."""
        validate_mock_inclusion(include_mock, app_env)
        if page < 1:
            raise ValueError("page must be >= 1.")
        if page_size < 1 or page_size > 100:
            raise ValueError("page_size must be between 1 and 100.")
        if min_price is not None and min_price <= Decimal("0"):
            raise ValueError("min_price must be positive.")
        if max_price is not None and max_price <= Decimal("0"):
            raise ValueError("max_price must be positive.")
        if min_price is not None and max_price is not None and min_price > max_price:
            raise ValueError("min_price cannot exceed max_price.")

        normalized_currency = validate_supported_currency(currency) if currency else None
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        effective_ttl = ttl_map or {}

        stmt = (
            select(MarketListing)
            .join(MarketListing.source)
            .join(MarketListing.gift_identity)
            .join(GiftIdentityModel.collection)
            .options(
                joinedload(MarketListing.source),
                joinedload(MarketListing.gift_identity).joinedload(GiftIdentityModel.collection),
            )
        )

        conditions = [
            build_mock_filter(MarketListing.is_test_mock, include_mock),
            MarketDataSource.status != SourceStatus.DISABLED.value,
            MarketListing.status == status.value,
        ]
        if status == ListingStatus.ACTIVE:
            conditions.append(
                or_(MarketListing.expires_at.is_(None), MarketListing.expires_at > now_utc)
            )
        if collection:
            conditions.append(GiftCollection.name == collection.strip())
        if model is not None:
            conditions.append(GiftIdentityModel.model == model)
        if backdrop is not None:
            conditions.append(GiftIdentityModel.backdrop == backdrop)
        if symbol is not None:
            conditions.append(GiftIdentityModel.symbol == symbol)
        if source_code:
            conditions.append(MarketDataSource.code == source_code.strip())
        if normalized_currency:
            conditions.append(MarketListing.currency == normalized_currency)
        if min_price is not None:
            conditions.append(MarketListing.price >= min_price)
        if max_price is not None:
            conditions.append(MarketListing.price <= max_price)

        order_col = (
            MarketListing.price if sort_by == "price" else MarketListing.observed_at
        )
        if sort_order == "desc":
            order_clauses = (order_col.desc(), MarketListing.id.desc())
        else:
            order_clauses = (order_col.asc(), MarketListing.id.asc())

        rows = list(db.scalars(stmt.where(and_(*conditions)).order_by(*order_clauses)).all())

        eligible: list[ListingView] = []
        allowed_freshness = (
            {FreshnessStatus.FRESH, FreshnessStatus.STALE}
            if include_stale
            else {FreshnessStatus.FRESH}
        )
        for row in rows:
            view = to_listing_view(
                row,
                ttl_map=effective_ttl,
                now_utc=now_utc,
                clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
            )
            if view.freshness_status in allowed_freshness:
                eligible.append(view)

        total = len(eligible)
        start = (page - 1) * page_size
        end = start + page_size
        return PaginatedListingsResult(
            items=eligible[start:end],
            total=total,
            page=page,
            page_size=page_size,
        )

    def get_listing_by_id(
        self,
        db: Session,
        listing_id: int,
        *,
        include_mock: bool = False,
        app_env: str = "development",
        ttl_map: Mapping[str, int] | None = None,
        clock_skew_tolerance_seconds: int = 0,
        now: datetime | None = None,
    ) -> ListingView | None:
        """Fetch a single listing by ID respecting Mock Isolation Policy."""
        validate_mock_inclusion(include_mock, app_env)
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        effective_ttl = ttl_map or {}

        stmt = (
            select(MarketListing)
            .where(
                MarketListing.id == listing_id,
                build_mock_filter(MarketListing.is_test_mock, include_mock),
            )
            .options(
                joinedload(MarketListing.source),
                joinedload(MarketListing.gift_identity).joinedload(GiftIdentityModel.collection),
            )
        )
        row = db.scalar(stmt)
        if row is None:
            return None
        return to_listing_view(
            row,
            ttl_map=effective_ttl,
            now_utc=now_utc,
            clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
        )
