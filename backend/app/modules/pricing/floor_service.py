"""Floor price calculation service grouped by (Aggregation Level + Currency + Source)."""

from collections import defaultdict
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
    is_complete_gift_identity,
    validate_mock_inclusion,
    validate_supported_currency,
)

AggregationLevel = Literal["COLLECTION", "MODEL", "BACKDROP", "EXACT_IDENTITY"]
FLOOR_DISCLAIMER = "active_listing_floor_not_realized_sale"


@dataclass(frozen=True, slots=True)
class SourceCurrencyFloorDTO:
    """Lowest eligible active listing price for a single (source, currency)."""

    source_code: str
    currency: str
    floor_price: Decimal
    observed_at: datetime
    listing_id: int
    eligible_count: int
    disclaimer: str = FLOOR_DISCLAIMER


@dataclass(frozen=True, slots=True)
class OverallCurrencyFloorDTO:
    """Optional cross-source minimum for a single currency."""

    currency: str
    floor_price: Decimal
    source_code: str
    observed_at: datetime
    listing_id: int
    disclaimer: str = FLOOR_DISCLAIMER


@dataclass(frozen=True, slots=True)
class FloorPriceResult:
    """Floor price breakdown by (Aggregation Level + Currency + Source)."""

    level: AggregationLevel
    is_exploratory_indicator: bool
    collection: str
    model: str | None
    backdrop: str | None
    symbol: str | None
    floors_by_source_currency: list[SourceCurrencyFloorDTO]
    overall_min_by_currency: list[OverallCurrencyFloorDTO]
    excluded_stale_or_invalid_count: int


def determine_aggregation_level(
    model: str | None,
    backdrop: str | None,
    symbol: str | None,
) -> AggregationLevel:
    """Determine aggregation level from provided attribute filters."""
    if model and backdrop and symbol:
        return "EXACT_IDENTITY"
    if model and backdrop:
        return "BACKDROP"
    if model:
        return "MODEL"
    return "COLLECTION"


class FloorPriceService:
    """Computes active listing floor prices per (Level + Currency + Source)."""

    def get_floors(
        self,
        db: Session,
        *,
        collection: str,
        model: str | None = None,
        backdrop: str | None = None,
        symbol: str | None = None,
        currency: str | None = None,
        source_code: str | None = None,
        include_mock: bool = False,
        app_env: str = "development",
        ttl_map: Mapping[str, int] | None = None,
        clock_skew_tolerance_seconds: int = 0,
        now: datetime | None = None,
    ) -> FloorPriceResult:
        """Compute floor prices per source and currency for the requested level."""
        validate_mock_inclusion(include_mock, app_env)
        if not collection or not collection.strip():
            raise ValueError("collection must be non-empty.")

        normalized_currency = validate_supported_currency(currency) if currency else None
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        effective_ttl = ttl_map or {}
        level = determine_aggregation_level(model, backdrop, symbol)

        conditions = [
            build_mock_filter(MarketListing.is_test_mock, include_mock),
            MarketDataSource.status != SourceStatus.DISABLED.value,
            MarketListing.status == ListingStatus.ACTIVE.value,
            or_(MarketListing.expires_at.is_(None), MarketListing.expires_at > now_utc),
            GiftCollection.name == collection.strip(),
        ]
        if model is not None:
            conditions.append(GiftIdentityModel.model == model)
        if backdrop is not None:
            conditions.append(GiftIdentityModel.backdrop == backdrop)
        if symbol is not None:
            conditions.append(GiftIdentityModel.symbol == symbol)
        if normalized_currency:
            conditions.append(MarketListing.currency == normalized_currency)
        if source_code:
            conditions.append(MarketDataSource.code == source_code.strip())

        stmt = (
            select(MarketListing)
            .join(MarketListing.source)
            .join(MarketListing.gift_identity)
            .join(GiftIdentityModel.collection)
            .options(
                joinedload(MarketListing.source),
                joinedload(MarketListing.gift_identity).joinedload(GiftIdentityModel.collection),
            )
            .where(and_(*conditions))
            .order_by(MarketListing.price.asc(), MarketListing.id.asc())
        )
        rows = list(db.scalars(stmt).all())

        grouped: dict[tuple[str, str], list[MarketListing]] = defaultdict(list)
        excluded_count = 0

        for row in rows:
            if level == "EXACT_IDENTITY" and not is_complete_gift_identity(row.gift_identity):
                excluded_count += 1
                continue
            freshness, _ = classify_freshness(
                observed_at=row.observed_at,
                source_code=row.source.code,
                ttl_map=effective_ttl,
                now=now_utc,
                clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
            )
            if freshness != FreshnessStatus.FRESH:
                excluded_count += 1
                continue
            grouped[(row.source.code, row.currency)].append(row)

        floors_by_source_currency: list[SourceCurrencyFloorDTO] = []
        best_by_currency: dict[str, MarketListing] = {}

        for (src_code, cur), items in sorted(grouped.items()):
            lowest = min(items, key=lambda x: (x.price, x.id))
            floors_by_source_currency.append(
                SourceCurrencyFloorDTO(
                    source_code=src_code,
                    currency=cur,
                    floor_price=lowest.price,
                    observed_at=ensure_utc(lowest.observed_at),
                    listing_id=lowest.id,
                    eligible_count=len(items),
                )
            )
            current_best = best_by_currency.get(cur)
            if current_best is None or (lowest.price, lowest.id) < (
                current_best.price,
                current_best.id,
            ):
                best_by_currency[cur] = lowest

        overall_min_by_currency = [
            OverallCurrencyFloorDTO(
                currency=cur,
                floor_price=item.price,
                source_code=item.source.code,
                observed_at=ensure_utc(item.observed_at),
                listing_id=item.id,
            )
            for cur, item in sorted(best_by_currency.items())
        ]

        return FloorPriceResult(
            level=level,
            is_exploratory_indicator=(level != "EXACT_IDENTITY"),
            collection=collection.strip(),
            model=model,
            backdrop=backdrop,
            symbol=symbol,
            floors_by_source_currency=floors_by_source_currency,
            overall_min_by_currency=overall_min_by_currency,
            excluded_stale_or_invalid_count=excluded_count,
        )
