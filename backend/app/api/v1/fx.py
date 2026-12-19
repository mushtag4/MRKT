"""REST API Router & Pydantic Schemas for Phase 12 FX Foundation (P12-T5, P12-T7).

All endpoints enforce:
- Bearer JWT + RBAC (`require_roles`)
- `ConfigDict(extra="forbid")` on request bodies
- Mandatory `AuditService.log_event` on submit/approve/reject via `FxRateService`
- DEC-12-01: Dual-Control = NO (ADMIN may approve own submitted rate)
- DEC-12-02: currency_variant is OPTIONAL (never auto-inferred)
- DEC-12-03: Cache TTL (900s/60s) separate from expires_at and freshness
"""

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_serializer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import get_client_ip, require_roles
from app.modules.pricing.fx_contracts import (
    FX_CACHE_TTL_SECONDS,
    FxCurrencyVariant,
    FxLinkPurpose,
    FxProviderHealth,
    FxProviderStatus,
    FxRateRecord,
    FxRateRequest,
    FxRateType,
    FxRegion,
    FxSnapshotStatus,
    FxTransactionType,
)
from app.modules.pricing.fx_health import FxHealthMonitor
from app.modules.pricing.fx_service import FxRateService, FxServiceError
from app.modules.users.models import User

router = APIRouter(prefix="/fx", tags=["fx"])


def get_fx_rate_service() -> FxRateService:
    """FastAPI dependency returning FxRateService."""
    return FxRateService()


def get_fx_health_monitor() -> FxHealthMonitor:
    """FastAPI dependency returning FxHealthMonitor."""
    return FxHealthMonitor()


class SubmitMarketRateRequest(BaseModel):
    """Payload for submitting a manual audited MARKET_RATE (DEC-11-01, DEC-12-02)."""

    model_config = ConfigDict(extra="forbid")

    base_currency: str = Field(..., min_length=2, max_length=16)
    quote_currency: str = Field(..., min_length=2, max_length=16)
    rate_value: Decimal = Field(..., gt=Decimal("0"))
    region: FxRegion | None = None
    currency_variant: FxCurrencyVariant | None = None
    source_reference: str = Field(..., min_length=1, max_length=2000)
    effective_from: datetime
    expires_at: datetime | None = None
    quoted_at: datetime | None = None
    supersedes_snapshot_id: int | None = Field(default=None, ge=1)


