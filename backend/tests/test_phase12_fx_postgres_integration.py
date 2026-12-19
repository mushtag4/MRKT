"""Phase 12 PostgreSQL + Live Redis critical FX integration tests.

Verifies all 11 critical FX integration invariants against real PostgreSQL
(isolated test DB) and real Redis 7.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.redis import get_redis_client
from app.modules.auth.models import SecurityAuditLog
from app.modules.gifts.models import GiftCollection, GiftIdentityModel
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.models import MarketDataSource, SourceStatus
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
)
from app.modules.pricing.fx_service import FxRateService, FxServiceError
from app.modules.pricing.models import FxRateSnapshot, FxTransactionLink
from app.modules.rules.engine import RuleEngineService
from app.modules.rules.models import BuyRule, DryRunOpportunity
from app.modules.users.models import Role, User, UserRole
from app.modules.wallets.models import SimulatedWallet

NOW = datetime.now(timezone.utc)


def _seed_admin(db: Session) -> User:
    tag = uuid.uuid4().hex[:8]
    role = db.scalar(select(Role).where(Role.code == "ADMIN"))
    if role is None:
        role = Role(code="ADMIN", name="ADMIN")
        db.add(role)
        db.flush()
    user = User(
        email=f"p12pg_{tag}@mrkt.local",
        username=f"p12pg_{tag}",
        password_hash="argon2id$dummy$hash",
        is_active=True,
    )
    db.add(user)
    db.flush()
    db.add(UserRole(user_id=user.id, role_id=role.id))
    db.flush()
    return user


def test_pg_postgres_constraints_on_delete_restrict_and_dec12() -> None:
    created_snap_ids: list[int] = []
    admin_id: int | None = None
    with SessionLocal() as db:
        try:
            admin = _seed_admin(db)
            admin_id = admin.id
            service = FxRateService(cache=FxRateCache())

            # 1. DEC-12-02: nullable currency_variant succeeds, never auto-inferred
            s1 = service.submit_market_rate(
                db,
                actor=admin,
                base_currency="USD",
                quote_currency="YER",
                rate_value=Decimal("535.00"),
                region=FxRegion.SANA_A,
                currency_variant=None,
                source_reference="pg-test-1",
                effective_from=NOW - timedelta(minutes=5),
                expires_at=NOW + timedelta(hours=1),
                now=NOW,
            )
            assert s1.currency_variant is None
            assert s1.snapshot_id is not None
            created_snap_ids.append(s1.snapshot_id)

            # 2. DEC-12-01: same ADMIN approves own submission (no DB dual-control constraint)
            a1 = service.approve_market_rate(db, actor=admin, snapshot_id=s1.snapshot_id)
            assert a1.status == FxSnapshotStatus.ACTIVE
            assert a1.created_by == admin.id
            assert a1.approved_by == admin.id

            # 3. Correction (supersede) creates new row and logs AuditLog
            s2 = service.submit_market_rate(
                db,
                actor=admin,
                base_currency="USD",
                quote_currency="YER",
                rate_value=Decimal("536.50"),
                region=FxRegion.SANA_A,
                currency_variant=None,
                source_reference="pg-test-correction",
                effective_from=NOW - timedelta(minutes=5),
                expires_at=NOW + timedelta(hours=1),
                supersedes_snapshot_id=s1.snapshot_id,
                now=NOW,
            )
            assert s2.snapshot_id is not None
            created_snap_ids.append(s2.snapshot_id)
            a2 = service.approve_market_rate(db, actor=admin, snapshot_id=s2.snapshot_id)
            assert a2.status == FxSnapshotStatus.ACTIVE

            # 4. Reject flow logs AuditLog
            s3 = service.submit_market_rate(
                db,
                actor=admin,
                base_currency="USD",
                quote_currency="YER",
                rate_value=Decimal("540.00"),
                region=FxRegion.ADEN,
                currency_variant=FxCurrencyVariant.NEW_NOTES,
                source_reference="pg-test-reject",
                effective_from=NOW - timedelta(minutes=5),
                expires_at=NOW + timedelta(hours=1),
                now=NOW,
            )
            assert s3.snapshot_id is not None
            created_snap_ids.append(s3.snapshot_id)
            r3 = service.reject_market_rate(
                db, actor=admin, snapshot_id=s3.snapshot_id, reason="invalid quote"
            )
            assert r3.status == FxSnapshotStatus.REJECTED

            # 5. AuditLog contains submit/approve/reject entries
            actions = list(
                db.scalars(
                    select(SecurityAuditLog.action)
                    .where(SecurityAuditLog.actor_user_id == admin.id)
                    .order_by(SecurityAuditLog.id.asc())
                ).all()
            )
            assert "FX_MARKET_RATE_SUBMITTED" in actions
            assert "FX_MARKET_RATE_APPROVED" in actions
            assert "FX_MARKET_RATE_REJECTED" in actions

            # 6. Link snapshot -> transaction and verify ON DELETE RESTRICT in PostgreSQL
            service.link_snapshot_to_transaction(
                db,
                snapshot_id=a2.snapshot_id,
                transaction_type=FxTransactionType.DRY_RUN,
                transaction_id=9001,
                purpose=FxLinkPurpose.COMPARISON,
                now=NOW,
            )
            with pytest.raises(FxServiceError) as exc_imm:
                service.ensure_snapshot_mutable(db, a2.snapshot_id)
            assert exc_imm.value.code == "FX_SNAPSHOT_IMMUTABLE"

            with pytest.raises(IntegrityError):
                with db.begin_nested():
                    db.execute(
                        delete(FxRateSnapshot).where(FxRateSnapshot.id == a2.snapshot_id)
                    )
                    db.flush()

            # 7. No fallback OFFICIAL_RATE <-> MARKET_RATE, SANA_A <-> ADEN, or variant
            with pytest.raises(FxServiceError) as exc_off:
                service.get_active_rate(
                    db,
                    FxRateRequest(
                        rate_type=FxRateType.OFFICIAL_RATE,
                        base_currency="USD",
                        quote_currency="YER",
                    ),
                    now=NOW,
                )
            assert exc_off.value.code == "FX_RATE_MISSING"

            with pytest.raises(FxServiceError) as exc_aden:
                service.get_active_rate(
                    db,
                    FxRateRequest(
                        rate_type=FxRateType.MARKET_RATE,
                        base_currency="USD",
                        quote_currency="YER",
                        region=FxRegion.ADEN,
                    ),
                    now=NOW,
                )
            assert exc_aden.value.code == "FX_REGION_RATE_MISSING"

            with pytest.raises(FxServiceError) as exc_var:
                service.get_active_rate(
                    db,
                    FxRateRequest(
                        rate_type=FxRateType.MARKET_RATE,
                        base_currency="USD",
                        quote_currency="YER",
                        region=FxRegion.SANA_A,
                        currency_variant=FxCurrencyVariant.OLD_NOTES,
                    ),
                    now=NOW,
                )
            assert exc_var.value.code == "FX_VARIANT_RATE_MISSING"
        finally:
            db.rollback()
            if created_snap_ids:
                db.execute(
                    delete(FxTransactionLink).where(
                        FxTransactionLink.snapshot_id.in_(created_snap_ids)
                    )
                )
                for sid in reversed(created_snap_ids):
                    db.execute(delete(FxRateSnapshot).where(FxRateSnapshot.id == sid))
            if admin_id is not None:
                db.execute(
                    delete(SecurityAuditLog).where(SecurityAuditLog.actor_user_id == admin_id)
                )
                db.execute(delete(UserRole).where(UserRole.user_id == admin_id))
                db.execute(delete(User).where(User.id == admin_id))
            db.commit()


def test_pg_live_redis_cache_ttl_and_expiry_safety() -> None:
    redis_client = get_redis_client()
    cache = FxRateCache(redis_client=redis_client)

    official_req = FxRateRequest(
        rate_type=FxRateType.OFFICIAL_RATE,
        base_currency="USD",
        quote_currency="SAR",
    )
    market_req = FxRateRequest(
        rate_type=FxRateType.MARKET_RATE,
        base_currency="USD",
        quote_currency="YER",
        region=FxRegion.SANA_A,
    )
    try:
        official_rec = FxRateRecord(
            snapshot_id=701,
            base_currency="USD",
            quote_currency="SAR",
            rate_value=Decimal("3.75"),
            rate_type=FxRateType.OFFICIAL_RATE,
            provider="test_official",
            quoted_at=NOW,
            fetched_at=NOW,
            effective_from=NOW - timedelta(minutes=1),
            expires_at=NOW + timedelta(hours=2),
            status=FxSnapshotStatus.ACTIVE,
        )
        market_rec = FxRateRecord(
            snapshot_id=702,
            base_currency="USD",
            quote_currency="YER",
            rate_value=Decimal("535.00"),
            rate_type=FxRateType.MARKET_RATE,
            provider=MANUAL_AUDITED_PROVIDER_CODE,
            region=FxRegion.SANA_A,
            quoted_at=NOW,
            fetched_at=NOW,
            effective_from=NOW - timedelta(minutes=1),
            expires_at=NOW + timedelta(hours=1),
            status=FxSnapshotStatus.ACTIVE,
        )
        assert cache.set(official_req, official_rec, now=NOW) is True
        assert cache.set(market_req, market_rec, now=NOW) is True

        official_ttl = redis_client.ttl(official_req.cache_key())
        market_ttl = redis_client.ttl(market_req.cache_key())
        assert 890 <= official_ttl <= FX_CACHE_TTL_SECONDS[FxRateType.OFFICIAL_RATE]
        assert 50 <= market_ttl <= FX_CACHE_TTL_SECONDS[FxRateType.MARKET_RATE]

        # Expired expires_at MUST NOT be served even while Redis TTL is still active
        assert cache.get(market_req, now=NOW + timedelta(hours=2)) is None
    finally:
        cache.invalidate(official_req)
        cache.invalidate(market_req)
        redis_client.close()


def test_pg_failed_fx_tx_link_rolls_back_dry_run_cleanly() -> None:
    """If FxTransactionLink insertion fails, DRY_RUN and wallet budget MUST roll back cleanly."""
    with SessionLocal() as db:
        tag = uuid.uuid4().hex[:6]
        admin_id: int | None = None
        src_ids: list[int] = []
        col_id: int | None = None
        ident_id: int | None = None
        listing_ids: list[int] = []
        wallet_id: int | None = None
        rule_id: int | None = None
        try:
            admin = _seed_admin(db)
            admin_id = admin.id
            src_a = MarketDataSource(
                code=f"p12_a_{tag}", name=f"A_{tag}", status=SourceStatus.ENABLED.value, is_read_only=True, is_enabled=True
            )
            src_b = MarketDataSource(
                code=f"p12_b_{tag}", name=f"B_{tag}", status=SourceStatus.ENABLED.value, is_read_only=True, is_enabled=True
            )
            col = GiftCollection(slug=f"p12c-{tag}", name=f"P12Col_{tag}")
            db.add_all([src_a, src_b, col])
            db.flush()
            src_ids = [src_a.id, src_b.id]
            col_id = col.id
            ident = GiftIdentityModel(
                collection_id=col.id, model=f"M_{tag}", backdrop=f"B_{tag}", symbol=f"S_{tag}"
            )
            db.add(ident)
            db.flush()
            ident_id = ident.id

            cand = MarketListing(
                source_id=src_a.id,
                external_listing_id=f"c_{tag}",
                gift_identity_id=ident.id,
                price=Decimal("10.00"),
                currency="TON",
                fees=Decimal("0.00"),
                status="ACTIVE",
                observed_at=NOW,
                is_test_mock=True,
            )
            ref = MarketListing(
                source_id=src_b.id,
                external_listing_id=f"r_{tag}",
                gift_identity_id=ident.id,
                price=Decimal("200.00"),
                currency="STARS",
                status="ACTIVE",
                observed_at=NOW,
                is_test_mock=True,
            )
            wallet = SimulatedWallet(
                owner_user_id=admin.id,
                code=f"P12W_{tag}",
                name=f"P12W_{tag}",
                role="BUY_WALLET",
                currency="TON",
                max_budget=Decimal("100.00"),
                spent_dry_run=Decimal("0.00"),
                is_active=True,
            )
            db.add_all([cand, ref, wallet])
            db.flush()
            listing_ids = [cand.id, ref.id]
            wallet_id = wallet.id
            rule = BuyRule(
                owner_user_id=admin.id,
                name=f"P12Rule_{tag}",
                wallet_id=wallet.id,
                currency="TON",
                max_buy_price=Decimal("20.00"),
                min_discount_pct=Decimal("5.00"),
                min_expected_profit=Decimal("1.00"),
                min_roi_pct=Decimal("5.00"),
                transaction_cost=Decimal("0.00"),
                conversion_cost=Decimal("0.00"),
                allow_mock=True,
                is_active=True,
            )
            db.add(rule)
            db.commit()
            rule_id = rule.id

            bad_quote = FxRateQuote(
                base_currency="STARS",
                quote_currency="TON",
                rate=Decimal("0.1"),
                source="manual_audited",
                observed_at=NOW,
                max_age_seconds=300,
                snapshot_id=999999999,  # non-existent FK -> triggers IntegrityError in FxTransactionLink
            )
            engine = RuleEngineService()
            with pytest.raises(IntegrityError):
                engine.evaluate_opportunity(
                    db,
                    rule_id=rule.id,
                    listing_id=cand.id,
                    include_mock=True,
                    app_env="development",
                    ttl_map={src_a.code: 600, src_b.code: 600},
                    now=NOW,
                    fx_rate=bad_quote,
                    persist=True,
                )
            db.rollback()
            db.refresh(wallet)
            assert wallet.spent_dry_run == Decimal("0.00")
            opps = list(
                db.scalars(select(DryRunOpportunity).where(DryRunOpportunity.rule_id == rule.id)).all()
            )
            assert opps == []
        finally:
            db.rollback()
            if rule_id is not None:
                db.execute(delete(DryRunOpportunity).where(DryRunOpportunity.rule_id == rule_id))
                db.execute(delete(BuyRule).where(BuyRule.id == rule_id))
            if wallet_id is not None:
                db.execute(delete(SimulatedWallet).where(SimulatedWallet.id == wallet_id))
            if listing_ids:
                db.execute(delete(MarketListing).where(MarketListing.id.in_(listing_ids)))
            if ident_id is not None:
                db.execute(delete(GiftIdentityModel).where(GiftIdentityModel.id == ident_id))
            if col_id is not None:
                db.execute(delete(GiftCollection).where(GiftCollection.id == col_id))
            if src_ids:
                db.execute(delete(MarketDataSource).where(MarketDataSource.id.in_(src_ids)))
            if admin_id is not None:
                db.execute(delete(UserRole).where(UserRole.user_id == admin_id))
                db.execute(delete(User).where(User.id == admin_id))
            db.commit()
