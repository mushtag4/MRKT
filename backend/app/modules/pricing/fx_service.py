"""FX Rate Service — single entry point for Phase 12 FX operations (P12-T4).

Enforces:
- DEC-10-06: Strict OFFICIAL_RATE vs MARKET_RATE separation.
- DEC-11-01: Manual Audited Entry workflow for MARKET_RATE.
- DEC-11-02: Hybrid persistence (fx_rate_snapshots + fx_transaction_links) with immutability.
- DEC-11-03: Strict SANA_A vs ADEN regional separation (no fallback).
- DEC-12-01: Dual-Control = NO (same authorized user may submit & approve; RBAC + AuditLog + immutability enforced).
- DEC-12-02: currency_variant is OPTIONAL (never auto-inferred; explicit mismatch rejected).
- DEC-12-03: Cache TTL (900s / 60s) strictly separate from expires_at and rate freshness.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.auth.audit import AuditService
from app.modules.marketplaces.policies import ensure_utc
from app.modules.pricing.fx import FxRateQuote
from app.modules.pricing.fx_cache import FxRateCache
from app.modules.pricing.fx_contracts import (
    FX_CACHE_TTL_SECONDS,
    MANUAL_AUDITED_PROVIDER_CODE,
    FxCurrencyVariant,
    FxLinkPurpose,
    FxRateRecord,
    FxRateRequest,
    FxRateType,
    FxRegion,
    FxSnapshotStatus,
    FxTransactionType,
    normalize_fx_currency,
)
from app.modules.pricing.models import FxRateSnapshot, FxTransactionLink
from app.modules.users.models import User


class FxServiceError(ValueError):
    """Domain error mapped cleanly to HTTP status codes in the API layer."""

    def __init__(self, code: str, message: str, *, http_status: int = 422) -> None:
        self.code = code
        self.http_status = http_status
        super().__init__(message)


def _snapshot_to_record(row: FxRateSnapshot) -> FxRateRecord:
    return FxRateRecord(
        snapshot_id=row.id,
        base_currency=row.base_currency,
        quote_currency=row.quote_currency,
        rate_value=row.rate_value,
        rate_type=FxRateType(row.rate_type),
        provider=row.provider,
        quoted_at=ensure_utc(row.quoted_at),
        fetched_at=ensure_utc(row.fetched_at),
        effective_from=ensure_utc(row.effective_from),
        expires_at=ensure_utc(row.expires_at) if row.expires_at is not None else None,
        region=FxRegion(row.region) if row.region is not None else None,
        currency_variant=(
            FxCurrencyVariant(row.currency_variant)
            if row.currency_variant is not None
            else None
        ),
        source_reference=row.source_reference,
        status=FxSnapshotStatus(row.status),
        supersedes_snapshot_id=row.supersedes_snapshot_id,
        created_by=row.created_by,
        approved_by=row.approved_by,
        rejection_reason=row.rejection_reason,
    )


def record_to_quote(
    record: FxRateRecord,
    *,
    max_age_seconds: int | None = None,
) -> FxRateQuote:
    """Adapt a canonical FxRateRecord to the backward-compatible FxRateQuote."""
    effective_max_age = (
        max_age_seconds
        if max_age_seconds is not None and max_age_seconds > 0
        else FX_CACHE_TTL_SECONDS[record.rate_type]
    )
    return FxRateQuote(
        base_currency=record.base_currency,
        quote_currency=record.quote_currency,
        rate=record.rate_value,
        source=record.provider,
        observed_at=ensure_utc(record.quoted_at),
        max_age_seconds=effective_max_age,
        rate_type=record.rate_type,
        region=record.region,
        currency_variant=record.currency_variant,
        quoted_at=ensure_utc(record.quoted_at),
        fetched_at=ensure_utc(record.fetched_at),
        effective_from=ensure_utc(record.effective_from),
        expires_at=(
            ensure_utc(record.expires_at) if record.expires_at is not None else None
        ),
        source_reference=record.source_reference,
        snapshot_id=record.snapshot_id,
    )


class FxRateService:
    """Manages audited FX snapshots, caching, transaction links, and lookups."""

    def __init__(self, cache: FxRateCache | None = None) -> None:
        self._cache = cache or FxRateCache()

    @staticmethod
    def _is_snapshot_linked(db: Session, snapshot_id: int) -> bool:
        stmt = (
            select(FxTransactionLink.id)
            .where(FxTransactionLink.snapshot_id == snapshot_id)
            .limit(1)
        )
        return db.scalar(stmt) is not None

    def ensure_snapshot_mutable(self, db: Session, snapshot_id: int) -> None:
        """Raise 409 FX_SNAPSHOT_IMMUTABLE if a snapshot is already linked to a transaction."""
        if self._is_snapshot_linked(db, snapshot_id):
            raise FxServiceError(
                "FX_SNAPSHOT_IMMUTABLE",
                f"FX snapshot {snapshot_id} is linked to a transaction and cannot be modified or deleted.",
                http_status=409,
            )

    def submit_market_rate(
        self,
        db: Session,
        *,
        actor: User,
        base_currency: str,
        quote_currency: str,
        rate_value: Decimal,
        region: FxRegion | None,
        currency_variant: FxCurrencyVariant | None,
        source_reference: str,
        effective_from: datetime,
        expires_at: datetime | None,
        quoted_at: datetime | None = None,
        supersedes_snapshot_id: int | None = None,
        ip_address: str | None = None,
        now: datetime | None = None,
    ) -> FxRateRecord:
        """Submit a manual audited MARKET_RATE snapshot in PENDING status (DEC-11-01)."""
        try:
            base = normalize_fx_currency(base_currency)
            quote = normalize_fx_currency(quote_currency)
        except ValueError as exc:
            raise FxServiceError("FX_PAIR_INVALID", str(exc), http_status=422) from exc

        if base == quote:
            raise FxServiceError(
                "FX_PAIR_INVALID",
                "base_currency and quote_currency must be distinct.",
                http_status=422,
            )

        if rate_value is None or rate_value <= Decimal("0"):
            raise FxServiceError(
                "FX_RATE_INVALID",
                "rate_value must be strictly positive.",
                http_status=422,
            )

        if not isinstance(source_reference, str) or not source_reference.strip():
            raise FxServiceError(
                "FX_SOURCE_MISSING",
                "source_reference is required for manual audited market rates.",
                http_status=422,
            )

        # DEC-11-03: region is strictly mandatory for YER MARKET_RATE.
        if (base == "YER" or quote == "YER") and region is None:
            raise FxServiceError(
                "FX_REGION_REQUIRED",
                "region (SANA_A or ADEN) is required for YER MARKET_RATE entries.",
                http_status=422,
            )

        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        eff_utc = ensure_utc(effective_from)
        exp_utc = ensure_utc(expires_at) if expires_at is not None else None
        q_utc = ensure_utc(quoted_at) if quoted_at is not None else now_utc

        if exp_utc is not None and exp_utc <= eff_utc:
            raise FxServiceError(
                "FX_WINDOW_INVALID",
                "expires_at must be strictly after effective_from.",
                http_status=422,
            )

        if supersedes_snapshot_id is not None:
            prev = db.get(FxRateSnapshot, supersedes_snapshot_id)
            if prev is None:
                raise FxServiceError(
                    "FX_SNAPSHOT_NOT_FOUND",
                    f"Superseded snapshot {supersedes_snapshot_id} does not exist.",
                    http_status=404,
                )

        # DEC-12-02: currency_variant is stored strictly as supplied (never auto-inferred).
        row = FxRateSnapshot(
            rate_type=FxRateType.MARKET_RATE.value,
            rate_value=rate_value,
            base_currency=base,
            quote_currency=quote,
            region=region.value if region is not None else None,
            currency_variant=(
                currency_variant.value if currency_variant is not None else None
            ),
            provider=MANUAL_AUDITED_PROVIDER_CODE,
            source_reference=source_reference.strip(),
            quoted_at=q_utc,
            fetched_at=now_utc,
            effective_from=eff_utc,
            expires_at=exp_utc,
            status=FxSnapshotStatus.PENDING.value,
            supersedes_snapshot_id=supersedes_snapshot_id,
            created_by=actor.id,
            approved_by=None,
            created_at=now_utc,
        )
        db.add(row)
        db.flush()

        AuditService.log_event(
            db,
            action="FX_MARKET_RATE_SUBMITTED",
            status="SUCCESS",
            actor_user_id=actor.id,
            target_type="fx_rate_snapshot",
            target_id=str(row.id),
            ip_address=ip_address,
            details={
                "rate_type": row.rate_type,
                "base_currency": row.base_currency,
                "quote_currency": row.quote_currency,
                "region": row.region,
                "currency_variant": row.currency_variant,
                "rate_value": format(row.rate_value, "f"),
                "effective_from": eff_utc.isoformat(),
                "expires_at": exp_utc.isoformat() if exp_utc is not None else None,
                "supersedes_snapshot_id": supersedes_snapshot_id,
            },
        )
        db.commit()
        db.refresh(row)
        return _snapshot_to_record(row)

    def approve_market_rate(
        self,
        db: Session,
        *,
        actor: User,
        snapshot_id: int,
        ip_address: str | None = None,
    ) -> FxRateRecord:
        """Approve a PENDING market rate snapshot -> ACTIVE.

        DEC-12-01 (Dual-Control = NO): same authorized user may submit and approve.
        RBAC, AuditLog, and snapshot immutability remain strictly mandatory.
        """
        row = db.get(FxRateSnapshot, snapshot_id)
        if row is None:
            raise FxServiceError(
                "FX_SNAPSHOT_NOT_FOUND",
                f"FX snapshot {snapshot_id} not found.",
                http_status=404,
            )

        self.ensure_snapshot_mutable(db, snapshot_id)

        if row.status != FxSnapshotStatus.PENDING.value:
            raise FxServiceError(
                "FX_INVALID_STATE",
                f"Only PENDING snapshots can be approved (current status: {row.status}).",
                http_status=409,
            )

        # Check for overlapping ACTIVE windows for exact (rate_type, pair, region, variant).
        conflict_filters = [
            FxRateSnapshot.id != row.id,
            FxRateSnapshot.rate_type == row.rate_type,
            FxRateSnapshot.base_currency == row.base_currency,
            FxRateSnapshot.quote_currency == row.quote_currency,
            FxRateSnapshot.status == FxSnapshotStatus.ACTIVE.value,
            (
                FxRateSnapshot.region == row.region
                if row.region is not None
                else FxRateSnapshot.region.is_(None)
            ),
            (
                FxRateSnapshot.currency_variant == row.currency_variant
                if row.currency_variant is not None
                else FxRateSnapshot.currency_variant.is_(None)
            ),
        ]
        if row.expires_at is not None:
            conflict_filters.append(FxRateSnapshot.effective_from < row.expires_at)
        conflict_filters.append(
            or_(
                FxRateSnapshot.expires_at.is_(None),
                FxRateSnapshot.expires_at > row.effective_from,
            )
        )
        if row.supersedes_snapshot_id is not None:
            conflict_filters.append(FxRateSnapshot.id != row.supersedes_snapshot_id)

        conflict = db.scalar(select(FxRateSnapshot.id).where(and_(*conflict_filters)).limit(1))
        if conflict is not None:
            raise FxServiceError(
                "FX_ACTIVE_CONFLICT",
                f"Overlaps with existing ACTIVE snapshot {conflict} for the same pair/region/variant.",
                http_status=409,
            )

        # If superseding an unlinked snapshot, mark it SUPERSEDED.
        # If the old snapshot is linked to a transaction, NEVER mutate it (immutability).
        if row.supersedes_snapshot_id is not None:
            prev = db.get(FxRateSnapshot, row.supersedes_snapshot_id)
            if (
                prev is not None
                and prev.status == FxSnapshotStatus.ACTIVE.value
                and not self._is_snapshot_linked(db, prev.id)
            ):
                prev.status = FxSnapshotStatus.SUPERSEDED.value

        row.status = FxSnapshotStatus.ACTIVE.value
        row.approved_by = actor.id

        AuditService.log_event(
            db,
            action="FX_MARKET_RATE_APPROVED",
            status="SUCCESS",
            actor_user_id=actor.id,
            target_type="fx_rate_snapshot",
            target_id=str(row.id),
            ip_address=ip_address,
            details={
                "rate_type": row.rate_type,
                "base_currency": row.base_currency,
                "quote_currency": row.quote_currency,
                "region": row.region,
                "currency_variant": row.currency_variant,
                "same_actor_submit_and_approve": row.created_by == actor.id,
                "supersedes_snapshot_id": row.supersedes_snapshot_id,
            },
        )
        db.commit()
        db.refresh(row)

        req = FxRateRequest(
            rate_type=FxRateType(row.rate_type),
            base_currency=row.base_currency,
            quote_currency=row.quote_currency,
            region=FxRegion(row.region) if row.region is not None else None,
            currency_variant=(
                FxCurrencyVariant(row.currency_variant)
                if row.currency_variant is not None
                else None
            ),
        )
        self._cache.invalidate(req)
        return _snapshot_to_record(row)

    def reject_market_rate(
        self,
        db: Session,
        *,
        actor: User,
        snapshot_id: int,
        reason: str,
        ip_address: str | None = None,
    ) -> FxRateRecord:
        """Reject a PENDING market rate snapshot with documented reason."""
        row = db.get(FxRateSnapshot, snapshot_id)
        if row is None:
            raise FxServiceError(
                "FX_SNAPSHOT_NOT_FOUND",
                f"FX snapshot {snapshot_id} not found.",
                http_status=404,
            )

        self.ensure_snapshot_mutable(db, snapshot_id)

        if row.status != FxSnapshotStatus.PENDING.value:
            raise FxServiceError(
                "FX_INVALID_STATE",
                f"Only PENDING snapshots can be rejected (current status: {row.status}).",
                http_status=409,
            )

        if not isinstance(reason, str) or not reason.strip():
            raise FxServiceError(
                "FX_REASON_REQUIRED",
                "Rejection reason must be non-empty.",
                http_status=422,
            )

        row.status = FxSnapshotStatus.REJECTED.value
        row.approved_by = actor.id
        row.rejection_reason = reason.strip()

        AuditService.log_event(
            db,
            action="FX_MARKET_RATE_REJECTED",
            status="SUCCESS",
            actor_user_id=actor.id,
            target_type="fx_rate_snapshot",
            target_id=str(row.id),
            ip_address=ip_address,
            details={
                "rate_type": row.rate_type,
                "base_currency": row.base_currency,
                "quote_currency": row.quote_currency,
                "region": row.region,
                "currency_variant": row.currency_variant,
                "reason": row.rejection_reason,
            },
        )
        db.commit()
        db.refresh(row)
        return _snapshot_to_record(row)

    def get_active_rate(
        self,
        db: Session,
        request: FxRateRequest,
        *,
        now: datetime | None = None,
    ) -> FxRateRecord:
        """Fetch active FX rate matching exact (rate_type, pair, region, variant).

        Never falls back across rate_type, region, or currency_variant.
        Never serves an expired rate from Redis Cache.
        """
        base, quote = request.normalized_pair()
        if base == quote:
            raise FxServiceError(
                "FX_PAIR_INVALID",
                "base_currency and quote_currency must be distinct.",
                http_status=422,
            )

        if (
            request.rate_type == FxRateType.MARKET_RATE
            and (base == "YER" or quote == "YER")
            and request.region is None
        ):
            raise FxServiceError(
                "FX_REGION_REQUIRED",
                "region (SANA_A or ADEN) is required when querying YER MARKET_RATE.",
                http_status=422,
            )

        now_utc = ensure_utc(now or datetime.now(timezone.utc))

        cached = self._cache.get(request, now=now_utc)
        if cached is not None:
            return cached

        filters = [
            FxRateSnapshot.rate_type == request.rate_type.value,
            FxRateSnapshot.base_currency == base,
            FxRateSnapshot.quote_currency == quote,
            FxRateSnapshot.status == FxSnapshotStatus.ACTIVE.value,
            FxRateSnapshot.effective_from <= now_utc,
            or_(
                FxRateSnapshot.expires_at.is_(None),
                FxRateSnapshot.expires_at > now_utc,
            ),
            (
                FxRateSnapshot.region == request.region.value
                if request.region is not None
                else FxRateSnapshot.region.is_(None)
            ),
            (
                FxRateSnapshot.currency_variant == request.currency_variant.value
                if request.currency_variant is not None
                else FxRateSnapshot.currency_variant.is_(None)
            ),
        ]

        stmt = (
            select(FxRateSnapshot)
            .where(and_(*filters))
            .order_by(FxRateSnapshot.effective_from.desc(), FxRateSnapshot.id.desc())
            .limit(1)
        )
        row = db.scalar(stmt)
        if row is None:
            if request.currency_variant is not None:
                raise FxServiceError(
                    "FX_VARIANT_RATE_MISSING",
                    f"No active {request.rate_type.value} found for {base}/{quote} region={request.region.value if request.region else None} variant={request.currency_variant.value}.",
                    http_status=404,
                )
            if request.region is not None:
                raise FxServiceError(
                    "FX_REGION_RATE_MISSING",
                    f"No active {request.rate_type.value} found for {base}/{quote} region={request.region.value}.",
                    http_status=404,
                )
            raise FxServiceError(
                "FX_RATE_MISSING",
                f"No active {request.rate_type.value} found for {base}/{quote}.",
                http_status=404,
            )

        record = _snapshot_to_record(row)
        if request.max_age_seconds is not None and request.max_age_seconds > 0:
            if (now_utc - record.quoted_at) > timedelta(seconds=request.max_age_seconds):
                raise FxServiceError(
                    "FX_RATE_STALE",
                    f"Active FX rate for {base}/{quote} exceeds max_age_seconds={request.max_age_seconds}.",
                    http_status=404,
                )

        self._cache.set(request, record, now=now_utc)
        return record

    def link_snapshot_to_transaction(
        self,
        db: Session,
        *,
        snapshot_id: int,
        transaction_type: FxTransactionType,
        transaction_id: int,
        purpose: FxLinkPurpose,
        now: datetime | None = None,
    ) -> FxTransactionLink:
        """Persist an immutable link between an FX snapshot and a transaction."""
        snapshot = db.get(FxRateSnapshot, snapshot_id)
        if snapshot is None:
            raise FxServiceError(
                "FX_SNAPSHOT_NOT_FOUND",
                f"FX snapshot {snapshot_id} not found.",
                http_status=404,
            )

        link = FxTransactionLink(
            snapshot_id=snapshot_id,
            transaction_type=transaction_type.value,
            transaction_id=transaction_id,
            purpose=purpose.value,
            linked_at=ensure_utc(now or datetime.now(timezone.utc)),
        )
        db.add(link)
        try:
            db.flush()
        except IntegrityError as exc:
            db.rollback()
            raise FxServiceError(
                "FX_LINK_CONFLICT",
                f"A snapshot is already linked for ({transaction_type.value}, {transaction_id}, {purpose.value}).",
                http_status=409,
            ) from exc
        db.commit()
        db.refresh(link)
        return link

    def list_snapshots(
        self,
        db: Session,
        *,
        rate_type: FxRateType | None = None,
        base_currency: str | None = None,
        quote_currency: str | None = None,
        region: FxRegion | None = None,
        currency_variant: FxCurrencyVariant | None = None,
        status: FxSnapshotStatus | None = None,
        limit: int = 100,
    ) -> list[FxRateRecord]:
        """List historical FX rate snapshots with optional filters."""
        stmt = select(FxRateSnapshot)
        if rate_type is not None:
            stmt = stmt.where(FxRateSnapshot.rate_type == rate_type.value)
        if base_currency is not None:
            stmt = stmt.where(FxRateSnapshot.base_currency == base_currency.strip().upper())
        if quote_currency is not None:
            stmt = stmt.where(FxRateSnapshot.quote_currency == quote_currency.strip().upper())
        if region is not None:
            stmt = stmt.where(FxRateSnapshot.region == region.value)
        if currency_variant is not None:
            stmt = stmt.where(FxRateSnapshot.currency_variant == currency_variant.value)
        if status is not None:
            stmt = stmt.where(FxRateSnapshot.status == status.value)
        stmt = stmt.order_by(FxRateSnapshot.created_at.desc(), FxRateSnapshot.id.desc()).limit(
            max(1, min(limit, 500))
        )
        return [_snapshot_to_record(row) for row in db.scalars(stmt).all()]

    def get_transaction_links(
        self,
        db: Session,
        *,
        transaction_type: FxTransactionType,
        transaction_id: int,
    ) -> list[tuple[FxTransactionLink, FxRateRecord]]:
        """Retrieve all FX snapshots linked to a given transaction reference."""
        stmt = (
            select(FxTransactionLink, FxRateSnapshot)
            .join(FxRateSnapshot, FxTransactionLink.snapshot_id == FxRateSnapshot.id)
            .where(
                FxTransactionLink.transaction_type == transaction_type.value,
                FxTransactionLink.transaction_id == transaction_id,
            )
            .order_by(FxTransactionLink.id.asc())
        )
        return [(link, _snapshot_to_record(snap)) for link, snap in db.execute(stmt).all()]
