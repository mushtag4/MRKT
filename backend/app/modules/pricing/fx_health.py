"""FX Source Health Monitoring helper (P12-T7).

Never reports a provider as HEALTHY merely because an adapter/provider exists.
Combines registry telemetry with actual active snapshot presence for manual_audited.
"""

from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.marketplaces.policies import ensure_utc
from app.modules.pricing.fx_contracts import (
    MANUAL_AUDITED_PROVIDER_CODE,
    FxProviderHealth,
    FxProviderStatus,
    FxRateType,
    FxSnapshotStatus,
)
from app.modules.pricing.fx_registry import FxProviderRegistry
from app.modules.pricing.models import FxRateSnapshot

_SHARED_FX_REGISTRY = FxProviderRegistry()


def get_shared_fx_registry() -> FxProviderRegistry:
    """Return the process-wide FX provider registry."""
    return _SHARED_FX_REGISTRY


class FxHealthMonitor:
    """Reports real operational health for FX providers and manual_audited rates."""

    def __init__(self, registry: FxProviderRegistry | None = None) -> None:
        self._registry = registry or get_shared_fx_registry()

    def get_providers_health(
        self,
        db: Session,
        *,
        now: datetime | None = None,
    ) -> list[FxProviderHealth]:
        """Return observed health for all registered providers plus manual_audited DB state."""
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        results = list(self._registry.get_health())

        if not any(item.provider_code == MANUAL_AUDITED_PROVIDER_CODE for item in results):
            active_count_stmt = select(func.count(FxRateSnapshot.id)).where(
                FxRateSnapshot.provider == MANUAL_AUDITED_PROVIDER_CODE,
                FxRateSnapshot.status == FxSnapshotStatus.ACTIVE.value,
                FxRateSnapshot.effective_from <= now_utc,
                or_(
                    FxRateSnapshot.expires_at.is_(None),
                    FxRateSnapshot.expires_at > now_utc,
                ),
            )
            active_count = int(db.scalar(active_count_stmt) or 0)
            last_updated = db.scalar(
                select(func.max(FxRateSnapshot.fetched_at)).where(
                    FxRateSnapshot.provider == MANUAL_AUDITED_PROVIDER_CODE,
                    FxRateSnapshot.status == FxSnapshotStatus.ACTIVE.value,
                )
            )
            results.append(
                FxProviderHealth(
                    provider_code=MANUAL_AUDITED_PROVIDER_CODE,
                    rate_type=FxRateType.MARKET_RATE,
                    status=(
                        FxProviderStatus.HEALTHY
                        if active_count > 0
                        else FxProviderStatus.UNAVAILABLE
                    ),
                    last_success_at=ensure_utc(last_updated) if last_updated else None,
                    total_requests=active_count,
                    last_error_code=None if active_count > 0 else "FX_RATE_MISSING",
                )
            )

        return results
