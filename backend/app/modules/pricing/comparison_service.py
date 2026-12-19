"""Cross-market reference comparison service (Phase 03.3)."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, joinedload

from app.modules.gifts.models import GiftIdentityModel
from app.modules.listings.models import MarketListing
from app.modules.listings.query_service import ListingView, to_listing_view
from app.modules.marketplaces.contracts import ListingStatus
from app.modules.marketplaces.models import MarketDataSource, SourceStatus
from app.modules.marketplaces.policies import (
    FreshnessStatus,
    build_mock_filter,
    classify_freshness,
    ensure_utc,
    is_complete_gift_identity,
    quantize_percent,
    validate_mock_inclusion,
)
from app.modules.pricing.fx import FxConversionError, FxRateQuote, convert_currency_amount

ComparisonStatus = Literal[
    "COMPARABLE",
    "CURRENCY_MISMATCH",
    "NO_REFERENCE_DATA",
    "CANDIDATE_STALE",
    "PARTIAL_ATTRIBUTES",
    "UNKNOWN_FRESHNESS_POLICY",
    "FUTURE_TIMESTAMP",
    "CANDIDATE_UNAVAILABLE",
]


@dataclass(frozen=True, slots=True)
class CrossMarketComparisonResult:
    """Result of comparing a candidate listing against other sources."""

    candidate_listing: ListingView
    reference_listing: ListingView | None
    reference_price: Decimal | None
    price_diff: Decimal | None
    discount_pct: Decimal | None
    currency: str
    status: ComparisonStatus
    warnings: list[str] = field(default_factory=list)
    fx_snapshot_id: int | None = None


class CrossMarketComparisonService:
    """Compares a candidate listing (by listing_id) against distinct sources."""

    def compare_listing(
        self,
        db: Session,
        *,
        listing_id: int,
        reference_sources: list[str] | None = None,
        include_mock: bool = False,
        app_env: str = "development",
        ttl_map: Mapping[str, int] | None = None,
        clock_skew_tolerance_seconds: int = 0,
        now: datetime | None = None,
        fx_rate: FxRateQuote | None = None,
    ) -> CrossMarketComparisonResult | None:
        """Compare candidate listing_id against fresh, exact-matched, distinct-source listings."""
        validate_mock_inclusion(include_mock, app_env)
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        effective_ttl = ttl_map or {}

        candidate_stmt = (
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
        candidate_row = db.scalar(candidate_stmt)
        if candidate_row is None:
            return None

        candidate_view = to_listing_view(
            candidate_row,
            ttl_map=effective_ttl,
            now_utc=now_utc,
            clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
        )

        # Pre-checks on candidate C
        is_expired = (
            candidate_row.expires_at is not None
            and ensure_utc(candidate_row.expires_at) <= now_utc
        )
        if (
            candidate_row.status != ListingStatus.ACTIVE.value
            or is_expired
            or candidate_row.source.status == SourceStatus.DISABLED.value
        ):
            return CrossMarketComparisonResult(
                candidate_listing=candidate_view,
                reference_listing=None,
                reference_price=None,
                price_diff=None,
                discount_pct=None,
                currency=candidate_view.currency,
                status="CANDIDATE_UNAVAILABLE",
                warnings=["Candidate listing is inactive, expired, or from a disabled source."],
            )

        if candidate_view.freshness_status == FreshnessStatus.FUTURE_TIMESTAMP:
            return CrossMarketComparisonResult(
                candidate_listing=candidate_view,
                reference_listing=None,
                reference_price=None,
                price_diff=None,
                discount_pct=None,
                currency=candidate_view.currency,
                status="FUTURE_TIMESTAMP",
                warnings=["Candidate observed_at is in the future (CLOCK_SKEW_TOLERANCE_SECONDS=0)."],
            )

        if candidate_view.freshness_status == FreshnessStatus.UNKNOWN_FRESHNESS_POLICY:
            return CrossMarketComparisonResult(
                candidate_listing=candidate_view,
                reference_listing=None,
                reference_price=None,
                price_diff=None,
                discount_pct=None,
                currency=candidate_view.currency,
                status="UNKNOWN_FRESHNESS_POLICY",
                warnings=["Candidate source has no configured freshness TTL."],
            )

        if candidate_view.freshness_status == FreshnessStatus.STALE:
            return CrossMarketComparisonResult(
                candidate_listing=candidate_view,
                reference_listing=None,
                reference_price=None,
                price_diff=None,
                discount_pct=None,
                currency=candidate_view.currency,
                status="CANDIDATE_STALE",
                warnings=["Candidate listing exceeded its source freshness TTL."],
            )

        if not is_complete_gift_identity(candidate_row.gift_identity):
            return CrossMarketComparisonResult(
                candidate_listing=candidate_view,
                reference_listing=None,
                reference_price=None,
                price_diff=None,
                discount_pct=None,
                currency=candidate_view.currency,
                status="PARTIAL_ATTRIBUTES",
                warnings=["Gift identity is missing one or more required attributes (Collection, Model, Backdrop, Symbol)."],
            )

        # Search eligible reference listings from DIFFERENT sources
        ref_conditions = [
            build_mock_filter(MarketListing.is_test_mock, include_mock),
            MarketListing.gift_identity_id == candidate_row.gift_identity_id,
            MarketListing.id != candidate_row.id,
            MarketListing.source_id != candidate_row.source_id,
            MarketDataSource.status != SourceStatus.DISABLED.value,
            MarketListing.status == ListingStatus.ACTIVE.value,
            or_(MarketListing.expires_at.is_(None), MarketListing.expires_at > now_utc),
        ]
        if reference_sources:
            ref_conditions.append(MarketDataSource.code.in_(reference_sources))

        ref_stmt = (
            select(MarketListing)
            .join(MarketListing.source)
            .options(
                joinedload(MarketListing.source),
                joinedload(MarketListing.gift_identity).joinedload(GiftIdentityModel.collection),
            )
            .where(and_(*ref_conditions))
            .order_by(MarketListing.price.asc(), MarketListing.id.asc())
        )
        ref_rows = list(db.scalars(ref_stmt).all())

        same_currency_refs: list[ListingView] = []
        other_currency_refs: list[ListingView] = []
        for ref_row in ref_rows:
            freshness, _ = classify_freshness(
                observed_at=ref_row.observed_at,
                source_code=ref_row.source.code,
                ttl_map=effective_ttl,
                now=now_utc,
                clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
            )
            if freshness != FreshnessStatus.FRESH:
                continue
            ref_view = to_listing_view(
                ref_row,
                ttl_map=effective_ttl,
                now_utc=now_utc,
                clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
            )
            if ref_view.currency == candidate_view.currency:
                same_currency_refs.append(ref_view)
            else:
                other_currency_refs.append(ref_view)

        if same_currency_refs:
            best_ref = min(same_currency_refs, key=lambda x: (x.price, x.id))
            price_diff = best_ref.price - candidate_view.price
            discount_pct = quantize_percent(
                (price_diff / best_ref.price) * Decimal("100")
            )
            return CrossMarketComparisonResult(
                candidate_listing=candidate_view,
                reference_listing=best_ref,
                reference_price=best_ref.price,
                price_diff=price_diff,
                discount_pct=discount_pct,
                currency=candidate_view.currency,
                status="COMPARABLE",
                warnings=[],
            )

        if other_currency_refs:
            fx_errors: list[str] = []
            if fx_rate is not None:
                converted_candidates: list[tuple[Decimal, ListingView]] = []
                for ref_view in other_currency_refs:
                    try:
                        converted_price = convert_currency_amount(
                            ref_view.price,
                            from_currency=ref_view.currency,
                            to_currency=candidate_view.currency,
                            fx_rate=fx_rate,
                            now=now_utc,
                            clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
                        )
                        converted_candidates.append((converted_price, ref_view))
                    except FxConversionError as exc:
                        fx_errors.append(f"{exc.code}: {exc}")
                if converted_candidates:
                    converted_ref_price, best_ref = min(
                        converted_candidates, key=lambda pair: (pair[0], pair[1].id)
                    )
                    price_diff = converted_ref_price - candidate_view.price
                    discount_pct = quantize_percent(
                        (price_diff / converted_ref_price) * Decimal("100")
                    )
                    return CrossMarketComparisonResult(
                        candidate_listing=candidate_view,
                        reference_listing=best_ref,
                        reference_price=converted_ref_price,
                        price_diff=price_diff,
                        discount_pct=discount_pct,
                        currency=candidate_view.currency,
                        status="COMPARABLE",
                        warnings=[
                            f"FX converted from {best_ref.currency} to {candidate_view.currency} via documented source '{fx_rate.source}'."
                        ],
                        fx_snapshot_id=fx_rate.snapshot_id,
                    )
            return CrossMarketComparisonResult(
                candidate_listing=candidate_view,
                reference_listing=None,
                reference_price=None,
                price_diff=None,
                discount_pct=None,
                currency=candidate_view.currency,
                status="CURRENCY_MISMATCH",
                warnings=(
                    fx_errors
                    if fx_errors
                    else ["Matching reference listings exist only in other currencies; documented FX rate is required."]
                ),
            )

        return CrossMarketComparisonResult(
            candidate_listing=candidate_view,
            reference_listing=None,
            reference_price=None,
            price_diff=None,
            discount_pct=None,
            currency=candidate_view.currency,
            status="NO_REFERENCE_DATA",
            warnings=["No fresh matching reference listings found in other sources."],
        )
