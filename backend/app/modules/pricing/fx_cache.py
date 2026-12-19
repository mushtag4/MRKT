"""Redis FX rate cache with strict TTL separation (P12-T4, DEC-12-03).

Approved Cache TTLs (Redis cache ONLY — never replaces expires_at or freshness):
- OFFICIAL_RATE: 900 seconds (15 minutes)
- MARKET_RATE:   60 seconds

Safety invariants:
- Separate Redis key per (rate_type, base, quote, region, currency_variant).
- Never cache an expired or non-positive rate.
- Never serve a cached rate whose expires_at <= now or exceeds max_age_seconds.
- Redis unavailability degrades gracefully (returns None) without serving stale data.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import logging

from redis import Redis

from app.core.redis import borrow_redis_client
from app.modules.marketplaces.policies import ensure_utc
from app.modules.pricing.fx_contracts import (
    FX_CACHE_TTL_SECONDS,
    FxCurrencyVariant,
    FxRateRecord,
    FxRateRequest,
    FxRateType,
    FxRegion,
    FxSnapshotStatus,
)

logger = logging.getLogger(__name__)


def _serialize_record(record: FxRateRecord) -> str:
    return json.dumps(
        {
            "snapshot_id": record.snapshot_id,
            "base_currency": record.base_currency,
            "quote_currency": record.quote_currency,
            "rate_value": format(record.rate_value, "f"),
            "rate_type": record.rate_type.value,
            "provider": record.provider,
            "region": record.region.value if record.region is not None else None,
            "currency_variant": (
                record.currency_variant.value
                if record.currency_variant is not None
                else None
            ),
            "source_reference": record.source_reference,
            "quoted_at": ensure_utc(record.quoted_at).isoformat(),
            "fetched_at": ensure_utc(record.fetched_at).isoformat(),
            "effective_from": ensure_utc(record.effective_from).isoformat(),
            "expires_at": (
                ensure_utc(record.expires_at).isoformat()
                if record.expires_at is not None
                else None
            ),
            "status": record.status.value,
        }
    )


def _deserialize_record(raw: str) -> FxRateRecord | None:
    try:
        data = json.loads(raw)
        rate_value = Decimal(str(data["rate_value"]))
        if rate_value <= Decimal("0"):
            return None
        region_raw = data.get("region")
        variant_raw = data.get("currency_variant")
        expires_raw = data.get("expires_at")
        return FxRateRecord(
            snapshot_id=data.get("snapshot_id"),
            base_currency=str(data["base_currency"]),
            quote_currency=str(data["quote_currency"]),
            rate_value=rate_value,
            rate_type=FxRateType(data["rate_type"]),
            provider=str(data["provider"]),
            region=FxRegion(region_raw) if region_raw is not None else None,
            currency_variant=(
                FxCurrencyVariant(variant_raw) if variant_raw is not None else None
            ),
            source_reference=data.get("source_reference"),
            quoted_at=ensure_utc(datetime.fromisoformat(data["quoted_at"])),
            fetched_at=ensure_utc(datetime.fromisoformat(data["fetched_at"])),
            effective_from=ensure_utc(datetime.fromisoformat(data["effective_from"])),
            expires_at=(
                ensure_utc(datetime.fromisoformat(expires_raw))
                if expires_raw is not None
                else None
            ),
            status=FxSnapshotStatus(data["status"]),
        )
    except Exception:
        return None


class FxRateCache:
    """Isolated Redis cache for validated FX rate snapshots."""

    def __init__(self, redis_client: Redis | None = None) -> None:
        self._redis = redis_client

    def get(
        self,
        request: FxRateRequest,
        *,
        now: datetime | None = None,
    ) -> FxRateRecord | None:
        """Return cached FX record only if valid, unexpired, and within freshness policy."""
        key = request.cache_key()
        try:
            with borrow_redis_client(self._redis) as client:
                raw = client.get(key)
        except Exception:
            logger.warning("FX cache read unavailable; falling back to database.")
            return None

        if not raw:
            return None

        record = _deserialize_record(raw)
        if record is None:
            self.invalidate(request)
            return None

        # Verify strict key match to prevent cross-type/region/variant confusion
        if (
            record.rate_type != request.rate_type
            or record.region != request.region
            or record.currency_variant != request.currency_variant
        ):
            self.invalidate(request)
            return None

        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        # DEC-12-03: Cache TTL NEVER overrides expires_at or freshness policy.
        if record.expires_at is not None and ensure_utc(record.expires_at) <= now_utc:
            self.invalidate(request)
            return None
        if ensure_utc(record.effective_from) > now_utc:
            return None
        if request.max_age_seconds is not None and request.max_age_seconds > 0:
            if (now_utc - ensure_utc(record.quoted_at)) > timedelta(
                seconds=request.max_age_seconds
            ):
                return None

        return record

    def set(
        self,
        request: FxRateRequest,
        record: FxRateRecord,
        *,
        now: datetime | None = None,
    ) -> bool:
        """Cache a valid, unexpired FX rate record using DEC-12-03 Cache TTL."""
        if record.rate_value is None or record.rate_value <= Decimal("0"):
            return False
        if record.status != FxSnapshotStatus.ACTIVE:
            return False

        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        if record.expires_at is not None and ensure_utc(record.expires_at) <= now_utc:
            return False

        base_ttl = FX_CACHE_TTL_SECONDS[request.rate_type]
        effective_ttl = base_ttl
        if record.expires_at is not None:
            remaining = int((ensure_utc(record.expires_at) - now_utc).total_seconds())
            if remaining <= 0:
                return False
            effective_ttl = min(base_ttl, remaining)

        key = request.cache_key()
        try:
            with borrow_redis_client(self._redis) as client:
                client.setex(key, effective_ttl, _serialize_record(record))
            return True
        except Exception:
            logger.warning("FX cache write unavailable; continuing without caching.")
            return False

    def invalidate(self, request: FxRateRequest) -> None:
        """Remove a specific FX cache key safely."""
        key = request.cache_key()
        try:
            with borrow_redis_client(self._redis) as client:
                client.delete(key)
        except Exception:
            logger.warning("FX cache invalidation failed.")
