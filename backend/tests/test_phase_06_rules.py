"""Integration & unit tests for Phase 06: Rule Engine & Dry-run Opportunity Simulation.

Covers all 10 required dry-run evaluation scenarios, isolated wallet budgets,
treasury separation, Decimal profitability math, duplicate prevention, REST APIs,
and integration with Phase 05 controlled simulation data.
"""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import SessionLocal, engine, get_db
from app.main import app
from app.modules.accounts.models import TelegramAccount
from app.modules.accounts.service import TelegramAccountService
from app.modules.auth.security import create_access_token
from app.modules.execution.models import PurchaseRecord
from app.modules.execution.service import ExecutionReceipt, PurchaseExecutionService
from app.modules.ledger.models import GiftOwnership
from app.modules.listings.models import MarketListing
from app.modules.listings.repository import upsert_listing_with_observation
from app.modules.marketplaces.contracts import GiftIdentity, ListingStatus, MarketListingDTO
from app.modules.marketplaces.models import IngestionRun, MarketDataSource, SourceStatus
from app.modules.marketplaces.simulation import SIMULATION_TTL_MAP, run_controlled_simulation
from app.modules.pricing.models import PriceObservation
from app.modules.rules.engine import RuleEngineService
from app.modules.rules.models import BuyRule, DryRunOpportunity
from app.modules.users.bootstrap import ensure_default_roles
from app.modules.users.models import User, UserRole


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)
    try:
        yield session
    finally:
        session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()


