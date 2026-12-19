"""Central FX Provider Registry with strict rate_type, region, and variant isolation (P12-T3).

Rules enforced:
- Fallback is ONLY permitted between providers sharing the exact same
  (rate_type, region, currency_variant).
- Never fall back between OFFICIAL_RATE and MARKET_RATE.
- Never fall back between SANA_A and ADEN.
- Never fall back between OLD_NOTES, NEW_NOTES, and None (DEC-12-02).
- No provider reports HEALTHY merely by being registered; health status is
  updated strictly from actual fetch outcomes.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import threading
import time

from app.modules.marketplaces.policies import ensure_utc
from app.modules.pricing.fx_contracts import (
    FxCurrencyVariant,
    FxProviderError,
    FxProviderHealth,
    FxProviderProtocol,
    FxProviderStatus,
    FxRateRecord,
    FxRateRequest,
    FxRateType,
    FxRegion,
    FxRetryPolicy,
)


@dataclass
class _ProviderEntry:
    provider: FxProviderProtocol
    priority: int
    retry_policy: FxRetryPolicy
    enabled: bool
    status: FxProviderStatus
    last_success_at: datetime | None = None
    last_failure_at: datetime | None = None
    last_latency_ms: float | None = None
    consecutive_failures: int = 0
    total_requests: int = 0
    total_errors: int = 0
    timeout_count: int = 0
    stale_rate_count: int = 0
    last_error_code: str | None = None

    def to_health(self) -> FxProviderHealth:
        effective_status = (
            self.status if self.enabled else FxProviderStatus.DISABLED
        )
        return FxProviderHealth(
            provider_code=self.provider.code,
            rate_type=self.provider.rate_type,
            status=effective_status,
            region=self.provider.region,
            currency_variant=self.provider.currency_variant,
            last_success_at=self.last_success_at,
            last_failure_at=self.last_failure_at,
            last_latency_ms=self.last_latency_ms,
            consecutive_failures=self.consecutive_failures,
            total_requests=self.total_requests,
            total_errors=self.total_errors,
            timeout_count=self.timeout_count,
            stale_rate_count=self.stale_rate_count,
            last_error_code=self.last_error_code,
            supported_pairs=tuple(sorted(self.provider.supported_pairs)),
        )


class FxProviderRegistry:
    """Thread-safe registry for FX providers with strict isolation and telemetry."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[str, _ProviderEntry] = {}

    def register(
        self,
        provider: FxProviderProtocol,
        *,
        priority: int = 100,
        retry_policy: FxRetryPolicy | None = None,
        enabled: bool | None = None,
    ) -> None:
        """Register a provider. Never marks it HEALTHY before a real successful call."""
        is_enabled = provider.enabled if enabled is None else enabled
        initial_status = (
            FxProviderStatus.UNAVAILABLE
            if is_enabled
            else FxProviderStatus.DISABLED
        )
        with self._lock:
            self._entries[provider.code] = _ProviderEntry(
                provider=provider,
                priority=priority,
                retry_policy=retry_policy or FxRetryPolicy(),
                enabled=is_enabled,
                status=initial_status,
            )

    def set_enabled(self, provider_code: str, enabled: bool) -> None:
        """Enable or disable a registered provider."""
        with self._lock:
            entry = self._entries.get(provider_code)
            if entry is None:
                raise KeyError(f"Unknown FX provider: {provider_code!r}")
            entry.enabled = enabled
            if not enabled:
                entry.status = FxProviderStatus.DISABLED
            elif entry.status == FxProviderStatus.DISABLED:
                entry.status = FxProviderStatus.UNAVAILABLE

    def get_provider(self, provider_code: str) -> FxProviderProtocol | None:
        """Return a registered provider by code."""
        with self._lock:
            entry = self._entries.get(provider_code)
            return entry.provider if entry is not None else None

    def resolve_candidates(self, request: FxRateRequest) -> list[_ProviderEntry]:
        """Return enabled providers matching exact (rate_type, region, variant, pair)."""
        pair = request.normalized_pair()
        reverse_pair = (pair[1], pair[0])
        with self._lock:
            matches = [
                entry
                for entry in self._entries.values()
                if entry.enabled
                and entry.provider.rate_type == request.rate_type
                and entry.provider.region == request.region
                and entry.provider.currency_variant == request.currency_variant
                and (
                    pair in entry.provider.supported_pairs
                    or reverse_pair in entry.provider.supported_pairs
                )
            ]
        return sorted(matches, key=lambda e: (e.priority, e.provider.code))

    def fetch_rate(
        self,
        request: FxRateRequest,
        *,
        now: datetime | None = None,
    ) -> FxRateRecord:
        """Fetch a rate using only strictly matching providers (no cross-type/region fallback)."""
        candidates = self.resolve_candidates(request)
        if not candidates:
            if request.currency_variant is not None:
                raise FxProviderError(
                    "FX_VARIANT_RATE_MISSING",
                    f"No provider registered for {request.rate_type.value} variant={request.currency_variant.value}.",
                )
            if request.region is not None:
                raise FxProviderError(
                    "FX_REGION_RATE_MISSING",
                    f"No provider registered for {request.rate_type.value} region={request.region.value}.",
                )
            raise FxProviderError(
                "FX_RATE_MISSING",
                f"No enabled provider matches {request.rate_type.value} {request.base_currency}/{request.quote_currency}.",
            )

        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        last_error: FxProviderError | None = None

        for entry in candidates:
            policy = entry.retry_policy
            attempts = max(1, policy.max_retries + 1)
            for attempt in range(attempts):
                start = time.perf_counter()
                try:
                    record = entry.provider.fetch_rate(
                        request,
                        timeout_seconds=policy.timeout_seconds,
                    )
                    latency_ms = (time.perf_counter() - start) * 1000.0
                    # Guard against provider returning mismatched metadata
                    if (
                        record.rate_type != request.rate_type
                        or record.region != request.region
                        or record.currency_variant != request.currency_variant
                    ):
                        raise FxProviderError(
                            "FX_PAIR_INVALID",
                            "Provider returned rate metadata mismatching requested type/region/variant.",
                        )
                    if (
                        record.expires_at is not None
                        and ensure_utc(record.expires_at) <= now_utc
                    ):
                        self._record_failure(
                            entry,
                            now_utc=now_utc,
                            latency_ms=latency_ms,
                            error_code="FX_RATE_STALE",
                            is_stale=True,
                        )
                        last_error = FxProviderError(
                            "FX_RATE_STALE",
                            f"Provider {entry.provider.code} returned an expired rate.",
                        )
                        break

                    self._record_success(entry, now_utc=now_utc, latency_ms=latency_ms)
                    return record
                except FxProviderError as exc:
                    latency_ms = (time.perf_counter() - start) * 1000.0
                    is_timeout = exc.code in {"FX_PROVIDER_TIMEOUT", "TIMEOUT"}
                    is_stale = exc.code == "FX_RATE_STALE"
                    self._record_failure(
                        entry,
                        now_utc=now_utc,
                        latency_ms=latency_ms,
                        error_code=exc.code,
                        is_timeout=is_timeout,
                        is_stale=is_stale,
                    )
                    last_error = exc
                    if not exc.retryable or attempt >= attempts - 1:
                        break
                    if policy.backoff_seconds > 0:
                        time.sleep(policy.backoff_seconds)
                except TimeoutError as exc:
                    latency_ms = (time.perf_counter() - start) * 1000.0
                    self._record_failure(
                        entry,
                        now_utc=now_utc,
                        latency_ms=latency_ms,
                        error_code="FX_PROVIDER_TIMEOUT",
                        is_timeout=True,
                    )
                    last_error = FxProviderError(
                        "FX_PROVIDER_TIMEOUT",
                        f"Provider {entry.provider.code} timed out: {exc}",
                        retryable=True,
                    )
                    if attempt >= attempts - 1:
                        break
                except Exception as exc:
                    latency_ms = (time.perf_counter() - start) * 1000.0
                    self._record_failure(
                        entry,
                        now_utc=now_utc,
                        latency_ms=latency_ms,
                        error_code="FX_PROVIDER_UNAVAILABLE",
                    )
                    last_error = FxProviderError(
                        "FX_PROVIDER_UNAVAILABLE",
                        f"Provider {entry.provider.code} failed: {exc}",
                    )
                    break

        assert last_error is not None
        raise last_error

    def _record_success(
        self,
        entry: _ProviderEntry,
        *,
        now_utc: datetime,
        latency_ms: float,
    ) -> None:
        with self._lock:
            entry.total_requests += 1
            entry.consecutive_failures = 0
            entry.last_success_at = now_utc
            entry.last_latency_ms = round(latency_ms, 2)
            entry.last_error_code = None
            entry.status = (
                FxProviderStatus.HEALTHY
                if entry.enabled
                else FxProviderStatus.DISABLED
            )

    def _record_failure(
        self,
        entry: _ProviderEntry,
        *,
        now_utc: datetime,
        latency_ms: float,
        error_code: str,
        is_timeout: bool = False,
        is_stale: bool = False,
    ) -> None:
        with self._lock:
            entry.total_requests += 1
            entry.total_errors += 1
            entry.consecutive_failures += 1
            entry.last_failure_at = now_utc
            entry.last_latency_ms = round(latency_ms, 2)
            entry.last_error_code = error_code
            if is_timeout:
                entry.timeout_count += 1
            if is_stale:
                entry.stale_rate_count += 1
            if not entry.enabled:
                entry.status = FxProviderStatus.DISABLED
            elif entry.consecutive_failures >= 3:
                entry.status = FxProviderStatus.UNAVAILABLE
            else:
                entry.status = FxProviderStatus.DEGRADED

    def get_health(self, provider_code: str | None = None) -> list[FxProviderHealth]:
        """Return health snapshots for one or all registered providers."""
        with self._lock:
            if provider_code is not None:
                entry = self._entries.get(provider_code)
                return [entry.to_health()] if entry is not None else []
            return [
                entry.to_health()
                for entry in sorted(
                    self._entries.values(), key=lambda e: (e.priority, e.provider.code)
                )
            ]

    def record_external_outcome(
        self,
        provider_code: str,
        *,
        success: bool,
        now: datetime | None = None,
        error_code: str | None = None,
    ) -> None:
        """Update health telemetry for manual/DB-backed providers such as manual_audited."""
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        with self._lock:
            entry = self._entries.get(provider_code)
            if entry is None:
                return
            entry.total_requests += 1
            if success:
                entry.consecutive_failures = 0
                entry.last_success_at = now_utc
                entry.last_error_code = None
                entry.status = (
                    FxProviderStatus.HEALTHY
                    if entry.enabled
                    else FxProviderStatus.DISABLED
                )
            else:
                entry.total_errors += 1
                entry.consecutive_failures += 1
                entry.last_failure_at = now_utc
                entry.last_error_code = error_code
                entry.status = (
                    FxProviderStatus.UNAVAILABLE
                    if entry.consecutive_failures >= 3
                    else FxProviderStatus.DEGRADED
                )
