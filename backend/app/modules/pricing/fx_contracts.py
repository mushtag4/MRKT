"""Frozen FX contracts, DTOs, enums, error codes, and Provider Protocol (P12-T2).

This module is the single shared contract source for Phase 12 (FX Foundation).
All approved owner decisions are locked here:
- DEC-10-06: Strict separation between OFFICIAL_RATE and MARKET_RATE.
- DEC-11-01: MARKET_RATE uses Manual Audited Entry (provider='manual_audited').
- DEC-11-02: Hybrid data model (fx_rate_snapshots + fx_transaction_links).
- DEC-11-03: Strict separation between SANA_A and ADEN regions.
- DEC-12-01: Dual-Control = NO (RBAC + AuditLog + immutability remain mandatory).
- DEC-12-02: currency_variant is OPTIONAL (never auto-inferred).
- DEC-12-03: Cache TTL = 900s (OFFICIAL_RATE) / 60s (MARKET_RATE), strictly separate
  from expires_at, provider freshness, and rate validity.
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Protocol, runtime_checkable

from app.modules.marketplaces.contracts import SUPPORTED_CURRENCIES

MANUAL_AUDITED_PROVIDER_CODE = "manual_audited"

FX_FIAT_CURRENCIES: frozenset[str] = frozenset({"USD", "SAR", "YER"})
FX_SUPPORTED_CURRENCIES: frozenset[str] = SUPPORTED_CURRENCIES | FX_FIAT_CURRENCIES


class FxRateType(str, Enum):
    """Independent exchange rate classification (DEC-10-06)."""

    OFFICIAL_RATE = "OFFICIAL_RATE"
    MARKET_RATE = "MARKET_RATE"


class FxRegion(str, Enum):
    """Strict regional market separation for YER rates (DEC-11-03)."""

    SANA_A = "SANA_A"
    ADEN = "ADEN"


class FxCurrencyVariant(str, Enum):
    """Optional banknote series classification for YER MARKET_RATE (DEC-12-02)."""

    OLD_NOTES = "OLD_NOTES"
    NEW_NOTES = "NEW_NOTES"


class FxSnapshotStatus(str, Enum):
    """Lifecycle status of an fx_rate_snapshots record."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    ACTIVE = "ACTIVE"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    SUPERSEDED = "SUPERSEDED"


class FxProviderStatus(str, Enum):
    """Observed operational status of an FX provider (never HEALTHY by default)."""

    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    UNAVAILABLE = "UNAVAILABLE"
    DISABLED = "DISABLED"


class FxTransactionType(str, Enum):
    """Supported transaction types linked via fx_transaction_links."""

    DRY_RUN = "DRY_RUN"
    PURCHASE = "PURCHASE"
    TRANSFER = "TRANSFER"
    LEDGER = "LEDGER"


class FxLinkPurpose(str, Enum):
    """Purpose of linking an FX rate snapshot to a transaction."""

    COMPARISON = "COMPARISON"
    COST = "COST"
    ROI = "ROI"
    SETTLEMENT = "SETTLEMENT"


# DEC-12-03: Cache TTL ONLY — never replaces expires_at or freshness policy.
FX_CACHE_TTL_SECONDS: dict[FxRateType, int] = {
    FxRateType.OFFICIAL_RATE: 900,  # 15 minutes
    FxRateType.MARKET_RATE: 60,     # 60 seconds
}


class FxProviderError(RuntimeError):
    """Raised when an FX provider or registry cannot fulfill a rate request."""

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        self.code = code
        self.retryable = retryable
        super().__init__(message)


def normalize_fx_currency(currency: str) -> str:
    """Normalize and validate currency against FX_SUPPORTED_CURRENCIES."""
    if not isinstance(currency, str):
        raise ValueError(f"Unsupported FX currency: {currency!r}")
    normalized = currency.strip().upper()
    if normalized not in FX_SUPPORTED_CURRENCIES:
        raise ValueError(f"Unsupported FX currency: {currency!r}")
    return normalized


@dataclass(frozen=True, slots=True)
class FxRetryPolicy:
    """Timeout and retry policy for external FX providers."""

    timeout_seconds: float = 5.0
    max_retries: int = 1
    backoff_seconds: float = 0.2


@dataclass(frozen=True, slots=True)
class FxRateRequest:
    """Normalized lookup key for an FX rate request (no cross-type/region fallback)."""

    rate_type: FxRateType
    base_currency: str
    quote_currency: str
    region: FxRegion | None = None
    currency_variant: FxCurrencyVariant | None = None
    max_age_seconds: int | None = None

    def normalized_pair(self) -> tuple[str, str]:
        """Return validated uppercase (base, quote) pair."""
        return (
            normalize_fx_currency(self.base_currency),
            normalize_fx_currency(self.quote_currency),
        )

    def cache_key(self) -> str:
        """Build isolated Redis key per (rate_type, base, quote, region, variant)."""
        base, quote = self.normalized_pair()
        region_part = self.region.value if self.region is not None else "NONE"
        variant_part = (
            self.currency_variant.value if self.currency_variant is not None else "NONE"
        )
        return f"fx:{self.rate_type.value}:{base}:{quote}:{region_part}:{variant_part}"


@dataclass(frozen=True, slots=True)
class FxRateRecord:
    """Canonical FX rate record shared between providers, DB snapshots, cache, and services."""

    base_currency: str
    quote_currency: str
    rate_value: Decimal
    rate_type: FxRateType
    provider: str
    quoted_at: datetime
    fetched_at: datetime
    effective_from: datetime
    expires_at: datetime | None = None
    region: FxRegion | None = None
    currency_variant: FxCurrencyVariant | None = None
    source_reference: str | None = None
    status: FxSnapshotStatus = FxSnapshotStatus.PENDING
    snapshot_id: int | None = None
    supersedes_snapshot_id: int | None = None
    created_by: int | None = None
    approved_by: int | None = None
    rejection_reason: str | None = None


@dataclass(frozen=True, slots=True)
class FxProviderHealth:
    """Health telemetry snapshot for a registered FX provider."""

    provider_code: str
    rate_type: FxRateType
    status: FxProviderStatus
    region: FxRegion | None = None
    currency_variant: FxCurrencyVariant | None = None
    last_success_at: datetime | None = None
    last_failure_at: datetime | None = None
    last_latency_ms: float | None = None
    consecutive_failures: int = 0
    total_requests: int = 0
    total_errors: int = 0
    timeout_count: int = 0
    stale_rate_count: int = 0
    last_error_code: str | None = None
    supported_pairs: tuple[tuple[str, str], ...] = field(default_factory=tuple)


@runtime_checkable
class FxProviderProtocol(Protocol):
    """Contract implemented by all FX providers (manual or automated)."""

    @property
    def code(self) -> str: ...

    @property
    def rate_type(self) -> FxRateType: ...

    @property
    def enabled(self) -> bool: ...

    @property
    def region(self) -> FxRegion | None: ...

    @property
    def currency_variant(self) -> FxCurrencyVariant | None: ...

    @property
    def supported_pairs(self) -> frozenset[tuple[str, str]]: ...

    def fetch_rate(
        self,
        request: FxRateRequest,
        *,
        timeout_seconds: float,
    ) -> FxRateRecord: ...