@pytest.fixture
def api_client(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    settings = Settings(
        app_env="development",
        source_freshness_ttl_seconds={**SIMULATION_TTL_MAP, "s1": 600, "s2": 600},
        clock_skew_tolerance_seconds=0,
        jwt_secret_key="p06_" + "k" * 40,
    )
    for mod in (
        "app.api.v1.listings.get_settings",
        "app.api.v1.pricing.get_settings",
        "app.api.v1.monitoring.get_settings",
        "app.api.v1.opportunities.get_settings",
        "app.modules.auth.dependencies.get_settings",
    ):
        monkeypatch.setattr(mod, lambda s=settings: s)

    monkeypatch.setattr(db_session, "commit", db_session.flush)
    roles = ensure_default_roles(db_session)
    user = User(
        email="p06_admin@example.com",
        username="p06_admin",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$test$test",
        is_active=True,
        is_superuser=True,
    )
    db_session.add(user)
    db_session.flush()
    db_session.add(UserRole(user_id=user.id, role_id=roles["ADMIN"].id))
    db_session.flush()
    token = create_access_token(subject_user_id=user.id, roles=["ADMIN"], settings=settings)

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


def _setup_pair(
    db: Session,
    *,
    cand_price: Decimal = Decimal("80.00"),
    ref_price: Decimal = Decimal("100.00"),
    fees: Decimal | None = Decimal("2.00"),
    cand_currency: str = "TON",
    ref_currency: str = "TON",
    backdrop: str | None = "Midnight",
    cand_observed_at: datetime | None = None,
    now: datetime | None = None,
) -> tuple[MarketListing, MarketListing]:
    now = now or datetime.now(timezone.utc)
    s1 = MarketDataSource(code="s1", name="S1", status=SourceStatus.ENABLED.value, is_read_only=True, is_enabled=True)
    s2 = MarketDataSource(code="s2", name="S2", status=SourceStatus.ENABLED.value, is_read_only=True, is_enabled=True)
    db.add_all([s1, s2])
    db.flush()
    r1 = IngestionRun(source_id=s1.id, status="SUCCESS", started_at=now, finished_at=now)
    r2 = IngestionRun(source_id=s2.id, status="SUCCESS", started_at=now, finished_at=now)
    db.add_all([r1, r2])
    db.flush()

    cand, _ = upsert_listing_with_observation(
        db,
        source=s1,
        dto=MarketListingDTO(
            market="s1",
            listing_id="cand-1",
            gift=GiftIdentity("Pepe", "Gold", backdrop, "Crown"),
            price=cand_price,
            currency=cand_currency,
            fees=fees,
            observed_at=cand_observed_at or now,
            status=ListingStatus.ACTIVE,
            is_test_mock=False,
        ),
        ingestion_run_id=r1.id,
    )
    ref, _ = upsert_listing_with_observation(
        db,
        source=s2,
        dto=MarketListingDTO(
            market="s2",
            listing_id="ref-1",
            gift=GiftIdentity("Pepe", "Gold", backdrop, "Crown"),
            price=ref_price,
            currency=ref_currency,
            fees=Decimal("0"),
            observed_at=now,
            status=ListingStatus.ACTIVE,
            is_test_mock=False,
        ),
        ingestion_run_id=r2.id,
    )
    db.flush()
    return cand, ref


def test_rule_engine_all_ten_scenarios(db_session: Session) -> None:
    svc = RuleEngineService()
    acc_svc = TelegramAccountService()
    now = datetime.now(timezone.utc)
    ttl = {"s1": 600, "s2": 600}

    test_owner = User(
        email="phase06_owner@example.com",
        username="phase06_owner",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$test$test",
    )
    db_session.add(test_owner)
    db_session.flush()

    # Two isolated Telegram accounts with independent balances
    acc_ok = acc_svc.create_account(
        db_session,
        account_code="acc_1",
        display_name="Telegram Account 1",
        connection_state="CONNECTED",
        last_balance_amount=Decimal("100"),
        last_balance_currency="TON",
        owner_user_id=test_owner.id,
        commit=False,
    )
    acc_low = acc_svc.create_account(
        db_session,
        account_code="acc_low",
        display_name="Low Balance Account",
        connection_state="CONNECTED",
        last_balance_amount=Decimal("50"),
        last_balance_currency="TON",
        owner_user_id=test_owner.id,
        commit=False,
    )

    cand, _ = _setup_pair(db_session, cand_price=Decimal("80.00"), ref_price=Decimal("100.00"), fees=Decimal("2.00"), now=now)

    # 1) Approved for dry-run + Decimal math
    rule_ok = svc.create_rule(
        db_session,
        name="Pepe TON Rule",
        allowed_account_ids=[acc_ok.id],
        currency="TON",
        max_buy_price=Decimal("85.00"),
        min_discount_pct=Decimal("15.00"),
        min_expected_profit=Decimal("10.00"),
        owner_user_id=test_owner.id,
        commit=False,
    )
    res_ok = svc.evaluate_opportunity(db_session, rule_id=rule_ok.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False)
    assert res_ok.decision == "APPROVED_FOR_DRY_RUN"
    assert res_ok.selected_account_id == acc_ok.id
    assert res_ok.price_diff == Decimal("20.00")
    assert res_ok.discount_pct == Decimal("20.00")
    assert res_ok.known_fees == Decimal("2.00")
    assert res_ok.expected_net_profit == Decimal("18.00")
    assert res_ok.expected_roi_pct == Decimal("21.95")

    # 2) Duplicate prevention on same (rule_id, listing_id)
    res_dup = svc.evaluate_opportunity(db_session, rule_id=rule_ok.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False)
    assert res_dup.decision == "REJECTED_DUPLICATE"

    # 3) Price above max_buy_price -> REJECTED_PRICE_LIMIT
    rule_price = svc.create_rule(
        db_session, name="Low Max Price", allowed_account_ids=[acc_ok.id], currency="TON", max_buy_price=Decimal("70.00"), owner_user_id=test_owner.id, commit=False
    )
    assert svc.evaluate_opportunity(db_session, rule_id=rule_price.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False).decision == "REJECTED_PRICE_LIMIT"

    # 4) Discount below min_discount_pct -> REJECTED_DISCOUNT
    rule_disc = svc.create_rule(
        db_session, name="High Discount", allowed_account_ids=[acc_ok.id], currency="TON", max_buy_price=Decimal("90.00"), min_discount_pct=Decimal("30.00"), owner_user_id=test_owner.id, commit=False
    )
    assert svc.evaluate_opportunity(db_session, rule_id=rule_disc.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False).decision == "REJECTED_DISCOUNT"

    # 5) Profit below min_expected_profit -> REJECTED_PROFIT
    rule_prof = svc.create_rule(
        db_session, name="High Profit", allowed_account_ids=[acc_ok.id], currency="TON", max_buy_price=Decimal("90.00"), min_expected_profit=Decimal("25.00"), owner_user_id=test_owner.id, commit=False
    )
    assert svc.evaluate_opportunity(db_session, rule_id=rule_prof.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False).decision == "REJECTED_PROFIT"

    # 6) Insufficient account balance (never pools or falls back to other accounts) -> REJECTED_INSUFFICIENT_BALANCE
    rule_budget = svc.create_rule(
        db_session, name="Low Account Rule", allowed_account_ids=[acc_low.id], currency="TON", max_buy_price=Decimal("90.00"), owner_user_id=test_owner.id, commit=False
    )
    assert svc.evaluate_opportunity(db_session, rule_id=rule_budget.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False).decision == "REJECTED_INSUFFICIENT_BALANCE"

    # 7) Currency mismatch -> REJECTED_CURRENCY
    rule_stars = svc.create_rule(
        db_session, name="Stars Rule", allowed_account_ids=[acc_ok.id], currency="STARS", max_buy_price=Decimal("90.00"), owner_user_id=test_owner.id, commit=False
    )
    assert svc.evaluate_opportunity(db_session, rule_id=rule_stars.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False).decision == "REJECTED_CURRENCY"

    # 8) Stale listing -> REJECTED_STALE_DATA
    cand.observed_at = now - timedelta(seconds=1200)
    db_session.flush()
    rule_fresh = svc.create_rule(
        db_session, name="Fresh Check", allowed_account_ids=[acc_ok.id], currency="TON", max_buy_price=Decimal("90.00"), owner_user_id=test_owner.id, commit=False
    )
    assert svc.evaluate_opportunity(db_session, rule_id=rule_fresh.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False).decision == "REJECTED_STALE_DATA"
    cand.observed_at = now

    # 9) Unknown fees -> INSUFFICIENT_DATA when require_known_fees=True;
    #    when require_known_fees=False (and no profit/ROI threshold), allows evaluation with NULL profit/ROI
    cand.fees = None
    db_session.flush()
    rule_require_fees = svc.create_rule(
        db_session,
        name="Require Known Fees",
        allowed_account_ids=[acc_ok.id],
        currency="TON",
        max_buy_price=Decimal("90.00"),
        require_known_fees=True,
        owner_user_id=test_owner.id,
        commit=False,
    )
    res_req_fees = svc.evaluate_opportunity(db_session, rule_id=rule_require_fees.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False)
    assert res_req_fees.decision == "INSUFFICIENT_DATA"

    rule_no_fee_bypass = svc.create_rule(
        db_session,
        name="No Fee Bypass",
        allowed_account_ids=[acc_ok.id],
        currency="TON",
        max_buy_price=Decimal("90.00"),
        require_known_fees=False,
        owner_user_id=test_owner.id,
        commit=False,
    )
    res_no_fees = svc.evaluate_opportunity(db_session, rule_id=rule_no_fee_bypass.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False)
    assert res_no_fees.decision == "APPROVED_FOR_DRY_RUN"
    assert res_no_fees.known_fees is None
    assert res_no_fees.expected_net_profit is None
    assert res_no_fees.expected_roi_pct is None

    # 10) Partial gift identity -> INSUFFICIENT_DATA
    cand.gift_identity.backdrop = None
    db_session.flush()
    assert svc.evaluate_opportunity(db_session, rule_id=rule_fresh.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False).decision == "INSUFFICIENT_DATA"


def test_phase_06_api_and_phase_05_dry_run_cycle(
    db_session: Session, api_client: TestClient
) -> None:
    now = datetime.now(timezone.utc)
    run_controlled_simulation(db_session, price_round=2, now=now, commit=False)
    api_owner = User(
        email="phase06_api@example.com",
        username="phase06_api",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$test$test",
    )
    db_session.add(api_owner)
    db_session.flush()

    # Out-of-scope wallet endpoint is removed from operational API; BuyRule creates directly without wallet_id
    w_resp = api_client.get("/api/v1/opportunities/wallets")
    assert w_resp.status_code == 404

    r_resp = api_client.post(
        "/api/v1/opportunities/rules",
        json={
            "name": "Sim Pepe Rule",
            "currency": "TON",
            "max_buy_price": "90.00",
            "min_discount_pct": "10.00",
            "min_expected_profit": "5.00",
            "collection": "Plush Pepe",
            "require_known_fees": True,
            "allow_mock": True,
        },
    )
    assert r_resp.status_code == 201
    rule_id = r_resp.json()["id"]

    # Patch rule
    patch_resp = api_client.patch(
        f"/api/v1/opportunities/rules/{rule_id}",
        json={"max_buy_price": "95.00"},
    )
    assert patch_resp.status_code == 200
    assert Decimal(patch_resp.json()["max_buy_price"]) == Decimal("95.00")

    # Find alpha-pepe-1 from Phase 05 simulation
    listings = api_client.get("/api/v1/listings?include_mock=true&source_code=mock_alpha&collection=Plush%20Pepe").json()["items"]
    alpha_pepe = next(x for x in listings if x["external_listing_id"] == "alpha-pepe-1")

    # Evaluate against Phase 05 listing (fees=None -> INSUFFICIENT_DATA because require_known_fees=True)
    eval_resp = api_client.post(
        "/api/v1/opportunities/evaluate",
        json={"rule_id": rule_id, "listing_id": alpha_pepe["id"], "include_mock": True},
    )
    assert eval_resp.status_code == 200
    assert eval_resp.json()["decision"] == "INSUFFICIENT_DATA"

    list_opps = api_client.get("/api/v1/opportunities?include_mock=true").json()
    assert list_opps["total"] == 1


def test_concurrent_budget_and_duplicate_locking_on_postgres() -> None:
    """Real PostgreSQL concurrency tests using two simultaneous threads/transactions on TelegramAccount."""
    svc = RuleEngineService()
    acc_svc = TelegramAccountService()
    exec_svc = PurchaseExecutionService()
    now = datetime.now(timezone.utc)

    created_ids: dict[str, list[int]] = {"sources": [], "runs": [], "listings": [], "rules": [], "accounts": [], "users": []}
    try:
        with SessionLocal() as setup_db:
            conc_owner = User(
                email="conc_owner@example.com",
                username="conc_owner",
                password_hash="$argon2id$v=19$m=65536,t=3,p=4$test$test",
            )
            setup_db.add(conc_owner)
            setup_db.flush()
            created_ids["users"].append(conc_owner.id)
            account = acc_svc.create_account(
                setup_db,
                account_code="conc_acc_100",
                display_name="Concurrent Account 100",
                connection_state="CONNECTED",
                last_balance_amount=Decimal("100.00"),
                last_balance_currency="TON",
                owner_user_id=conc_owner.id,
                commit=False,
            )
            s1 = MarketDataSource(code="conc_s1", name="C1", status=SourceStatus.ENABLED.value, is_read_only=True, is_enabled=True)
            s2 = MarketDataSource(code="conc_s2", name="C2", status=SourceStatus.ENABLED.value, is_read_only=True, is_enabled=True)
            setup_db.add_all([s1, s2])
            setup_db.flush()
            r1 = IngestionRun(source_id=s1.id, status="SUCCESS", started_at=now, finished_at=now)
            r2 = IngestionRun(source_id=s2.id, status="SUCCESS", started_at=now, finished_at=now)
            setup_db.add_all([r1, r2])
            setup_db.flush()

            l1, _ = upsert_listing_with_observation(
                setup_db,
                source=s1,
                dto=MarketListingDTO(
                    market="conc_s1",
                    listing_id="conc-l1",
                    gift=GiftIdentity("ConcPepe", "Gold", "Midnight", "Crown"),
                    price=Decimal("68.00"),
                    currency="TON",
                    fees=Decimal("2.00"),
                    observed_at=now,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=False,
                ),
                ingestion_run_id=r1.id,
            )
            l2, _ = upsert_listing_with_observation(
                setup_db,
                source=s1,
                dto=MarketListingDTO(
                    market="conc_s1",
                    listing_id="conc-l2",
                    gift=GiftIdentity("ConcPepe", "Gold", "Midnight", "Crown"),
                    price=Decimal("68.00"),
                    currency="TON",
                    fees=Decimal("2.00"),
                    observed_at=now,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=False,
                ),
                ingestion_run_id=r1.id,
            )
            upsert_listing_with_observation(
                setup_db,
                source=s2,
                dto=MarketListingDTO(
                    market="conc_s2",
                    listing_id="conc-ref",
                    gift=GiftIdentity("ConcPepe", "Gold", "Midnight", "Crown"),
                    price=Decimal("100.00"),
                    currency="TON",
                    fees=Decimal("0"),
                    observed_at=now,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=False,
                ),
                ingestion_run_id=r2.id,
            )
            rule = svc.create_rule(
                setup_db,
                name="Conc Rule",
                allowed_account_ids=[account.id],
                currency="TON",
                max_buy_price=Decimal("80.00"),
                min_discount_pct=Decimal("10.00"),
                min_expected_profit=Decimal("5.00"),
                owner_user_id=conc_owner.id,
                commit=False,
            )
            setup_db.commit()
            created_ids["accounts"].append(account.id)
            created_ids["rules"].append(rule.id)
            created_ids["sources"].extend([s1.id, s2.id])
            created_ids["runs"].extend([r1.id, r2.id])
            created_ids["listings"].extend([l1.id, l2.id])
            account_id, rule_id, l1_id, l2_id = account.id, rule.id, l1.id, l2.id

        class _ConcExecutor:
            def execute_purchase(self, *, account, listing, max_total_cost) -> ExecutionReceipt:
                return ExecutionReceipt(confirmed=True, actual_price=listing.price, fees_paid=listing.fees or Decimal("0"))

        # Case 1: Two concurrent threads buying 70 TON each on a 100 TON account
        barrier1 = threading.Barrier(2)
        outcomes1: list[str] = []
        lock1 = threading.Lock()

        def _worker_balance(lid: int) -> None:
            barrier1.wait()
            with SessionLocal() as tdb:
                r_obj = tdb.get(BuyRule, rule_id)
                l_obj = tdb.get(MarketListing, lid)
                assert r_obj is not None and l_obj is not None
                try:
                    rec = exec_svc.execute_for_listing(
                        tdb, rule=r_obj, listing=l_obj, executor=_ConcExecutor(), commit=True
                    )
                    res_tag = rec.status
                except ValueError as exc:
                    tdb.rollback()
                    res_tag = "REJECTED_INSUFFICIENT_BALANCE" if "REJECTED_INSUFFICIENT_BALANCE" in str(exc) else str(exc)
                with lock1:
                    outcomes1.append(res_tag)

        t1 = threading.Thread(target=_worker_balance, args=(l1_id,))
        t2 = threading.Thread(target=_worker_balance, args=(l2_id,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert sorted(outcomes1) == ["CONFIRMED", "REJECTED_INSUFFICIENT_BALANCE"]
        with SessionLocal() as check_db:
            acc_check = check_db.get(TelegramAccount, account_id)
            assert acc_check is not None
            assert acc_check.last_balance_amount == Decimal("30.000000000")

        # Case 2: Two concurrent threads evaluating the exact same (rule_id, l3_id) after topping up account
        with SessionLocal() as topup_db:
            acc_top = acc_svc.update_account(
                topup_db,
                account_id,
                last_balance_amount=Decimal("300.00"),
                commit=False,
            )
            assert acc_top is not None
            s1_obj = topup_db.get(MarketDataSource, created_ids["sources"][0])
            assert s1_obj is not None
            l3, _ = upsert_listing_with_observation(
                topup_db,
                source=s1_obj,
                dto=MarketListingDTO(
                    market="conc_s1",
                    listing_id="conc-l3",
                    gift=GiftIdentity("ConcPepe", "Gold", "Midnight", "Crown"),
                    price=Decimal("68.00"),
                    currency="TON",
                    fees=Decimal("2.00"),
                    observed_at=now,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=False,
                ),
                ingestion_run_id=created_ids["runs"][0],
            )
            topup_db.commit()
            l3_id = l3.id
            created_ids["listings"].append(l3_id)

        barrier2 = threading.Barrier(2)
        decisions2: list[str] = []
        lock2 = threading.Lock()
        ttl = {"conc_s1": 600, "conc_s2": 600}

        def _worker_dup() -> None:
            barrier2.wait()
            with SessionLocal() as tdb:
                res = svc.evaluate_opportunity(
                    tdb, rule_id=rule_id, listing_id=l3_id, ttl_map=ttl, now=now, commit=True
                )
                with lock2:
                    decisions2.append(res.decision)

        d1 = threading.Thread(target=_worker_dup)
        d2 = threading.Thread(target=_worker_dup)
        d1.start()
        d2.start()
        d1.join()
        d2.join()

        assert sorted(decisions2) == ["APPROVED_FOR_DRY_RUN", "REJECTED_DUPLICATE"]
        with SessionLocal() as check_db2:
            approved_count = len(
                list(
                    check_db2.scalars(
                        select(DryRunOpportunity.id).where(
                            DryRunOpportunity.rule_id == rule_id,
                            DryRunOpportunity.listing_id == l3_id,
                            DryRunOpportunity.decision == "APPROVED_FOR_DRY_RUN",
                        )
                    ).all()
                )
            )
            assert approved_count == 1
    finally:
        with SessionLocal() as clean_db:
            if created_ids["accounts"]:
                clean_db.execute(delete(GiftOwnership).where(GiftOwnership.account_id.in_(created_ids["accounts"])))
                clean_db.execute(delete(PurchaseRecord).where(PurchaseRecord.account_id.in_(created_ids["accounts"])))
            if created_ids["rules"]:
                clean_db.execute(delete(DryRunOpportunity).where(DryRunOpportunity.rule_id.in_(created_ids["rules"])))
                clean_db.execute(delete(BuyRule).where(BuyRule.id.in_(created_ids["rules"])))
            if created_ids["accounts"]:
                clean_db.execute(delete(TelegramAccount).where(TelegramAccount.id.in_(created_ids["accounts"])))
            if created_ids["users"]:
                clean_db.execute(delete(User).where(User.id.in_(created_ids["users"])))
            if created_ids["sources"]:
                clean_db.execute(delete(PriceObservation).where(PriceObservation.source_id.in_(created_ids["sources"])))
                clean_db.execute(delete(MarketListing).where(MarketListing.source_id.in_(created_ids["sources"])))
                clean_db.execute(delete(IngestionRun).where(IngestionRun.source_id.in_(created_ids["sources"])))
                clean_db.execute(delete(MarketDataSource).where(MarketDataSource.id.in_(created_ids["sources"])))
            clean_db.commit()


def test_rollback_on_opportunity_save_failure(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If saving DryRunOpportunity fails, transaction rolls back cleanly and account stays untouched."""
    svc = RuleEngineService()
    acc_svc = TelegramAccountService()
    now = datetime.now(timezone.utc)
    ttl = {"s1": 600, "s2": 600}

    rb_owner = User(
        email="rb_owner@example.com",
        username="rb_owner",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$test$test",
    )
    db_session.add(rb_owner)
    db_session.flush()
    account = acc_svc.create_account(
        db_session,
        account_code="rb_acc",
        display_name="Rollback Account",
        connection_state="CONNECTED",
        last_balance_amount=Decimal("200"),
        last_balance_currency="TON",
        owner_user_id=rb_owner.id,
        commit=False,
    )
    cand, _ = _setup_pair(db_session, cand_price=Decimal("80.00"), ref_price=Decimal("100.00"), fees=Decimal("2.00"), now=now)
    rule = svc.create_rule(
        db_session, name="Rollback Rule", allowed_account_ids=[account.id], currency="TON", max_buy_price=Decimal("90.00"), owner_user_id=rb_owner.id, commit=False
    )
    db_session.flush()

    original_add = db_session.add

    def _failing_add(instance: object) -> None:
        if isinstance(instance, DryRunOpportunity):
            raise RuntimeError("Simulated DB failure while persisting opportunity")
        original_add(instance)

    monkeypatch.setattr(db_session, "add", _failing_add)
    with pytest.raises(RuntimeError, match="Simulated DB failure"):
        with db_session.begin_nested():
            svc.evaluate_opportunity(db_session, rule_id=rule.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False)

    monkeypatch.undo()
    db_session.refresh(account)
    assert account.last_balance_amount == Decimal("200")
    assert db_session.scalar(select(DryRunOpportunity.id).where(DryRunOpportunity.rule_id == rule.id)) is None

    # Account & rule remain usable after rollback
    ok_res = svc.evaluate_opportunity(db_session, rule_id=rule.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False)
    assert ok_res.decision == "APPROVED_FOR_DRY_RUN"


def test_db_rejects_negative_telegram_account_balance(db_session: Session) -> None:
    """PostgreSQL CheckConstraint rejects negative last_balance_amount on telegram_accounts."""
    acc_svc = TelegramAccountService()
    bounds_owner = User(
        email="bounds_owner@example.com",
        username="bounds_owner",
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$test$test",
    )
    db_session.add(bounds_owner)
    db_session.flush()
    account = acc_svc.create_account(
        db_session,
        account_code="db_bounds_acc",
        display_name="DB Bounds Account",
        connection_state="CONNECTED",
        last_balance_amount=Decimal("100.00"),
        last_balance_currency="TON",
        owner_user_id=bounds_owner.id,
        commit=False,
    )
    db_session.flush()

    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            account.last_balance_amount = Decimal("-1.00")
            db_session.flush()
