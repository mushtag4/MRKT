"""Price history service reading append-only PriceObservation records (Phase 03.3)."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, select
from sqlalchemy.orm import Session, joinedload

from app.modules.gifts.models import GiftIdentityModel
from app.modules.marketplaces.models import MarketDataSource
from app.modules.marketplaces.policies import (
    build_mock_filter,
    ensure_utc,
    validate_mock_inclusion,
    validate_supported_currency,
)
from app.modules.pricing.models import PriceObservation

TrendDirection = Literal["UP", "DOWN", "FLAT", "INSUFFICIENT_DATA"]
TrendScope = Literal["LISTING", "IDENTITY_SERIES"]
ChangeCountStatus = Literal["AVAILABLE", "UNAVAILABLE_NO_LISTING_ID"]


@dataclass(frozen=True, slots=True)
class PricePointDTO:
    """Single historical price observation point."""

    observation_id: int
    listing_id: int | None
    price: Decimal
    currency: str
    source_type: str
    observed_at: datetime
    is_test_mock: bool


@dataclass(frozen=True, slots=True)
class SourceHistorySeriesDTO:
    """Per-source price history series for a single (gift_identity, currency)."""

    source_code: str
    source_status: str
    listing_id: int | None
    observation_count: int
    change_count: int | None
    change_count_status: ChangeCountStatus
    min_price: Decimal | None
    max_price: Decimal | None
    latest_price: Decimal | None
    trend: TrendDirection
    trend_scope: TrendScope
    points: list[PricePointDTO]


@dataclass(frozen=True, slots=True)
class PriceHistoryResult:
    """Price history grouped independently by source."""

    gift_identity_id: int
    currency: str
    series_by_source: list[SourceHistorySeriesDTO]


class PriceHistoryService:
    """Queries PriceObservation records separated by source and currency."""

    def get_history(
        self,
        db: Session,
        *,
        gift_identity_id: int,
        currency: str,
        source_code: str | None = None,
        listing_id: int | None = None,
        from_ts: datetime | None = None,
        to_ts: datetime | None = None,
        include_mock: bool = False,
        limit: int = 100,
        app_env: str = "development",
        clock_skew_tolerance_seconds: int = 0,
        now: datetime | None = None,
    ) -> PriceHistoryResult | None:
        """Return historical price series per source without mixing sources or currencies."""
        validate_mock_inclusion(include_mock, app_env)
        normalized_currency = validate_supported_currency(currency)
        if limit < 1 or limit > 500:
            raise ValueError("limit must be between 1 and 500.")

        from_utc = ensure_utc(from_ts) if from_ts is not None else None
        to_utc = ensure_utc(to_ts) if to_ts is not None else None
        if from_utc is not None and to_utc is not None and from_utc > to_utc:
            raise ValueError("from_ts cannot be after to_ts.")

        identity = db.get(GiftIdentityModel, gift_identity_id)
        if identity is None:
            return None

        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        max_allowed_ts = now_utc + timedelta(seconds=clock_skew_tolerance_seconds)

        conditions = [
            PriceObservation.gift_identity_id == gift_identity_id,
            PriceObservation.currency == normalized_currency,
            PriceObservation.observed_at <= max_allowed_ts,
            build_mock_filter(PriceObservation.is_test_mock, include_mock),
        ]
        if source_code:
            conditions.append(MarketDataSource.code == source_code.strip())
        if listing_id is not None:
            conditions.append(PriceObservation.listing_id == listing_id)
        if from_utc is not None:
            conditions.append(PriceObservation.observed_at >= from_utc)
        if to_utc is not None:
            conditions.append(PriceObservation.observed_at <= to_utc)

        stmt = (
            select(PriceObservation)
            .join(PriceObservation.source)
            .options(joinedload(PriceObservation.source))
            .where(and_(*conditions))
            .order_by(PriceObservation.observed_at.asc(), PriceObservation.id.asc())
        )
        rows = list(db.scalars(stmt).all())

        by_source: dict[str, list[PriceObservation]] = defaultdict(list)
        for row in rows:
            by_source[row.source.code].append(row)

        series_list: list[SourceHistorySeriesDTO] = []
        for src_code, src_rows in sorted(by_source.items()):
            limited_rows = src_rows[-limit:] if len(src_rows) > limit else src_rows
            src_status = limited_rows[-1].source.status
            points = [
                PricePointDTO(
                    observation_id=r.id,
                    listing_id=r.listing_id,
                    price=r.price,
                    currency=r.currency,
                    source_type=r.source_type,
                    observed_at=ensure_utc(r.observed_at),
                    is_test_mock=r.is_test_mock,
                )
                for r in limited_rows
            ]

            observation_count = len(points)
            prices = [p.price for p in points]
            min_price = min(prices) if prices else None
            max_price = max(prices) if prices else None
            latest_price = prices[-1] if prices else None

            if listing_id is not None:
                change_count_status: ChangeCountStatus = "AVAILABLE"
                trend_scope: TrendScope = "LISTING"
                change_count: int | None = sum(
                    1
                    for idx in range(1, len(points))
                    if points[idx].price != points[idx - 1].price
                )
            else:
                change_count_status = "UNAVAILABLE_NO_LISTING_ID"
                trend_scope = "IDENTITY_SERIES"
                change_count = None

            if len(prices) < 2:
                trend: TrendDirection = "INSUFFICIENT_DATA"
            elif prices[-1] > prices[0]:
                trend = "UP"
            elif prices[-1] < prices[0]:
                trend = "DOWN"
            else:
                trend = "FLAT"

            series_list.append(
                SourceHistorySeriesDTO(
                    source_code=src_code,
                    source_status=src_status,
                    listing_id=listing_id,
                    observation_count=observation_count,
                    change_count=change_count,
                    change_count_status=change_count_status,
                    min_price=min_price,
                    max_price=max_price,
                    latest_price=latest_price,
                    trend=trend,
                    trend_scope=trend_scope,
                    points=points,
                )
            )

        return PriceHistoryResult(
            gift_identity_id=gift_identity_id,
            currency=normalized_currency,
            series_by_source=series_list,
        )
