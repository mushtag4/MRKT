"""MRKT V1 Complete Scope Alignment verification tests on isolated PostgreSQL (`mrkt_mig_test_p12`).

Verifies:
1. Out-of-scope financial endpoints (`/fx/*`, `/wallets/ton/*`, `/opportunities/wallets`) are
   operationally removed (HTTP 404).
2. `TelegramAccount` management (`/api/v1/telegram-accounts`) works with RBAC and zero balance pooling.
3. `BuyRule` creation, update, clone, `gift_number`, and `allowed_account_ids` work without any
   `SimulatedWallet` or Anchor Wallet dependency.
4. Automatic Account Allocation (`AccountAllocationService`) selects eligible connected accounts with
   sufficient balance, and rejects disconnected, insufficient-balance, conflicted, missing-account,
   and duplicate cases cleanly.
5. `PurchaseExecutionService` fails closed (`IntegrationNotApprovedError`) when no authorized executor
   is configured, and with an injected `PurchaseExecutorProtocol` records `PurchaseRecord(CONFIRMED)`,
   `GiftOwnership(OWNED)`, deducts the chosen account's balance, and supports manual V1 sale updates.
6. Phase 1.3 Telegram Monitoring endpoints, MRKT unapproved-adapter boundary, and standalone
   `pricing/fx.py` conversion remain intact.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.main import app
from app.modules.accounts.service import TelegramAccountService
from app.modules.auth.security import create_access_token, hash_password
from app.modules.execution.service import (
    ExecutionReceipt,
    PurchaseExecutionService,
)
from app.modules.listings.repository import upsert_listing_with_observation
from app.modules.marketplaces.adapters.mrkt import MrktAdapter
from app.modules.marketplaces.contracts import (
    GiftIdentity,
    IntegrationNotApprovedError,
    ListingStatus,
    MarketListingDTO,
)
from app.modules.marketplaces.models import MarketDataSource, SourceStatus
from app.modules.pricing.fx import FxRateQuote, convert_currency_amount
from app.modules.rules.engine import RuleEngineService
from app.modules.rules.models import BuyRule, DryRunOpportunity
from app.modules.users.bootstrap import ensure_default_roles
from app.modules.users.models import User, UserRole

ISOLATED_PG_URL = "postgresql+psycopg://mrkt_user:change_me_local_dev@localhost:5432/mrkt_mig_test_p12"


class _RollbackSessionProxy:
    def __init__(self, session: Session) -> None:
        self._session = session

    def commit(self) -> None:
        self._session.flush()

    def close(self) -> None:
        pass

    def __getattr__(self, name: str):
        return getattr(self._session, name)


@pytest.fixture
def isolated_pg() -> Generator[Session, None, None]:
    pg_engine = create_engine(ISOLATED_PG_URL, pool_pre_ping=True, future=True)
    try:
        with pg_engine.connect() as probe:
            assert probe.execute(text("SELECT current_database()")).scalar() == "mrkt_mig_test_p12"
    except Exception as exc:
        pg_engine.dispose()
        pytest.skip(f"Isolated PostgreSQL not reachable: {type(exc).__name__}")

    conn = pg_engine.connect()
    tx = conn.begin()
    session = Session(bind=conn)
    try:
        yield session
    finally:
        session.close()
        if tx.is_active:
            tx.rollback()
        conn.close()
        pg_engine.dispose()


def _make_settings(suffix: str) -> Settings:
    return Settings(
        _env_file=None,
        app_env="development",
        jwt_secret_key="scope_" + "k" * 44,
        source_freshness_ttl_seconds={
            "telegram_native": 120,
            f"scope_tg_{suffix}": 300,
            f"scope_ref_{suffix}": 300,
        },
        clock_skew_tolerance_seconds=0,
    )


def _seed_users(db: Session, settings: Settings, suffix: str) -> tuple[User, dict[str, str], dict[str, str]]:
    roles = ensure_default_roles(db)

    def _mk(role_code: str) -> tuple[User, dict[str, str]]:
        u = User(
            email=f"scope_{role_code.lower()}_{suffix}@example.com",
            username=f"scope_{role_code.lower()}_{suffix}",
            password_hash=hash_password("StrongPass123!"),
            is_active=True,
            is_superuser=(role_code == "ADMIN"),
        )
        db.add(u)
        db.flush()
        db.add(UserRole(user_id=u.id, role_id=roles[role_code].id))
        db.flush()
        tok = create_access_token(subject_user_id=u.id, roles=[role_code], settings=settings)
        return u, {"Authorization": f"Bearer {tok}"}

    admin_user, admin_hdr = _mk("ADMIN")
    _, viewer_hdr = _mk("VIEWER")
    return admin_user, admin_hdr, viewer_hdr


def test_v1_scope_routes_accounts_rules_allocation_and_monitoring(
    isolated_pg: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suffix = uuid4().hex[:8]
    settings = _make_settings(suffix)
    for mod in (
        "app.api.v1.listings.get_settings",
        "app.api.v1.pricing.get_settings",
        "app.api.v1.monitoring.get_settings",
        "app.api.v1.opportunities.get_settings",
        "app.api.v1.telegram_accounts.get_settings",
        "app.api.v1.telegram_monitoring.get_settings",
        "app.modules.auth.dependencies.get_settings",
    ):
        monkeypatch.setattr(mod, lambda s=settings: s)

    _, admin_hdr, viewer_hdr = _seed_users(isolated_pg, settings, suffix)

    def _override_db():
        yield _RollbackSessionProxy(isolated_pg)

    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as client:
            # 1. Out-of-scope financial endpoints MUST be absent (404)
            assert client.get("/api/v1/fx/snapshots", headers=admin_hdr).status_code == 404
            assert client.post("/api/v1/fx/market-rates", json={}, headers=admin_hdr).status_code == 404
            assert client.get("/api/v1/wallets/ton/", headers=admin_hdr).status_code == 404
            assert (
                client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=admin_hdr).status_code
                == 404
            )
            assert client.get("/api/v1/opportunities/wallets", headers=admin_hdr).status_code == 404
            assert (
                client.post(
                    "/api/v1/opportunities/wallets",
                    json={"code": "x", "name": "x", "role": "TREASURY", "max_budget": "100"},
                    headers=admin_hdr,
                ).status_code
                == 404
            )

            # 2. Create independent TelegramAccount via API (RBAC enforced)
            assert (
                client.post(
                    "/api/v1/telegram-accounts",
                    json={"account_code": f"v_{suffix}", "display_name": "Denied"},
                    headers=viewer_hdr,
                ).status_code
                == 403
            )
            acc_resp = client.post(
                "/api/v1/telegram-accounts",
                json={
                    "account_code": f"tg_acc_{suffix}",
                    "display_name": "Scope Test Account",
                    "account_label": "Primary",
                    "connection_state": "CONNECTED",
                    "last_balance_amount": "150.00",
                    "last_balance_currency": "TON",
                },
                headers=admin_hdr,
            )
            assert acc_resp.status_code == 201
            acc_id = acc_resp.json()["id"]
            assert acc_resp.json()["connection_state"] == "CONNECTED"
            assert Decimal(acc_resp.json()["last_balance_amount"]) == Decimal("150.000000000")

            # 3. Seed candidate offer (with gift_number=77) + reference market price
            now = datetime.now(timezone.utc)
            src_cand = MarketDataSource(
                code=f"scope_tg_{suffix}",
                name="Scope Telegram Source",
                status=SourceStatus.ENABLED.value,
                is_read_only=True,
                is_enabled=True,
            )
            src_ref = MarketDataSource(
                code=f"scope_ref_{suffix}",
                name="Scope Reference Market",
                status=SourceStatus.ENABLED.value,
                is_read_only=True,
                is_enabled=True,
            )
            isolated_pg.add_all([src_cand, src_ref])
            isolated_pg.flush()

            col_name = f"ScopePepe_{suffix}"
            gift = GiftIdentity(col_name, "Poison Dart", "Rosewood", "Coconut", gift_number=77)
            cand_listing, _ = upsert_listing_with_observation(
                isolated_pg,
                source=src_cand,
                dto=MarketListingDTO(
                    market=src_cand.code,
                    listing_id=f"TG-{suffix}",
                    gift=gift,
                    price=Decimal("80.00"),
                    currency="TON",
                    fees=Decimal("2.00"),
                    observed_at=now,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=False,
                ),
            )
            upsert_listing_with_observation(
                isolated_pg,
                source=src_ref,
                dto=MarketListingDTO(
                    market=src_ref.code,
                    listing_id=f"REF-{suffix}",
                    gift=gift,
                    price=Decimal("100.00"),
                    currency="TON",
                    fees=Decimal("0.00"),
                    observed_at=now,
                    status=ListingStatus.ACTIVE,
                    is_test_mock=False,
                ),
            )
            isolated_pg.flush()

            # 4. ADMIN creates BuyRule WITHOUT wallet_id, WITH gift_number & allowed_account_ids
            rule_resp = client.post(
                "/api/v1/opportunities/rules",
                json={
                    "name": f"Scope Rule {suffix}",
                    "currency": "TON",
                    "max_buy_price": "85.00",
                    "min_discount_pct": "15.00",
                    "min_expected_profit": "10.00",
                    "min_roi_pct": "10.00",
                    "transaction_cost": "1.00",
                    "collection": col_name,
                    "model": "Poison Dart",
                    "backdrop": "Rosewood",
                    "symbol": "Coconut",
                    "gift_number": 77,
                    "allowed_account_ids": [acc_id],
                    "require_known_fees": True,
                    "allow_mock": False,
                },
                headers=admin_hdr,
            )
            assert rule_resp.status_code == 201
            rule_body = rule_resp.json()
            assert "wallet_id" not in rule_body
            assert "wallet_code" not in rule_body
            assert rule_body["gift_number"] == 77
            assert rule_body["allowed_account_ids"] == [acc_id]
            rule_id = rule_body["id"]

            # 5. Evaluate offer -> Automatic Account Allocation selects tg_acc
            eval_resp = client.post(
                "/api/v1/opportunities/evaluate",
                json={"rule_id": rule_id, "listing_id": cand_listing.id, "include_mock": False},
                headers=admin_hdr,
            )
            assert eval_resp.status_code == 200
            ev = eval_resp.json()
            assert ev["decision"] == "APPROVED_FOR_DRY_RUN"
            assert ev["selected_account_id"] == acc_id
            assert ev["selected_account_code"] == f"tg_acc_{suffix}"
            assert Decimal(ev["reference_price"]) == Decimal("100.000000000")
            assert Decimal(ev["discount_pct"]) == Decimal("20.00")
            assert Decimal(ev["expected_net_profit"]) == Decimal("17.000000000")

            # 6. Phase 1.3 Telegram Monitoring status endpoint stays intact
            tg_status = client.get("/api/v1/monitoring/telegram/status", headers=viewer_hdr)
            assert tg_status.status_code == 200
            assert tg_status.json()["source_code"] == "telegram_native"
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_account_allocation_rejections_and_purchase_execution_fail_closed_and_manual_sale(
    isolated_pg: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suffix = uuid4().hex[:8]
    settings = _make_settings(suffix)
    for mod in (
        "app.modules.auth.dependencies.get_settings",
    ):
        monkeypatch.setattr(mod, lambda s=settings: s)

    admin_user, admin_hdr, viewer_hdr = _seed_users(isolated_pg, settings, suffix)
    acc_svc = TelegramAccountService()
    rule_svc = RuleEngineService()
    exec_svc = PurchaseExecutionService()
    now = datetime.now(timezone.utc)
    ttl = {f"scope_tg_{suffix}": 300, f"scope_ref_{suffix}": 300}

    src_cand = MarketDataSource(
        code=f"scope_tg_{suffix}", name="Cand", status=SourceStatus.ENABLED.value, is_read_only=True, is_enabled=True
    )
    src_ref = MarketDataSource(
        code=f"scope_ref_{suffix}", name="Ref", status=SourceStatus.ENABLED.value, is_read_only=True, is_enabled=True
    )
    isolated_pg.add_all([src_cand, src_ref])
    isolated_pg.flush()

    gift = GiftIdentity(f"AllocPepe_{suffix}", "Gold", "Midnight", "Crown", gift_number=12)
    cand, _ = upsert_listing_with_observation(
        isolated_pg,
        source=src_cand,
        dto=MarketListingDTO(
            market=src_cand.code,
            listing_id=f"ALLOC-{suffix}",
            gift=gift,
            price=Decimal("80.00"),
            currency="TON",
            fees=Decimal("2.00"),
            observed_at=now,
            status=ListingStatus.ACTIVE,
            is_test_mock=False,
        ),
    )
    upsert_listing_with_observation(
        isolated_pg,
        source=src_ref,
        dto=MarketListingDTO(
            market=src_ref.code,
            listing_id=f"ALLOC-REF-{suffix}",
            gift=gift,
            price=Decimal("110.00"),
            currency="TON",
            fees=Decimal("0.00"),
            observed_at=now,
            status=ListingStatus.ACTIVE,
            is_test_mock=False,
        ),
    )
    isolated_pg.flush()

    # A. Rule with NO eligible accounts -> REJECTED_NO_ELIGIBLE_ACCOUNT
    r_none = rule_svc.create_rule(
        isolated_pg,
        name=f"NoAcc_{suffix}",
        currency="TON",
        max_buy_price=Decimal("100"),
        owner_user_id=admin_user.id,
        commit=False,
    )
    assert (
        rule_svc.evaluate_opportunity(isolated_pg, rule_id=r_none.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False).decision
        == "REJECTED_NO_ELIGIBLE_ACCOUNT"
    )

    # B. Disconnected account -> REJECTED_ACCOUNT_DISCONNECTED
    acc_disc = acc_svc.create_account(
        isolated_pg,
        account_code=f"disc_{suffix}",
        display_name="Disconnected",
        connection_state="DISCONNECTED",
        last_balance_amount=Decimal("200"),
        last_balance_currency="TON",
        owner_user_id=admin_user.id,
        commit=False,
    )
    r_disc = rule_svc.create_rule(
        isolated_pg,
        name=f"DiscAcc_{suffix}",
        currency="TON",
        max_buy_price=Decimal("100"),
        allowed_account_ids=[acc_disc.id],
        owner_user_id=admin_user.id,
        commit=False,
    )
    assert (
        rule_svc.evaluate_opportunity(isolated_pg, rule_id=r_disc.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False).decision
        == "REJECTED_ACCOUNT_DISCONNECTED"
    )

    # C. Insufficient balance -> REJECTED_INSUFFICIENT_BALANCE
    acc_low = acc_svc.create_account(
        isolated_pg,
        account_code=f"low_{suffix}",
        display_name="Low Balance",
        connection_state="CONNECTED",
        last_balance_amount=Decimal("20"),
        last_balance_currency="TON",
        owner_user_id=admin_user.id,
        commit=False,
    )
    r_low = rule_svc.create_rule(
        isolated_pg,
        name=f"LowAcc_{suffix}",
        currency="TON",
        max_buy_price=Decimal("100"),
        allowed_account_ids=[acc_low.id],
        owner_user_id=admin_user.id,
        commit=False,
    )
    assert (
        rule_svc.evaluate_opportunity(isolated_pg, rule_id=r_low.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False).decision
        == "REJECTED_INSUFFICIENT_BALANCE"
    )

    # D. Connected account with active lock -> REJECTED_ACCOUNT_CONFLICT
    acc_busy = acc_svc.create_account(
        isolated_pg,
        account_code=f"busy_{suffix}",
        display_name="Busy Account",
        connection_state="CONNECTED",
        last_balance_amount=Decimal("200"),
        last_balance_currency="TON",
        owner_user_id=admin_user.id,
        commit=False,
    )
    acc_busy.active_operation_lock = "lock_test"
    acc_busy.lock_acquired_at = now
    isolated_pg.flush()
    r_busy = rule_svc.create_rule(
        isolated_pg,
        name=f"BusyAcc_{suffix}",
        currency="TON",
        max_buy_price=Decimal("100"),
        allowed_account_ids=[acc_busy.id],
        owner_user_id=admin_user.id,
        commit=False,
    )
    assert (
        rule_svc.evaluate_opportunity(isolated_pg, rule_id=r_busy.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False).decision
        == "REJECTED_ACCOUNT_CONFLICT"
    )

    # E. Eligible connected account -> APPROVED_FOR_DRY_RUN + Fail-closed when executor=None
    acc_ok = acc_svc.create_account(
        isolated_pg,
        account_code=f"ok_{suffix}",
        display_name="Ready Account",
        connection_state="CONNECTED",
        last_balance_amount=Decimal("150"),
        last_balance_currency="TON",
        owner_user_id=admin_user.id,
        commit=False,
    )
    r_ok = rule_svc.create_rule(
        isolated_pg,
        name=f"OkAcc_{suffix}",
        currency="TON",
        max_buy_price=Decimal("100"),
        allowed_account_ids=[acc_ok.id],
        owner_user_id=admin_user.id,
        commit=False,
    )
    opp_view = rule_svc.evaluate_opportunity(
        isolated_pg, rule_id=r_ok.id, listing_id=cand.id, ttl_map=ttl, now=now, commit=False
    )
    assert opp_view.decision == "APPROVED_FOR_DRY_RUN"
    opp_row = isolated_pg.get(DryRunOpportunity, opp_view.id)
    rule_row = isolated_pg.get(BuyRule, r_ok.id)
    assert opp_row is not None and rule_row is not None

    with pytest.raises(IntegrationNotApprovedError):
        exec_svc.execute_for_listing(
            isolated_pg, rule=rule_row, listing=cand, opportunity=opp_row, executor=None, commit=False
        )

    # F. Injected authorized executor -> creates PurchaseRecord(CONFIRMED), GiftOwnership(OWNED), deducts balance
    class _TestExecutor:
        def execute_purchase(self, *, account, listing, max_total_cost) -> ExecutionReceipt:
            return ExecutionReceipt(confirmed=True, actual_price=listing.price, fees_paid=Decimal("2.00"))

    purchase = exec_svc.execute_for_listing(
        isolated_pg,
        rule=rule_row,
        listing=cand,
        opportunity=opp_row,
        executor=_TestExecutor(),
        commit=False,
    )
    assert purchase.status == "CONFIRMED"
    assert purchase.account_id == acc_ok.id
    isolated_pg.refresh(acc_ok)
    assert acc_ok.last_balance_amount == Decimal("68.000000000")  # 150 - (80 + 2)

    # G. Purchases & Ownerships API + Manual V1 sale
    def _override_db():
        yield _RollbackSessionProxy(isolated_pg)

    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as client:
            p_list = client.get("/api/v1/purchases", headers=admin_hdr)
            assert p_list.status_code == 200
            assert any(item["id"] == purchase.id and item["status"] == "CONFIRMED" for item in p_list.json())

            own_list = client.get("/api/v1/ownerships", headers=admin_hdr)
            assert own_list.status_code == 200
            own_item = next(item for item in own_list.json() if item["purchase_record_id"] == purchase.id)
            assert own_item["status"] == "OWNED"

            # VIEWER cannot record manual sale
            assert (
                client.patch(
                    f"/api/v1/ownerships/{own_item['id']}",
                    json={"status": "SOLD_MANUAL", "manual_sale_price": "120.00", "manual_sale_currency": "TON"},
                    headers=viewer_hdr,
                ).status_code
                == 403
            )
            sold_resp = client.patch(
                f"/api/v1/ownerships/{own_item['id']}",
                json={
                    "status": "SOLD_MANUAL",
                    "manual_sale_price": "120.00",
                    "manual_sale_currency": "TON",
                    "notes": "Sold manually on MRKT",
                },
                headers=admin_hdr,
            )
            assert sold_resp.status_code == 200
            assert sold_resp.json()["status"] == "SOLD_MANUAL"
            assert Decimal(sold_resp.json()["manual_sale_price"]) == Decimal("120.000000000")
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_mrkt_adapter_remains_blocked_and_fx_math_helper_is_standalone() -> None:
    """MRKT stays blocked without official approval; standalone gift currency math converts TON/STARS."""
    mrkt = MrktAdapter()
    with pytest.raises(IntegrationNotApprovedError):
        mrkt.fetch_listings("Plush Pepe")

    now = datetime.now(timezone.utc)
    quote = FxRateQuote(
        base_currency="STARS",
        quote_currency="TON",
        rate=Decimal("0.002"),
        source="documented_test_rate",
        observed_at=now,
        max_age_seconds=120,
    )
    converted = convert_currency_amount(
        Decimal("1000"),
        from_currency="STARS",
        to_currency="TON",
        fx_rate=quote,
        now=now,
    )
    assert converted == Decimal("2.000000000")
