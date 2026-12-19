"""Phase 09 tests: FR-13 Minimum ROI, FR-16 FX conversion, FR-01 rule clone, FR-19 isolation, FR-29 Kill Switch."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.main import app
from app.modules.accounts.models import TelegramAccount
from app.modules.accounts.service import TelegramAccountService
from app.modules.auth.models import SecurityAuditLog
from app.modules.auth.security import create_access_token
from app.modules.execution.service import ExecutionReceipt, PurchaseExecutionService
from app.modules.gifts.models import GiftCollection, GiftIdentityModel
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.models import MarketDataSource, SourceStatus
from app.modules.pricing.comparison_service import CrossMarketComparisonService
from app.modules.pricing.fx import FxConversionError, FxRateQuote, convert_currency_amount
from app.modules.rules.engine import RuleEngineService
from app.modules.rules.models import BuyRule, DryRunOpportunity, SystemControlState
from app.modules.users.models import Role, User, UserRole

NOW = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
TTL_MAP = {"p9_src_a": 600, "p9_src_b": 600}


def _make_user(db: Session, role_code: str = "ADMIN") -> User:
    tag = uuid.uuid4().hex[:8]
    user = User(
        email=f"p9_{tag}@mrkt.local",
        username=f"p9_{tag}",
        password_hash="argon2id$dummy$hash",
        is_active=True,
    )
    db.add(user)
    db.flush()
    role = db.scalar(select(Role).where(Role.code == role_code))
    if role is None:
        role = Role(code=role_code, name=role_code)
        db.add(role)
        db.flush()
    db.add(UserRole(user_id=user.id, role_id=role.id))
    db.flush()
    return user


def _make_source(db: Session, code: str) -> MarketDataSource:
    existing = db.scalar(select(MarketDataSource).where(MarketDataSource.code == code))
    if existing is not None:
        return existing
    src = MarketDataSource(
        code=code,
        name=code,
        status=SourceStatus.ENABLED.value,
        is_read_only=True,
        is_enabled=True,
    )
    db.add(src)
    db.flush()
    return src


def _make_gift_identity(db: Session) -> GiftIdentityModel:
    tag = uuid.uuid4().hex[:6]
    col = GiftCollection(slug=f"p9col-{tag}", name=f"P9Col_{tag}")
    db.add(col)
    db.flush()
    ident = GiftIdentityModel(
        collection_id=col.id,
        model=f"Model_{tag}",
        backdrop=f"Backdrop_{tag}",
        symbol=f"Symbol_{tag}",
    )
    db.add(ident)
    db.flush()
    return ident


def _make_listing(
    db: Session,
    src: MarketDataSource,
    ident: GiftIdentityModel,
    *,
    price: Decimal,
    currency: str = "TON",
    fees: Decimal | None = Decimal("0"),
    observed_at: datetime = NOW,
) -> MarketListing:
    row = MarketListing(
        source_id=src.id,
        external_listing_id=f"p9_{uuid.uuid4().hex[:10]}",
        gift_identity_id=ident.id,
        price=price,
        currency=currency,
        fees=fees,
        status="ACTIVE",
        observed_at=observed_at,
        is_test_mock=False,
    )
    db.add(row)
    db.flush()
    return row


def _cleanup_p9_rows(db: Session) -> None:
    db.execute(text("DELETE FROM gift_ownerships WHERE owner_user_id IN (SELECT id FROM users WHERE username LIKE 'p9_%')"))
    db.execute(text("DELETE FROM purchase_records WHERE account_id IN (SELECT id FROM telegram_accounts WHERE owner_user_id IN (SELECT id FROM users WHERE username LIKE 'p9_%'))"))
    db.execute(text("DELETE FROM dry_run_opportunities WHERE listing_id IN (SELECT id FROM market_listings WHERE external_listing_id LIKE 'p9_%') OR rule_id IN (SELECT id FROM buy_rules WHERE owner_user_id IN (SELECT id FROM users WHERE username LIKE 'p9_%'))"))
    db.execute(text("DELETE FROM buy_rules WHERE owner_user_id IN (SELECT id FROM users WHERE username LIKE 'p9_%')"))
    db.execute(text("DELETE FROM telegram_accounts WHERE owner_user_id IN (SELECT id FROM users WHERE username LIKE 'p9_%')"))
    db.execute(text("DELETE FROM market_listings WHERE external_listing_id LIKE 'p9_%'"))
    db.execute(text("DELETE FROM price_observations WHERE gift_identity_id IN (SELECT id FROM gift_identities WHERE collection_id IN (SELECT id FROM gift_collections WHERE slug LIKE 'p9col-%'))"))
    db.execute(text("DELETE FROM gift_identities WHERE collection_id IN (SELECT id FROM gift_collections WHERE slug LIKE 'p9col-%')"))
    db.execute(text("DELETE FROM gift_collections WHERE slug LIKE 'p9col-%'"))
    db.execute(text("DELETE FROM market_data_sources WHERE code IN ('p9_src_a', 'p9_src_b')"))
    db.execute(text("DELETE FROM security_audit_logs WHERE actor_user_id IN (SELECT id FROM users WHERE username LIKE 'p9_%')"))
    db.execute(text("DELETE FROM user_roles WHERE user_id IN (SELECT id FROM users WHERE username LIKE 'p9_%')"))
    db.execute(text("DELETE FROM users WHERE username LIKE 'p9_%'"))
    db.execute(text("UPDATE system_control_state SET kill_switch_enabled = false, reason = NULL, updated_by_user_id = NULL WHERE id = 1"))
    db.commit()


@pytest.fixture()
def db_session():
    db = SessionLocal()
    try:
        state = db.get(SystemControlState, 1)
        if state is None:
            db.add(SystemControlState(id=1, kill_switch_enabled=False))
        else:
            state.kill_switch_enabled = False
            state.reason = None
        db.commit()
        yield db
    finally:
        db.rollback()
        _cleanup_p9_rows(db)
        db.close()


def test_fr13_roi_below_equal_above_and_costs(db_session: Session):
    """Scenarios 1, 2, 3, 4: ROI < min rejected, == min approved, > min approved, tx/conv costs included."""
    svc = RuleEngineService()
    user = _make_user(db_session)
    src_a = _make_source(db_session, "p9_src_a")
    src_b = _make_source(db_session, "p9_src_b")
    ident = _make_gift_identity(db_session)

    # Candidate: price=90, fees=5, tx_cost=3, conv_cost=2 => total_cost=100
    # Reference: price=120 => net_profit=20 => ROI=20.00%
    cand = _make_listing(db_session, src_a, ident, price=Decimal("90"), fees=Decimal("5"))
    _make_listing(db_session, src_b, ident, price=Decimal("120"), fees=Decimal("0"))
    acc_svc = TelegramAccountService()
    account = acc_svc.create_account(
        db_session,
        account_code=f"a_{uuid.uuid4().hex[:6]}",
        display_name="P9 Account",
        connection_state="CONNECTED",
        last_balance_amount=Decimal("500"),
        last_balance_currency="TON",
        owner_user_id=user.id,
        commit=False,
    )

    # 1) min_roi_pct = 25.00% -> REJECTED_ROI
    rule_high = svc.create_rule(
        db_session,
        name="ROI 25",
        allowed_account_ids=[account.id],
        currency="TON",
        max_buy_price=Decimal("150"),
        min_roi_pct=Decimal("25.00"),
        transaction_cost=Decimal("3"),
        conversion_cost=Decimal("2"),
        owner_user_id=user.id,
        commit=False,
    )
    res_low = svc.evaluate_opportunity(
        db_session, rule_id=rule_high.id, listing_id=cand.id, ttl_map=TTL_MAP, now=NOW, commit=False
    )
    assert res_low.decision == "REJECTED_ROI"
    assert res_low.expected_net_profit == Decimal("20.000000000")
    assert res_low.expected_roi_pct == Decimal("20.00")

    # 2) min_roi_pct = 20.00% -> APPROVED_FOR_DRY_RUN (boundary equality)
    rule_eq = svc.create_rule(
        db_session,
        name="ROI 20",
        allowed_account_ids=[account.id],
        currency="TON",
        max_buy_price=Decimal("150"),
        min_roi_pct=Decimal("20.00"),
        transaction_cost=Decimal("3"),
        conversion_cost=Decimal("2"),
        owner_user_id=user.id,
        commit=False,
    )
    res_eq = svc.evaluate_opportunity(
        db_session, rule_id=rule_eq.id, listing_id=cand.id, ttl_map=TTL_MAP, now=NOW, commit=False
    )
    assert res_eq.decision == "APPROVED_FOR_DRY_RUN"
    assert res_eq.expected_roi_pct == Decimal("20.00")

    # 3) min_roi_pct = 10.00% -> APPROVED_FOR_DRY_RUN (ROI above threshold)
    rule_low = svc.create_rule(
        db_session,
        name="ROI 10",
        allowed_account_ids=[account.id],
        currency="TON",
        max_buy_price=Decimal("150"),
        min_roi_pct=Decimal("10.00"),
        transaction_cost=Decimal("3"),
        conversion_cost=Decimal("2"),
        owner_user_id=user.id,
        commit=False,
    )
    res_above = svc.evaluate_opportunity(
        db_session, rule_id=rule_low.id, listing_id=cand.id, ttl_map=TTL_MAP, now=NOW, commit=False
    )
    assert res_above.decision == "APPROVED_FOR_DRY_RUN"
    assert res_above.expected_roi_pct == Decimal("20.00")
    db_session.rollback()


def test_fr16_fx_conversion_documented_missing_and_stale(db_session: Session):
    """Scenarios 5, 6, 7: Cross-currency comparison with valid FX, missing FX, and stale/invalid FX."""
    cmp_svc = CrossMarketComparisonService()
    src_a = _make_source(db_session, "p9_src_a")
    src_b = _make_source(db_session, "p9_src_b")
    ident = _make_gift_identity(db_session)

    # Candidate in TON (80 TON); Reference in STARS (10000 STARS)
    cand = _make_listing(db_session, src_a, ident, price=Decimal("80"), currency="TON")
    _make_listing(db_session, src_b, ident, price=Decimal("10000"), currency="STARS")

    # 6) Missing FX -> CURRENCY_MISMATCH
    res_no_fx = cmp_svc.compare_listing(db_session, listing_id=cand.id, ttl_map=TTL_MAP, now=NOW)
    assert res_no_fx is not None
    assert res_no_fx.status == "CURRENCY_MISMATCH"

    # 5) Documented fresh FX: 1 STARS = 0.01 TON => 10000 STARS = 100 TON
    valid_fx = FxRateQuote(
        base_currency="STARS",
        quote_currency="TON",
        rate=Decimal("0.01"),
        source="documented_test_feed",
        observed_at=NOW - timedelta(seconds=30),
        max_age_seconds=300,
    )
    res_fx = cmp_svc.compare_listing(
        db_session, listing_id=cand.id, ttl_map=TTL_MAP, now=NOW, fx_rate=valid_fx
    )
    assert res_fx is not None
    assert res_fx.status == "COMPARABLE"
    assert res_fx.reference_price == Decimal("100.000000000")
    assert res_fx.price_diff == Decimal("20.000000000")

    # 7) Stale FX -> CURRENCY_MISMATCH
    stale_fx = FxRateQuote(
        base_currency="STARS",
        quote_currency="TON",
        rate=Decimal("0.01"),
        source="documented_test_feed",
        observed_at=NOW - timedelta(seconds=600),
        max_age_seconds=300,
    )
    res_stale = cmp_svc.compare_listing(
        db_session, listing_id=cand.id, ttl_map=TTL_MAP, now=NOW, fx_rate=stale_fx
    )
    assert res_stale is not None
    assert res_stale.status == "CURRENCY_MISMATCH"
    assert any("FX_RATE_STALE" in w for w in res_stale.warnings)

    # Invalid negative rate raises FxConversionError
    bad_fx = FxRateQuote(
        base_currency="STARS",
        quote_currency="TON",
        rate=Decimal("-1"),
        source="documented_test_feed",
        observed_at=NOW,
    )
    with pytest.raises(FxConversionError):
        convert_currency_amount(Decimal("100"), from_currency="STARS", to_currency="TON", fx_rate=bad_fx, now=NOW)
    db_session.rollback()


def test_fr19_wallet_budget_isolation_and_concurrency():
    """Scenarios 8 & 9: Isolated TelegramAccount balances and concurrent purchases cannot overspend."""
    svc = RuleEngineService()
    acc_svc = TelegramAccountService()
    exec_svc = PurchaseExecutionService()
    with SessionLocal() as db:
        user = _make_user(db)
        src_a = _make_source(db, "p9_src_a")
        src_b = _make_source(db, "p9_src_b")
        ident = _make_gift_identity(db)
        a1 = acc_svc.create_account(
            db,
            account_code=f"a1_{uuid.uuid4().hex[:6]}",
            display_name="Acc1",
            connection_state="CONNECTED",
            last_balance_amount=Decimal("100"),
            last_balance_currency="TON",
            owner_user_id=user.id,
            commit=False,
        )
        a2 = acc_svc.create_account(
            db,
            account_code=f"a2_{uuid.uuid4().hex[:6]}",
            display_name="Acc2",
            connection_state="CONNECTED",
            last_balance_amount=Decimal("500"),
            last_balance_currency="TON",
            owner_user_id=user.id,
            commit=False,
        )
        l1 = _make_listing(db, src_a, ident, price=Decimal("80"), fees=Decimal("0"))
        l2 = _make_listing(db, src_a, ident, price=Decimal("80"), fees=Decimal("0"))
        _make_listing(db, src_b, ident, price=Decimal("120"), fees=Decimal("0"))
        rule = svc.create_rule(
            db, name="IsoRule", allowed_account_ids=[a1.id], currency="TON", max_buy_price=Decimal("150"), owner_user_id=user.id, commit=False
        )
        db.commit()
        rule_id, l1_id, l2_id, a1_id, a2_id = rule.id, l1.id, l2.id, a1.id, a2.id

    class _P9Executor:
        def execute_purchase(self, *, account, listing, max_total_cost) -> ExecutionReceipt:
            return ExecutionReceipt(confirmed=True, actual_price=listing.price, fees_paid=Decimal("0"))

    def _run_exec(listing_id: int) -> str:
        with SessionLocal() as s:
            r_obj = s.get(BuyRule, rule_id)
            l_obj = s.get(MarketListing, listing_id)
            assert r_obj is not None and l_obj is not None
            try:
                rec = exec_svc.execute_for_listing(s, rule=r_obj, listing=l_obj, executor=_P9Executor(), commit=True)
                return rec.status
            except ValueError as exc:
                s.rollback()
                return "REJECTED_INSUFFICIENT_BALANCE" if "REJECTED_INSUFFICIENT_BALANCE" in str(exc) else str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        decisions = list(pool.map(_run_exec, [l1_id, l2_id]))

    try:
        assert sorted(decisions) == ["CONFIRMED", "REJECTED_INSUFFICIENT_BALANCE"]
        with SessionLocal() as db:
            assert db.get(TelegramAccount, a1_id).last_balance_amount == Decimal("20.000000000")
            assert db.get(TelegramAccount, a2_id).last_balance_amount == Decimal("500.000000000")
    finally:
        with SessionLocal() as db:
            _cleanup_p9_rows(db)


def test_fr01_clone_rule_creates_new_inactive_rule_without_history(db_session: Session):
    """Scenario 10: Cloning copies config with new ID, inactive state, and zero opportunity history."""
    svc = RuleEngineService()
    acc_svc = TelegramAccountService()
    user = _make_user(db_session)
    src_a = _make_source(db_session, "p9_src_a")
    src_b = _make_source(db_session, "p9_src_b")
    ident = _make_gift_identity(db_session)
    account = acc_svc.create_account(
        db_session,
        account_code=f"ac_{uuid.uuid4().hex[:6]}",
        display_name="AC",
        connection_state="CONNECTED",
        last_balance_amount=Decimal("500"),
        last_balance_currency="TON",
        owner_user_id=user.id,
        commit=False,
    )
    cand = _make_listing(db_session, src_a, ident, price=Decimal("80"), fees=Decimal("0"))
    _make_listing(db_session, src_b, ident, price=Decimal("120"), fees=Decimal("0"))
    orig = svc.create_rule(
        db_session,
        name="OriginalRule",
        allowed_account_ids=[account.id],
        currency="TON",
        max_buy_price=Decimal("100"),
        min_roi_pct=Decimal("15.00"),
        transaction_cost=Decimal("1"),
        conversion_cost=Decimal("2"),
        owner_user_id=user.id,
        commit=False,
    )
    svc.evaluate_opportunity(db_session, rule_id=orig.id, listing_id=cand.id, ttl_map=TTL_MAP, now=NOW, commit=False)

    cloned = svc.clone_rule(db_session, orig.id, new_name="ClonedRule", actor_user_id=user.id, commit=False)
    assert cloned is not None
    assert cloned.id != orig.id
    assert cloned.name == "ClonedRule"
    assert cloned.is_active is False
    assert cloned.min_roi_pct == Decimal("15.00")
    assert cloned.transaction_cost == Decimal("1")
    assert cloned.conversion_cost == Decimal("2")
    cloned_history = list(
        db_session.scalars(select(DryRunOpportunity).where(DryRunOpportunity.rule_id == cloned.id)).all()
    )
    assert cloned_history == []
    db_session.rollback()


def test_fr29_kill_switch_blocks_new_preserves_existing_and_enforces_admin_rbac(db_session: Session):
    """Scenarios 11, 12, 13: Kill switch blocks new approvals, leaves existing records intact, enforces ADMIN RBAC."""
    svc = RuleEngineService()
    admin = _make_user(db_session, "ADMIN")
    operator = _make_user(db_session, "OPERATOR")
    src_a = _make_source(db_session, "p9_src_a")
    src_b = _make_source(db_session, "p9_src_b")
    ident = _make_gift_identity(db_session)
    acc_svc = TelegramAccountService()
    account = acc_svc.create_account(
        db_session,
        account_code=f"ak_{uuid.uuid4().hex[:6]}",
        display_name="AK",
        connection_state="CONNECTED",
        last_balance_amount=Decimal("500"),
        last_balance_currency="TON",
        owner_user_id=admin.id,
        commit=False,
    )
    l1 = _make_listing(db_session, src_a, ident, price=Decimal("80"), fees=Decimal("0"))
    l2 = _make_listing(db_session, src_a, ident, price=Decimal("80"), fees=Decimal("0"))
    _make_listing(db_session, src_b, ident, price=Decimal("120"), fees=Decimal("0"))
    rule = svc.create_rule(
        db_session, name="KSRule", allowed_account_ids=[account.id], currency="TON", max_buy_price=Decimal("150"), owner_user_id=admin.id, commit=False
    )
    first = svc.evaluate_opportunity(db_session, rule_id=rule.id, listing_id=l1.id, ttl_map=TTL_MAP, now=NOW, commit=False)
    assert first.decision == "APPROVED_FOR_DRY_RUN"
    db_session.commit()

    # 13) Non-ADMIN cannot mutate Kill Switch via API
    client = TestClient(app)
    op_token = create_access_token(subject_user_id=operator.id, roles=["OPERATOR"])
    resp_forbidden = client.put(
        "/api/v1/opportunities/kill-switch",
        headers={"Authorization": f"Bearer {op_token}"},
        json={"enabled": True, "reason": "unauthorized"},
    )
    assert resp_forbidden.status_code == 403

    # ADMIN enables Kill Switch via API -> 200 + Audit Log
    admin_token = create_access_token(subject_user_id=admin.id, roles=["ADMIN"])
    resp_ok = client.put(
        "/api/v1/opportunities/kill-switch",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"enabled": True, "reason": "Emergency test stop"},
    )
    assert resp_ok.status_code == 200
    assert resp_ok.json()["kill_switch_enabled"] is True

    audit_row = db_session.scalar(
        select(SecurityAuditLog)
        .where(SecurityAuditLog.action == "KILL_SWITCH_ENABLED")
        .order_by(SecurityAuditLog.id.desc())
    )
    assert audit_row is not None

    # 11) New evaluation is blocked with REJECTED_KILL_SWITCH without touching account balance
    second = svc.evaluate_opportunity(db_session, rule_id=rule.id, listing_id=l2.id, ttl_map=TTL_MAP, now=NOW, commit=True)
    assert second.decision == "REJECTED_KILL_SWITCH"
    db_session.refresh(account)
    assert account.last_balance_amount == Decimal("500.000000000")

    # 12) Existing recorded opportunity remains intact
    existing = db_session.get(DryRunOpportunity, first.id)
    assert existing is not None
    assert existing.decision == "APPROVED_FOR_DRY_RUN"
