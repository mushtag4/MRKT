"""Shared policy helpers for Mock isolation, freshness/TTL, clock skew, and gift identity."""

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum

from sqlalchemy import ColumnElement, or_

from app.modules.gifts.models import GiftIdentityModel
from app.modules.marketplaces.contracts import SUPPORTED_CURRENCIES

PERCENT_QUANT = Decimal("0.01")


class MockInProductionError(ValueError):
    """Raised when include_mock=True is requested in production environment."""


class FreshnessStatus(str, Enum):
    """Freshness classification of a listing or observation."""

    FRESH = "FRESH"
    STALE = "STALE"
    UNKNOWN_FRESHNESS_POLICY = "UNKNOWN_FRESHNESS_POLICY"
    FUTURE_TIMESTAMP = "FUTURE_TIMESTAMP"


class DataOriginState(str, Enum):
    """Explicit operational classification distinguishing LIVE, MOCK, STALE, and FAILED."""

    LIVE = "LIVE"
    MOCK = "MOCK"
    STALE = "STALE"
    FAILED = "FAILED"


def classify_data_origin(
    *,
    is_test_mock: bool | None,
    observed_at: datetime | None,
    source_code: str,
    ttl_map: Mapping[str, int],
    now: datetime,
    last_run_status: str | None = None,
    clock_skew_tolerance_seconds: int = 0,
) -> DataOriginState:
    """Classify a listing or ingestion source strictly into LIVE, MOCK, STALE, or FAILED.

    Precedence:
    1. FAILED: explicit ingestion failure on the latest run.
    2. MOCK: is_test_mock is True or NULL (fail-closed isolation).
    3. STALE: fresh TTL policy exceeded, missing, or timestamp in the future.
    4. LIVE: non-mock record within its configured freshness TTL.
    """
    if last_run_status and last_run_status.strip().upper() == "FAILED":
        return DataOriginState.FAILED
    if is_test_mock is not False:
        return DataOriginState.MOCK
    if observed_at is None:
        return DataOriginState.STALE
    freshness, _ = classify_freshness(
        observed_at=observed_at,
        source_code=source_code,
        ttl_map=ttl_map,
        now=now,
        clock_skew_tolerance_seconds=clock_skew_tolerance_seconds,
    )
    if freshness == FreshnessStatus.FRESH:
        return DataOriginState.LIVE
    return DataOriginState.STALE


def ensure_utc(dt: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def validate_mock_inclusion(include_mock: bool, app_env: str) -> None:
    """Reject include_mock=True when running in production."""
    if include_mock and app_env.strip().lower() == "production":
        raise MockInProductionError("include_mock=True is not allowed in production.")


def build_mock_filter(column: ColumnElement[bool], include_mock: bool) -> ColumnElement[bool]:
    """Build SQLAlchemy filter enforcing Mock Isolation Policy (NULL always excluded)."""
    if include_mock:
        return or_(column.is_(False), column.is_(True))
    return column.is_(False)


def validate_supported_currency(currency: str) -> str:
    """Normalize and validate currency against SUPPORTED_CURRENCIES."""
    normalized = currency.strip().upper()
    if normalized not in SUPPORTED_CURRENCIES:
        raise ValueError(f"Unsupported currency: {currency!r}")
    return normalized


def classify_freshness(
    observed_at: datetime,
    source_code: str,
    ttl_map: Mapping[str, int],
    now: datetime,
    clock_skew_tolerance_seconds: int = 0,
) -> tuple[FreshnessStatus, int]:
    """Classify record freshness and return (FreshnessStatus, age_seconds)."""
    obs_utc = ensure_utc(observed_at)
    now_utc = ensure_utc(now)
    age_seconds = int((now_utc - obs_utc).total_seconds())

    if obs_utc > now_utc + timedelta(seconds=clock_skew_tolerance_seconds):
        return FreshnessStatus.FUTURE_TIMESTAMP, age_seconds

    ttl = ttl_map.get(source_code)
    if ttl is None or ttl <= 0:
        return FreshnessStatus.UNKNOWN_FRESHNESS_POLICY, age_seconds

    if (now_utc - obs_utc) > timedelta(seconds=ttl):
        return FreshnessStatus.STALE, age_seconds

    return FreshnessStatus.FRESH, age_seconds


def is_complete_gift_identity(identity: GiftIdentityModel | None) -> bool:
    """Return True only when Collection, Model, Backdrop, and Symbol are all non-empty."""
    if identity is None or identity.collection is None:
        return False
    parts = (
        identity.collection.name,
        identity.model,
        identity.backdrop,
        identity.symbol,
    )
    return all(isinstance(p, str) and bool(p.strip()) for p in parts)


def quantize_percent(value: Decimal) -> Decimal:
    """Round percentage Decimal using ROUND_HALF_UP to 2 decimal places."""
    return value.quantize(PERCENT_QUANT, rounding=ROUND_HALF_UP)
