"""Canonical contracts and interfaces for marketplace adapters.

All monetary values use Decimal (never float) per NFR-08.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum

SUPPORTED_CURRENCIES: frozenset[str] = frozenset({"TON", "STARS", "GRAM"})


class IntegrationStatus(str, Enum):
    """Feasibility / approval state of an external integration."""

    READY = "READY"
    NEEDS_APPROVAL = "NEEDS_APPROVAL"
    BLOCKED = "BLOCKED"


class ListingStatus(str, Enum):
    """Availability state of a marketplace listing."""

    ACTIVE = "ACTIVE"
    SOLD = "SOLD"
    EXPIRED = "EXPIRED"
    UNAVAILABLE = "UNAVAILABLE"


class IntegrationNotApprovedError(RuntimeError):
    """Raised when attempting to call an unapproved or non-public integration."""


class ReadOnlySourceError(RuntimeError):
    """Raised when attempting a write/purchase operation on a read-only source."""


def parse_observed_at(raw_value: str | None) -> datetime:
    """Parse an ISO-8601 timestamp into a timezone-aware UTC datetime."""
    if not raw_value:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(raw_value)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _validate_price_and_currency(
    price: Decimal,
    currency: str,
    fees: Decimal | None = None,
) -> str:
    if isinstance(price, float) or not isinstance(price, Decimal):
        raise TypeError("price must be a Decimal, never float.")
    if price <= Decimal("0"):
        raise ValueError("price must be strictly positive.")
    if fees is not None:
        if isinstance(fees, float) or not isinstance(fees, Decimal):
            raise TypeError("fees must be a Decimal, never float.")
        if fees < Decimal("0"):
            raise ValueError("fees cannot be negative.")
    normalized_currency = currency.strip().upper()
    if normalized_currency not in SUPPORTED_CURRENCIES:
        raise ValueError(f"Unsupported currency: {currency!r}")
    return normalized_currency


@dataclass(frozen=True, slots=True)
class GiftIdentity:
    """Normalized collectible gift identity across marketplaces."""

    collection: str
    model: str | None = None
    backdrop: str | None = None
    symbol: str | None = None
    gift_number: int | None = None

    def __post_init__(self) -> None:
        if not self.collection or not self.collection.strip():
            raise ValueError("collection must be a non-empty string.")

    def matches_attributes(self, other: "GiftIdentity") -> bool:
        """Return True only when collection, model, backdrop, and symbol match (FR-09)."""
        return (
            self.collection == other.collection
            and self.model == other.model
            and self.backdrop == other.backdrop
            and self.symbol == other.symbol
        )


@dataclass(frozen=True, slots=True)
class MarketListingDTO:
    """Normalized active or historical listing from a marketplace."""

    market: str
    listing_id: str
    gift: GiftIdentity
    price: Decimal
    currency: str
    observed_at: datetime
    status: ListingStatus = ListingStatus.ACTIVE
    fees: Decimal | None = None
    expires_at: datetime | None = None
    is_test_mock: bool = False
    telegram_gift_id: int | None = None
    telegram_emoji: str | None = None
    raw_attributes: list[dict[str, object]] | None = None

    def __post_init__(self) -> None:
        if not self.market.strip() or not self.listing_id.strip():
            raise ValueError("market and listing_id must be non-empty.")
        normalized = _validate_price_and_currency(self.price, self.currency, self.fees)
        object.__setattr__(self, "currency", normalized)

    def is_available(self, now: datetime | None = None) -> bool:
        """Return True only if listing is ACTIVE and not expired."""
        if self.status != ListingStatus.ACTIVE:
            return False
        if self.expires_at is None:
            return True
        ref = now or datetime.now(timezone.utc)
        return self.expires_at > ref

    def is_stale(self, ttl_seconds: int, now: datetime | None = None) -> bool:
        """Return True if observed_at is older than ttl_seconds (NFR-07 / T-05)."""
        if ttl_seconds < 0:
            raise ValueError("ttl_seconds must be non-negative.")
        ref = now or datetime.now(timezone.utc)
        return (ref - self.observed_at) > timedelta(seconds=ttl_seconds)


@dataclass(frozen=True, slots=True)
class PriceObservationDTO:
    """Normalized floor/reference price observation."""

    market: str
    gift: GiftIdentity
    price: Decimal
    currency: str
    observed_at: datetime
    source_type: str  # e.g. "floor", "resale_listing"
    is_test_mock: bool = False

    def __post_init__(self) -> None:
        if not self.market.strip():
            raise ValueError("market must be non-empty.")
        normalized = _validate_price_and_currency(self.price, self.currency)
        object.__setattr__(self, "currency", normalized)

    def is_stale(self, ttl_seconds: int, now: datetime | None = None) -> bool:
        """Return True if observed_at is older than ttl_seconds (NFR-07 / T-05)."""
        if ttl_seconds < 0:
            raise ValueError("ttl_seconds must be non-negative.")
        ref = now or datetime.now(timezone.utc)
        return (ref - self.observed_at) > timedelta(seconds=ttl_seconds)


class MarketplaceReadAdapter(ABC):
    """Abstract read-only contract for all market data adapters."""

    market_name: str
    integration_status: IntegrationStatus

    @abstractmethod
    def fetch_listings(self, collection: str) -> list[MarketListingDTO]:
        """Fetch active listings for a given collection."""

    @abstractmethod
    def fetch_floor_prices(self, collection: str) -> list[PriceObservationDTO]:
        """Fetch floor price observations for a given collection."""


class MarketplaceExecutionAdapter(ABC):
    """Abstract purchase contract; separated from read adapters for safety."""

    @abstractmethod
    def execute_purchase(
        self,
        listing_id: str,
        max_price: Decimal,
        currency: str,
    ) -> dict:
        """Execute a purchase only when officially authorized and approved."""
