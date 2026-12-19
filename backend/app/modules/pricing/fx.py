"""Documented, source-attributed FX conversion helper (FR-16).

No hardcoded or synthetic exchange rates are ever permitted as real data.
Cross-currency comparison succeeds ONLY when a fresh, positive, source-attributed
FxRateQuote is explicitly supplied.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from app.modules.marketplaces.policies import ensure_utc
from app.modules.pricing.fx_contracts import (
    FxCurrencyVariant,
    FxRateType,
    FxRegion,
    normalize_fx_currency,
)

AMOUNT_QUANT = Decimal("0.000000001")


class FxConversionError(ValueError):
    """Raised when a cross-currency conversion cannot be performed safely."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class FxRateQuote:
    """Explicit, source-attributed exchange rate quote (backward-compatible with Phase 09)."""

    base_currency: str
    quote_currency: str
    rate: Decimal
    source: str
    observed_at: datetime
    max_age_seconds: int = 300
    rate_type: FxRateType | None = None
    region: FxRegion | None = None
    currency_variant: FxCurrencyVariant | None = None
    quoted_at: datetime | None = None
    fetched_at: datetime | None = None
    effective_from: datetime | None = None
    expires_at: datetime | None = None
    source_reference: str | None = None
    snapshot_id: int | None = None


def convert_currency_amount(
    amount: Decimal,
    *,
    from_currency: str,
    to_currency: str,
    fx_rate: FxRateQuote | None = None,
    now: datetime | None = None,
    clock_skew_tolerance_seconds: int = 0,
) -> Decimal:
    """Convert `amount` using a verified, fresh FxRateQuote or raise FxConversionError."""
    src = normalize_fx_currency(from_currency)
    dst = normalize_fx_currency(to_currency)

    if src == dst:
        return amount

    if fx_rate is None:
        raise FxConversionError(
            "FX_RATE_MISSING",
            f"No documented exchange rate supplied for {src}->{dst}; conversion refused.",
        )

    base = normalize_fx_currency(fx_rate.base_currency)
    quote = normalize_fx_currency(fx_rate.quote_currency)

    if not isinstance(fx_rate.source, str) or not fx_rate.source.strip():
        raise FxConversionError(
            "FX_SOURCE_MISSING",
            "Exchange rate source must be documented and non-empty.",
        )

    if fx_rate.rate is None or fx_rate.rate <= Decimal("0"):
        raise FxConversionError(
            "FX_RATE_INVALID",
            f"Exchange rate must be positive, got {fx_rate.rate!r}.",
        )

    if fx_rate.max_age_seconds <= 0:
        raise FxConversionError(
            "FX_POLICY_INVALID",
            "Exchange rate max_age_seconds must be positive.",
        )

    now_utc = ensure_utc(now or datetime.now(timezone.utc))
    obs_utc = ensure_utc(fx_rate.observed_at)
    if obs_utc > now_utc + timedelta(seconds=clock_skew_tolerance_seconds):
        raise FxConversionError(
            "FX_RATE_FUTURE",
            "Exchange rate timestamp is in the future.",
        )
    if (now_utc - obs_utc) > timedelta(seconds=fx_rate.max_age_seconds):
        raise FxConversionError(
            "FX_RATE_STALE",
            f"Exchange rate for {base}/{quote} is stale.",
        )
    if fx_rate.effective_from is not None:
        eff_utc = ensure_utc(fx_rate.effective_from)
        if eff_utc > now_utc + timedelta(seconds=clock_skew_tolerance_seconds):
            raise FxConversionError(
                "FX_RATE_FUTURE",
                f"Exchange rate for {base}/{quote} is not yet effective.",
            )
    if fx_rate.expires_at is not None:
        exp_utc = ensure_utc(fx_rate.expires_at)
        if exp_utc <= now_utc:
            raise FxConversionError(
                "FX_RATE_STALE",
                f"Exchange rate for {base}/{quote} has expired.",
            )

    if base == src and quote == dst:
        converted = amount * fx_rate.rate
    elif base == dst and quote == src:
        converted = amount / fx_rate.rate
    else:
        raise FxConversionError(
            "FX_PAIR_MISMATCH",
            f"Exchange rate pair {base}/{quote} does not match requested {src}->{dst}.",
        )

    return converted.quantize(AMOUNT_QUANT, rounding=ROUND_HALF_UP)
