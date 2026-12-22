"""Phase 5 E2E tests for Buy Rules, Telegram Accounts linking, Matching Engine, and RBAC (V1)."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import get_db
from app.main import app
from app.modules.accounts.models import TelegramAccount
from app.modules.auth.models import SecurityAuditLog
from app.modules.auth.security import hash_password
from app.modules.gifts.models import GiftCollection, GiftIdentityModel
from app.modules.listings.models import MarketListing
from app.modules.marketplaces.models import IngestionRun, MarketDataSource
from app.modules.pricing.models import PriceObservation
from app.modules.rules.engine import RuleEngineService
from app.modules.rules.models import BuyRule, BuyRuleAccount, DryRunOpportunity
from app.modules.users.models import Role, User, UserRole
from tests.db_isolation import create_isolated_pg_engine


@pytest.fixture()
def pg_session_and_client():
    eng, _ = create_isolated_pg_engine()
    SessionLocal = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)

    created_opp_ids: list[int] = []
    created_rule_ids: list[int] = []
    created_listing_ids: list[int] = []
    created_run_ids: list[int] = []
    created_ident_ids: list[int] = []
    created_col_ids: list[int] = []
    created_acc_ids: list[int] = []
    created_user_ids: list[int] = []
    created_source_ids: list[int] = []

    def override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    db = SessionLocal()

    try:
        yield (
            db,
            client,
            {
                "opps": created_opp_ids,
                "rules": created_rule_ids,
                "listings": created_listing_ids,
                "runs": created_run_ids,
                "idents": created_ident_ids,
                "cols": created_col_ids,
                "accs": created_acc_ids,
                "users": created_user_ids,
                "sources": created_source_ids,
            },
        )
    finally:
        app.dependency_overrides.clear()
        client.close()
        # Clean only test-created records in reverse dependency order
        if created_rule_ids:
            db.query(DryRunOpportunity).filter(DryRunOpportunity.rule_id.in_(created_rule_ids)).delete(
                synchronize_session=False
            )
            db.query(BuyRuleAccount).filter(BuyRuleAccount.rule_id.in_(created_rule_ids)).delete(
                synchronize_session=False
            )
            db.query(BuyRule).filter(BuyRule.id.in_(created_rule_ids)).delete(synchronize_session=False)
        if created_listing_ids:
            db.query(PriceObservation).filter(PriceObservation.listing_id.in_(created_listing_ids)).delete(
                synchronize_session=False
            )
            db.query(MarketListing).filter(MarketListing.id.in_(created_listing_ids)).delete(
                synchronize_session=False
            )
        if created_run_ids:
            db.query(IngestionRun).filter(IngestionRun.id.in_(created_run_ids)).delete(
                synchronize_session=False
            )
        if created_ident_ids:
            db.query(GiftIdentityModel).filter(GiftIdentityModel.id.in_(created_ident_ids)).delete(
                synchronize_session=False
            )
        if created_col_ids:
            db.query(GiftCollection).filter(GiftCollection.id.in_(created_col_ids)).delete(
                synchronize_session=False
            )
        if created_acc_ids:
            db.query(TelegramAccount).filter(TelegramAccount.id.in_(created_acc_ids)).delete(
                synchronize_session=False
            )
        if created_user_ids:
            db.query(SecurityAuditLog).filter(SecurityAuditLog.actor_user_id.in_(created_user_ids)).delete(
                synchronize_session=False
            )
            db.query(UserRole).filter(UserRole.user_id.in_(created_user_ids)).delete(
                synchronize_session=False
            )
            db.query(User).filter(User.id.in_(created_user_ids)).delete(synchronize_session=False)
        if created_source_ids:
            db.query(MarketDataSource).filter(MarketDataSource.id.in_(created_source_ids)).delete(
                synchronize_session=False
            )
        db.commit()
        db.close()
        eng.dispose()


def _create_user(db: Session, role_code: str, tracker: dict[str, list[int]]) -> tuple[User, str]:
    suffix = uuid4().hex[:8]
    pw = f"TestPass_{suffix}!"
    user = User(
        username=f"p5_{role_code.lower()}_{suffix}",
        email=f"p5_{role_code.lower()}_{suffix}@test.local",
        password_hash=hash_password(pw),
        is_active=True,
    )
    db.add(user)
    db.flush()
    role = db.query(Role).filter(Role.code == role_code).one()
    db.add(UserRole(user_id=user.id, role_id=role.id))
    db.commit()
    tracker["users"].append(user.id)
    return user, pw


def _login_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"identifier": username, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_buy_rules_accounts_matching_and_rbac_e2e(pg_session_and_client) -> None:
    db, client, tracker = pg_session_and_client
    suffix = uuid4().hex[:6]
    now = datetime.now(timezone.utc)

    op1, op1_pw = _create_user(db, "OPERATOR", tracker)
    op2, op2_pw = _create_user(db, "OPERATOR", tracker)
    analyst, analyst_pw = _create_user(db, "ANALYST", tracker)

    h_op1 = _login_headers(client, op1.username, op1_pw)
    h_op2 = _login_headers(client, op2.username, op2_pw)
    h_analyst = _login_headers(client, analyst.username, analyst_pw)

    # Ensure telegram_native exists in the isolated DB and track it if created here
    tg_src = db.query(MarketDataSource).filter(MarketDataSource.code == "telegram_native").one_or_none()
    if tg_src is None:
        tg_src = MarketDataSource(
            code="telegram_native",
            name="Telegram Native Resale",
            status="ENABLED",
            is_read_only=True,
            is_enabled=True,
        )
        db.add(tg_src)
        db.flush()
        tracker["sources"].append(tg_src.id)
    mrkt_src = MarketDataSource(
        code=f"p5_ref_{suffix}",
        name=f"P5 Reference {suffix}",
        status="ENABLED",
        is_read_only=True,
    )
    db.add(mrkt_src)
    db.flush()
    tracker["sources"].append(mrkt_src.id)

    # 1. Create two collections + identities + listings
    col1 = GiftCollection(slug=f"p5-pepe-{suffix}", name=f"P5Pepe-{suffix}", telegram_emoji="🐸")
    col2 = GiftCollection(slug=f"p5-cap-{suffix}", name=f"P5Cap-{suffix}", telegram_emoji="🧢")
    db.add_all([col1, col2])
    db.flush()
    tracker["cols"].extend([col1.id, col2.id])

    ident1 = GiftIdentityModel(
        collection_id=col1.id, model="Gold", backdrop="Emerald", symbol="Star"
    )
    ident2 = GiftIdentityModel(
        collection_id=col2.id, model="Silver", backdrop="Cobalt", symbol="Moon"
    )
    db.add_all([ident1, ident2])
    db.flush()
    tracker["idents"].extend([ident1.id, ident2.id])

    run = IngestionRun(
        source_id=tg_src.id,
        status="SUCCESS",
        started_at=now,
        finished_at=now,
        records_received=2,
        records_accepted=2,
        records_rejected=0,
        records_created=2,
        records_updated=0,
        observations_recorded=2,
        is_test_mock=False,
    )
    db.add(run)
    db.flush()
    tracker["runs"].append(run.id)

    # Listing 1: telegram_native with unknown fees (None) and NO mrkt reference
    lst1 = MarketListing(
        source_id=tg_src.id,
        gift_identity_id=ident1.id,
        external_listing_id=f"p5_tg_1_{suffix}",
        gift_number=101,
        price=Decimal("45.00"),
        currency="TON",
        fees=None,
        status="ACTIVE",
        observed_at=now,
        last_ingestion_run_id=run.id,
        telegram_attributes_json=json.dumps([
            {"key": "Model", "value": "Gold"},
            {"key": "Backdrop", "value": "Emerald"},
            {"key": "Pattern", "value": "Star"},
        ]),
        is_test_mock=False,
    )
    # Listing 2: telegram_native with unknown fees (None), WITH mrkt reference
    lst2 = MarketListing(
        source_id=tg_src.id,
        gift_identity_id=ident2.id,
        external_listing_id=f"p5_tg_2_{suffix}",
        gift_number=202,
        price=Decimal("60.00"),
        currency="TON",
        fees=None,
        status="ACTIVE",
        observed_at=now,
        last_ingestion_run_id=run.id,
        telegram_attributes_json=json.dumps([
            {"key": "Model", "value": "Silver"},
            {"key": "Backdrop", "value": "Cobalt"},
            {"key": "Pattern", "value": "Moon"},
        ]),
        is_test_mock=False,
    )
    ref2 = MarketListing(
        source_id=mrkt_src.id,
        gift_identity_id=ident2.id,
        external_listing_id=f"p5_mrkt_2_{suffix}",
        gift_number=202,
        price=Decimal("100.00"),
        currency="TON",
        fees=Decimal("2.00"),
        status="ACTIVE",
        observed_at=now,
        is_test_mock=False,
    )
    db.add_all([lst1, lst2, ref2])
    db.flush()
    tracker["listings"].extend([lst1.id, lst2.id, ref2.id])

    # 2. Create two operational accounts for op1: acc_disc (DISCONNECTED) and acc_conn (CONNECTED)
    acc_disc = TelegramAccount(
        owner_user_id=op1.id,
        account_code=f"p5_disc_{suffix}",
        display_name="Disconnected Acc",
        connection_state="DISCONNECTED",
        is_active=True,
        last_balance_amount=Decimal("200.00"),
        last_balance_currency="TON",
    )
    acc_conn = TelegramAccount(
        owner_user_id=op1.id,
        account_code=f"p5_conn_{suffix}",
        display_name="Connected Acc",
        connection_state="CONNECTED",
        is_active=True,
        last_balance_amount=Decimal("200.00"),
        last_balance_currency="TON",
    )
    db.add_all([acc_disc, acc_conn])
    db.commit()
    tracker["accs"].extend([acc_disc.id, acc_conn.id])

    # 3. Create BuyRule via API with multiple gifts, OR/AND attributes, and BOTH accounts (including DISCONNECTED)
    create_res = client.post(
        "/api/v1/opportunities/rules",
        headers=h_op1,
        json={
            "name": f"P5 Price-Only Rule {suffix}",
            "currency": "TON",
            "max_buy_price": "70.00",
            "min_discount_pct": "0.00",
            "min_expected_profit": "0",
            "min_roi_pct": "0.00",
            "collection_ids": [col1.id, col2.id],
            "attribute_filters": {
                "Model": ["Gold", "Silver"],  # OR within Model
                "Backdrop": ["Emerald", "Cobalt"],  # AND across Backdrop
            },
            "allowed_account_ids": [acc_disc.id, acc_conn.id],
            "require_known_fees": False,
            "allow_mock": False,
        },
    )
    assert create_res.status_code == 201, create_res.text
    rule1 = create_res.json()
    tracker["rules"].append(rule1["id"])
    assert rule1["allowed_account_ids"] == [acc_disc.id, acc_conn.id]
    assert rule1["allowed_accounts"][0]["connection_state"] == "DISCONNECTED"
    assert rule1["allowed_accounts"][0]["is_eligible_now"] is False
    assert rule1["allowed_accounts"][1]["is_eligible_now"] is True

    # 4. Clone rule -> must copy criteria_json, collection_ids, attribute_filters, and account links
    clone_res = client.post(
        f"/api/v1/opportunities/rules/{rule1['id']}/clone",
        headers=h_op1,
        json={"name": f"P5 Cloned {suffix}"},
    )
    assert clone_res.status_code == 201, clone_res.text
    cloned = clone_res.json()
    tracker["rules"].append(cloned["id"])
    assert cloned["is_active"] is False
    assert cloned["collection_ids"] == [col1.id, col2.id]
    assert cloned["attribute_filters"] == {"Model": ["Gold", "Silver"], "Backdrop": ["Emerald", "Cobalt"]}
    assert cloned["allowed_account_ids"] == [acc_disc.id, acc_conn.id]

    # 5. Update rule (keep acc_disc linked!)
    patch_res = client.patch(
        f"/api/v1/opportunities/rules/{rule1['id']}",
        headers=h_op1,
        json={
            "name": f"P5 Price-Only Updated {suffix}",
            "allowed_account_ids": [acc_disc.id, acc_conn.id],
        },
    )
    assert patch_res.status_code == 200, patch_res.text
    assert patch_res.json()["allowed_account_ids"] == [acc_disc.id, acc_conn.id]

    # 6. Manual Matching (POST /opportunities/match) -> skips acc_disc, selects acc_conn, handles NULL fees & NULL ref
    match_res = client.post(
        "/api/v1/opportunities/match",
        headers=h_op1,
        json={"rule_id": rule1["id"], "include_mock": False},
    )
    assert match_res.status_code == 200, match_res.text
    summary = match_res.json()
    assert summary["checked"] >= 2
    assert summary["approved"] >= 2
    assert summary["errors"] == 0

    opps_res = client.get(f"/api/v1/opportunities?rule_id={rule1['id']}", headers=h_op1)
    assert opps_res.status_code == 200
    items = opps_res.json()["items"]
    by_listing = {it["listing_id"]: it for it in items}
    assert by_listing[lst1.id]["decision"] == "APPROVED_FOR_DRY_RUN"
    assert by_listing[lst1.id]["selected_account_id"] == acc_conn.id
    assert by_listing[lst1.id]["reference_price"] is None
    assert by_listing[lst1.id]["known_fees"] is None
    assert by_listing[lst1.id]["expected_net_profit"] is None
    assert by_listing[lst1.id]["expected_roi_pct"] is None
    assert by_listing[lst1.id]["telegram_emoji"] == "🐸"

    # 7. Re-run Manual Matching -> no duplicates created
    match_res_2 = client.post(
        "/api/v1/opportunities/match",
        headers=h_op1,
        json={"rule_id": rule1["id"], "include_mock": False},
    )
    assert match_res_2.status_code == 200
    assert match_res_2.json()["created"] == 0
    assert match_res_2.json()["approved"] == 0

    # 8. Rule requiring known_fees=True or min_discount_pct>0 rejects lst1/lst2 with INSUFFICIENT_DATA
    strict_res = client.post(
        "/api/v1/opportunities/rules",
        headers=h_op1,
        json={
            "name": f"P5 Strict Fees Rule {suffix}",
            "currency": "TON",
            "max_buy_price": "70.00",
            "min_discount_pct": "10.00",
            "min_expected_profit": "0",
            "min_roi_pct": "0.00",
            "collection_ids": [col1.id],
            "allowed_account_ids": [acc_disc.id],  # ONLY disconnected account
            "require_known_fees": True,
            "allow_mock": False,
        },
    )
    assert strict_res.status_code == 201
    strict_rule = strict_res.json()
    tracker["rules"].append(strict_rule["id"])

    strict_match = client.post(
        "/api/v1/opportunities/match",
        headers=h_op1,
        json={"rule_id": strict_rule["id"], "include_mock": False},
    )
    assert strict_match.status_code == 200
    assert strict_match.json()["insufficient_data"] >= 1

    # 9. Disconnect vs Reconnect test on price-only rule bound ONLY to acc_disc
    disc_only_res = client.post(
        "/api/v1/opportunities/rules",
        headers=h_op1,
        json={
            "name": f"P5 Reconnect Rule {suffix}",
            "currency": "TON",
            "max_buy_price": "70.00",
            "min_discount_pct": "0.00",
            "min_expected_profit": "0",
            "min_roi_pct": "0.00",
            "collection_ids": [col1.id],
            "allowed_account_ids": [acc_disc.id],
            "require_known_fees": False,
            "allow_mock": False,
        },
    )
    assert disc_only_res.status_code == 201
    disc_rule = disc_only_res.json()
    tracker["rules"].append(disc_rule["id"])

    # While DISCONNECTED -> REJECTED_ACCOUNT_DISCONNECTED, link is preserved
    m_disc = client.post(
        "/api/v1/opportunities/match",
        headers=h_op1,
        json={"rule_id": disc_rule["id"], "include_mock": False},
    )
    assert m_disc.status_code == 200
    assert m_disc.json()["rejected"] >= 1
    opp_disc = client.get(f"/api/v1/opportunities?rule_id={disc_rule['id']}", headers=h_op1).json()["items"][0]
    assert opp_disc["decision"] == "REJECTED_ACCOUNT_DISCONNECTED"
    assert opp_disc["selected_account_id"] is None

    # Reconnect acc_disc -> auto-matching via evaluate_ingestion_run_matches approves it!
    acc_disc.connection_state = "CONNECTED"
    db.commit()
    settings = get_settings()
    auto_views = RuleEngineService().evaluate_ingestion_run_matches(
        db,
        ingestion_run_id=run.id,
        ttl_map=settings.source_freshness_ttl_seconds,
        app_env=settings.app_env,
        clock_skew_tolerance_seconds=settings.clock_skew_tolerance_seconds,
        commit=True,
    )
    assert any(v.rule_id == disc_rule["id"] and v.decision == "APPROVED_FOR_DRY_RUN" and v.selected_account_id == acc_disc.id for v in auto_views)

    # 10. RBAC & Cross-Owner Isolation
    assert client.post("/api/v1/opportunities/match", headers=h_analyst, json={}).status_code == 403
    assert client.post(
        "/api/v1/opportunities/match", headers=h_op2, json={"rule_id": rule1["id"]}
    ).status_code == 403
    assert client.get(f"/api/v1/opportunities?rule_id={rule1['id']}", headers=h_op2).json()["total"] == 0