class RejectMarketRateRequest(BaseModel):
    """Payload for rejecting a pending MARKET_RATE snapshot."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=1, max_length=1000)


class FxSnapshotResponse(BaseModel):
    """Serialized FX rate snapshot response."""

    snapshot_id: int
    rate_type: FxRateType
    base_currency: str
    quote_currency: str
    rate_value: Decimal
    region: FxRegion | None
    currency_variant: FxCurrencyVariant | None
    provider: str
    source_reference: str | None
    quoted_at: datetime
    fetched_at: datetime
    effective_from: datetime
    expires_at: datetime | None
    status: FxSnapshotStatus
    supersedes_snapshot_id: int | None
    created_by: int | None
    approved_by: int | None
    rejection_reason: str | None
    cache_ttl_seconds: int

    @field_serializer("rate_value", when_used="json")
    def _serialize_rate(self, value: Decimal) -> str:
        return format(value, "f")


class FxSnapshotListResponse(BaseModel):
    items: list[FxSnapshotResponse]


class FxTransactionLinkResponse(BaseModel):
    link_id: int
    transaction_type: FxTransactionType
    transaction_id: int
    purpose: FxLinkPurpose
    linked_at: datetime
    snapshot: FxSnapshotResponse


class FxTransactionLinkListResponse(BaseModel):
    items: list[FxTransactionLinkResponse]


class FxProviderHealthResponse(BaseModel):
    provider_code: str
    rate_type: FxRateType
    status: FxProviderStatus
    region: FxRegion | None
    currency_variant: FxCurrencyVariant | None
    last_success_at: datetime | None
    last_failure_at: datetime | None
    last_latency_ms: float | None
    consecutive_failures: int
    total_requests: int
    total_errors: int
    timeout_count: int
    stale_rate_count: int
    last_error_code: str | None


class FxProviderHealthListResponse(BaseModel):
    items: list[FxProviderHealthResponse]


def _to_snapshot_response(record: FxRateRecord) -> FxSnapshotResponse:
    assert record.snapshot_id is not None
    return FxSnapshotResponse(
        snapshot_id=record.snapshot_id,
        rate_type=record.rate_type,
        base_currency=record.base_currency,
        quote_currency=record.quote_currency,
        rate_value=record.rate_value,
        region=record.region,
        currency_variant=record.currency_variant,
        provider=record.provider,
        source_reference=record.source_reference,
        quoted_at=record.quoted_at,
        fetched_at=record.fetched_at,
        effective_from=record.effective_from,
        expires_at=record.expires_at,
        status=record.status,
        supersedes_snapshot_id=record.supersedes_snapshot_id,
        created_by=record.created_by,
        approved_by=record.approved_by,
        rejection_reason=record.rejection_reason,
        cache_ttl_seconds=FX_CACHE_TTL_SECONDS[record.rate_type],
    )


def _to_health_response(item: FxProviderHealth) -> FxProviderHealthResponse:
    return FxProviderHealthResponse(
        provider_code=item.provider_code,
        rate_type=item.rate_type,
        status=item.status,
        region=item.region,
        currency_variant=item.currency_variant,
        last_success_at=item.last_success_at,
        last_failure_at=item.last_failure_at,
        last_latency_ms=item.last_latency_ms,
        consecutive_failures=item.consecutive_failures,
        total_requests=item.total_requests,
        total_errors=item.total_errors,
        timeout_count=item.timeout_count,
        stale_rate_count=item.stale_rate_count,
        last_error_code=item.last_error_code,
    )


def _raise_fx_http(exc: FxServiceError) -> None:
    raise HTTPException(
        status_code=exc.http_status,
        detail={"code": exc.code, "message": str(exc)},
    ) from exc


@router.post(
    "/market-rates",
    response_model=FxSnapshotResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_market_rate(
    payload: SubmitMarketRateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN", "OPERATOR")),
    service: FxRateService = Depends(get_fx_rate_service),
) -> FxSnapshotResponse:
    """Submit a manual audited MARKET_RATE snapshot (PENDING)."""
    try:
        record = service.submit_market_rate(
            db,
            actor=current_user,
            base_currency=payload.base_currency,
            quote_currency=payload.quote_currency,
            rate_value=payload.rate_value,
            region=payload.region,
            currency_variant=payload.currency_variant,
            source_reference=payload.source_reference,
            effective_from=payload.effective_from,
            expires_at=payload.expires_at,
            quoted_at=payload.quoted_at,
            supersedes_snapshot_id=payload.supersedes_snapshot_id,
            ip_address=get_client_ip(request),
        )
    except FxServiceError as exc:
        _raise_fx_http(exc)
    return _to_snapshot_response(record)


@router.post(
    "/market-rates/{snapshot_id}/approve",
    response_model=FxSnapshotResponse,
)
def approve_market_rate(
    request: Request,
    snapshot_id: int = Path(..., ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN")),
    service: FxRateService = Depends(get_fx_rate_service),
) -> FxSnapshotResponse:
    """Approve a PENDING market rate (DEC-12-01: same authorized ADMIN allowed)."""
    try:
        record = service.approve_market_rate(
            db,
            actor=current_user,
            snapshot_id=snapshot_id,
            ip_address=get_client_ip(request),
        )
    except FxServiceError as exc:
        _raise_fx_http(exc)
    return _to_snapshot_response(record)


@router.post(
    "/market-rates/{snapshot_id}/reject",
    response_model=FxSnapshotResponse,
)
def reject_market_rate(
    payload: RejectMarketRateRequest,
    request: Request,
    snapshot_id: int = Path(..., ge=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("ADMIN")),
    service: FxRateService = Depends(get_fx_rate_service),
) -> FxSnapshotResponse:
    """Reject a PENDING market rate with reason."""
    try:
        record = service.reject_market_rate(
            db,
            actor=current_user,
            snapshot_id=snapshot_id,
            reason=payload.reason,
            ip_address=get_client_ip(request),
        )
    except FxServiceError as exc:
        _raise_fx_http(exc)
    return _to_snapshot_response(record)


@router.get("/rates/active", response_model=FxSnapshotResponse)
def get_active_rate(
    rate_type: FxRateType = Query(...),
    base: str = Query(..., min_length=2, max_length=16),
    quote: str = Query(..., min_length=2, max_length=16),
    region: FxRegion | None = Query(default=None),
    currency_variant: FxCurrencyVariant | None = Query(default=None),
    max_age_seconds: int | None = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    service: FxRateService = Depends(get_fx_rate_service),
) -> FxSnapshotResponse:
    """Get the active FX rate for exact (rate_type, base, quote, region, variant)."""
    try:
        req = FxRateRequest(
            rate_type=rate_type,
            base_currency=base,
            quote_currency=quote,
            region=region,
            currency_variant=currency_variant,
            max_age_seconds=max_age_seconds,
        )
        record = service.get_active_rate(db, req)
    except FxServiceError as exc:
        _raise_fx_http(exc)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "FX_PAIR_INVALID", "message": str(exc)},
        ) from exc
    return _to_snapshot_response(record)


@router.get("/snapshots", response_model=FxSnapshotListResponse)
def list_snapshots(
    rate_type: FxRateType | None = Query(default=None),
    base: str | None = Query(default=None),
    quote: str | None = Query(default=None),
    region: FxRegion | None = Query(default=None),
    currency_variant: FxCurrencyVariant | None = Query(default=None),
    snapshot_status: FxSnapshotStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    service: FxRateService = Depends(get_fx_rate_service),
) -> FxSnapshotListResponse:
    """List historical FX rate snapshots."""
    records = service.list_snapshots(
        db,
        rate_type=rate_type,
        base_currency=base,
        quote_currency=quote,
        region=region,
        currency_variant=currency_variant,
        status=snapshot_status,
        limit=limit,
    )
    return FxSnapshotListResponse(items=[_to_snapshot_response(r) for r in records])


@router.get(
    "/transactions/{tx_type}/{tx_ref}",
    response_model=FxTransactionLinkListResponse,
)
def get_transaction_fx_links(
    tx_type: FxTransactionType,
    tx_ref: int = Path(..., ge=1),
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    service: FxRateService = Depends(get_fx_rate_service),
) -> FxTransactionLinkListResponse:
    """Retrieve all FX rate snapshots linked to a business transaction."""
    pairs = service.get_transaction_links(
        db,
        transaction_type=tx_type,
        transaction_id=tx_ref,
    )
    return FxTransactionLinkListResponse(
        items=[
            FxTransactionLinkResponse(
                link_id=link.id,
                transaction_type=FxTransactionType(link.transaction_type),
                transaction_id=link.transaction_id,
                purpose=FxLinkPurpose(link.purpose),
                linked_at=link.linked_at,
                snapshot=_to_snapshot_response(snap),
            )
            for link, snap in pairs
        ]
    )


@router.get("/providers/health", response_model=FxProviderHealthListResponse)
def get_providers_health(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles("ADMIN", "OPERATOR", "ANALYST")),
    monitor: FxHealthMonitor = Depends(get_fx_health_monitor),
) -> FxProviderHealthListResponse:
    """Return observed health for registered FX providers (never HEALTHY by default)."""
    items = monitor.get_providers_health(db)
    return FxProviderHealthListResponse(items=[_to_health_response(i) for i in items])
