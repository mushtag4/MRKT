"""Comprehensive RBAC & Cross-Owner Data Isolation tests for Phase 07 Step 4.

Covers every route from the live FastAPI Route Inventory across:
- Unauthenticated (401)
- ADMIN, OPERATOR, ANALYST, VIEWER role permissions (200/201 vs 403)
- VIEWER restricted Monitoring overview (no detailed errors or unknown TTL sources)
- Strict Cross-Owner Data Isolation on wallets, rules, and dry-run opportunities
"""

from collections.abc import Generator
from datetime import datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import engine, get_db
from app.main import app
from app.modules.auth.models import SecurityAuditLog
from app.modules.auth.security import create_access_token, hash_password
from app.modules.listings.repository import upsert_listing_with_observation
from app.modules.marketplaces.contracts import GiftIdentity, ListingStatus, MarketListingDTO
from app.modules.marketplaces.models import IngestionRun, MarketDataSource, SourceStatus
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
def step4_settings() -> Settings:
    return Settings(
        app_env="development",
        jwt_secret_key="s4_" + "z" * 44,
        source_freshness_ttl_seconds={"s4_src1": 600, "s4_src2": 600},
        clock_skew_tolerance_seconds=0,
    )


@pytest.fixture
def client(
    db_session: Session,
    step4_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    for mod in (
        "app.api.v1.listings.get_settings",
        "app.api.v1.pricing.get_settings",
        "app.api.v1.monitoring.get_settings",
        "app.api.v1.opportunities.get_settings",
        "app.api.v1.auth.get_settings",
        "app.modules.auth.dependencies.get_settings",
    ):
        monkeypatch.setattr(mod, lambda s=step4_settings: s)

    monkeypatch.setattr(db_session, "commit", db_session.flush)

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_db, None)


def _create_user_with_token(
    db: Session, settings: Settings, *, username: str, role_code: str
) -> tuple[User, dict[str, str]]:
    roles = ensure_default_roles(db)
    user = User(
        email=f"{username}@example.com",
        username=username,
        password_hash=hash_password("ValidPass!2026"),
        is_active=True,
        is_superuser=(role_code == "ADMIN"),
    )
    db.add(user)
    db.flush()
    db.add(UserRole(user_id=user.id, role_id=roles[role_code].id))
    db.flush()
    token = create_access_token(subject_user_id=user.id, roles=[role_code], settings=settings)
    return user, {"Authorization": f"Bearer {token}"}


def test_all_protected_routes_return_401_when_unauthenticated(client: TestClient) -> None:
    """Every protected route in the Route Inventory rejects unauthenticated requests with 401."""
    # Public health endpoint remains accessible
    assert client.get("/api/v1/health").status_code == 200

    protected_calls = [
        ("GET", "/api/v1/auth/me"),
        ("GET", "/api/v1/users"),
        ("POST", "/api/v1/users"),
        ("PATCH", "/api/v1/users/1"),
        ("PUT", "/api/v1/users/1/roles"),
        ("GET", "/api/v1/audit-logs"),
        ("GET", "/api/v1/listings"),
        ("GET", "/api/v1/listings/1"),
        ("GET", "/api/v1/pricing/floors?collection=Pepe"),
        ("GET", "/api/v1/pricing/compare?listing_id=1"),
        ("GET", "/api/v1/pricing/history?gift_identity_id=1&currency=TON"),
        ("GET", "/api/v1/pricing/history/1?currency=TON"),
        ("GET", "/api/v1/monitoring/overview"),
        ("GET", "/api/v1/monitoring/sources"),
        ("GET", "/api/v1/monitoring/ingestion-runs"),
        ("GET", "/api/v1/telegram-accounts"),
        ("POST", "/api/v1/telegram-accounts"),
        ("GET", "/api/v1/opportunities/rules"),
        ("POST", "/api/v1/opportunities/rules"),
        ("PATCH", "/api/v1/opportunities/rules/1"),
        ("POST", "/api/v1/opportunities/evaluate"),
        ("GET", "/api/v1/opportunities"),
    ]
    for method, url in protected_calls:
        resp = client.request(method, url)
        assert resp.status_code == 401, f"Expected 401 for {method} {url}, got {resp.status_code}"


def test_rbac_matrix_across_all_four_roles(
    db_session: Session, client: TestClient, step4_settings: Settings
) -> None:
    """Verify ADMIN, OPERATOR, ANALYST, and VIEWER permissions across all endpoint groups."""
    now = datetime.now(timezone.utc)
    s1 = MarketDataSource(code="s4_src1", name="S4 1", status=SourceStatus.ENABLED.value, is_read_only=True, is_enabled=True)
    s2 = MarketDataSource(code="s4_src2", name="S4 2", status=SourceStatus.ENABLED.value, is_read_only=True, is_enabled=True)
    db_session.add_all([s1, s2])
    db_session.flush()
    r1 = IngestionRun(source_id=s1.id, status="FAILED", error_message="Sensitive trace", started_at=now, finished_at=now)
    r2 = IngestionRun(source_id=s2.id, status="SUCCESS", started_at=now, finished_at=now)
    db_session.add_all([r1, r2])
    db_session.flush()

    l1, _ = upsert_listing_with_observation(
        db_session,
        source=s1,
        dto=MarketListingDTO(
            market="s4_src1",
            listing_id="s4-l1",
            gift=GiftIdentity("Pepe", "Gold", "Midnight", "Crown"),
            price=Decimal("80.00"),
            currency="TON",
            fees=Decimal("2.00"),
            observed_at=now,
            status=ListingStatus.ACTIVE,
        ),
        ingestion_run_id=r1.id,
    )
    upsert_listing_with_observation(
        db_session,
        source=s2,
        dto=MarketListingDTO(
            market="s4_src2",
            listing_id="s4-l2",
            gift=GiftIdentity("Pepe", "Gold", "Midnight", "Crown"),
            price=Decimal("100.00"),
            currency="TON",
            fees=Decimal("0"),
            observed_at=now,
            status=ListingStatus.ACTIVE,
        ),
        ingestion_run_id=r2.id,
    )
    db_session.flush()

    _, admin_h = _create_user_with_token(db_session, step4_settings, username="u_admin", role_code="ADMIN")
    _, op_h = _create_user_with_token(db_session, step4_settings, username="u_op", role_code="OPERATOR")
    _, analyst_h = _create_user_with_token(db_session, step4_settings, username="u_analyst", role_code="ANALYST")
    _, viewer_h = _create_user_with_token(db_session, step4_settings, username="u_viewer", role_code="VIEWER")

    # 1) Listings & Pricing: allowed for all 4 roles
    for hdr in (admin_h, op_h, analyst_h, viewer_h):
        assert client.get("/api/v1/listings", headers=hdr).status_code == 200
        assert client.get(f"/api/v1/listings/{l1.id}", headers=hdr).status_code == 200
        assert client.get("/api/v1/pricing/floors?collection=Pepe", headers=hdr).status_code == 200
        assert client.get(f"/api/v1/pricing/compare?listing_id={l1.id}", headers=hdr).status_code == 200
        assert client.get(f"/api/v1/pricing/history?gift_identity_id={l1.gift_identity_id}&currency=TON", headers=hdr).status_code == 200
        assert client.get(f"/api/v1/pricing/history/{l1.gift_identity_id}?currency=TON", headers=hdr).status_code == 200

    # 2) Monitoring:
    # VIEWER gets summary-only overview (no detailed error messages), and 403 on sources & runs
    v_ov = client.get("/api/v1/monitoring/overview", headers=viewer_h)
    assert v_ov.status_code == 200
    assert v_ov.json()["recent_ingestion_errors"] == []
    assert v_ov.json()["unknown_freshness_policy_sources"] == []
    assert client.get("/api/v1/monitoring/sources", headers=viewer_h).status_code == 403
    assert client.get("/api/v1/monitoring/ingestion-runs", headers=viewer_h).status_code == 403

    # ANALYST / OPERATOR / ADMIN get full monitoring details
    for hdr in (admin_h, op_h, analyst_h):
        ov = client.get("/api/v1/monitoring/overview", headers=hdr)
        assert ov.status_code == 200
        assert len(ov.json()["recent_ingestion_errors"]) >= 1
        assert client.get("/api/v1/monitoring/sources", headers=hdr).status_code == 200
        assert client.get("/api/v1/monitoring/ingestion-runs", headers=hdr).status_code == 200

    # 3) Telegram Accounts & Opportunities:
    # VIEWER blocked completely (403)
    assert client.get("/api/v1/telegram-accounts", headers=viewer_h).status_code == 403
    assert client.get("/api/v1/opportunities/rules", headers=viewer_h).status_code == 403
    assert client.get("/api/v1/opportunities", headers=viewer_h).status_code == 403
    assert client.post("/api/v1/telegram-accounts", json={"account_code": "vw", "display_name": "vw"}, headers=viewer_h).status_code == 403
    assert client.post("/api/v1/opportunities/rules", json={"name": "vr", "max_buy_price": "10"}, headers=viewer_h).status_code == 403
    assert client.patch("/api/v1/opportunities/rules/1", json={"max_buy_price": "11"}, headers=viewer_h).status_code == 403
    assert client.post("/api/v1/opportunities/evaluate", json={"rule_id": 1, "listing_id": l1.id}, headers=viewer_h).status_code == 403

    # ANALYST can read own accounts/rules/opportunities (200), but cannot write/evaluate (403)
    assert client.get("/api/v1/telegram-accounts", headers=analyst_h).status_code == 200
    assert client.get("/api/v1/opportunities/rules", headers=analyst_h).status_code == 200
    assert client.get("/api/v1/opportunities", headers=analyst_h).status_code == 200
    assert client.post("/api/v1/telegram-accounts", json={"account_code": "aw", "display_name": "aw"}, headers=analyst_h).status_code == 403
    assert client.post("/api/v1/opportunities/rules", json={"name": "ar", "max_buy_price": "10"}, headers=analyst_h).status_code == 403
    assert client.patch("/api/v1/opportunities/rules/1", json={"max_buy_price": "11"}, headers=analyst_h).status_code == 403
    assert client.post("/api/v1/opportunities/evaluate", json={"rule_id": 1, "listing_id": l1.id}, headers=analyst_h).status_code == 403

    # 4) Users & Audit Logs: ADMIN only
    for hdr in (op_h, analyst_h, viewer_h):
        assert client.get("/api/v1/users", headers=hdr).status_code == 403
        assert client.post("/api/v1/users", json={"email": "x@x.com", "username": "x", "password": "Password!123", "roles": ["VIEWER"]}, headers=hdr).status_code == 403
        assert client.patch("/api/v1/users/1", json={"is_active": False}, headers=hdr).status_code == 403
        assert client.put("/api/v1/users/1/roles", json={"roles": ["VIEWER"]}, headers=hdr).status_code == 403
        assert client.get("/api/v1/audit-logs", headers=hdr).status_code == 403
    assert client.get("/api/v1/users", headers=admin_h).status_code == 200
    assert client.get("/api/v1/audit-logs", headers=admin_h).status_code == 200
    assert client.get("/api/v1/auth/me", headers=admin_h).status_code == 200
    assert client.get("/api/v1/auth/me", headers=op_h).status_code == 200
    assert client.get("/api/v1/auth/me", headers=analyst_h).status_code == 200
    assert client.get("/api/v1/auth/me", headers=viewer_h).status_code == 200


def test_cross_owner_data_isolation_between_operators(
    db_session: Session, client: TestClient, step4_settings: Settings
) -> None:
    """Operator B cannot see, bind, modify, or evaluate Operator A's wallets, rules, or opportunities."""
    now = datetime.now(timezone.utc)
    s1 = MarketDataSource(code="s4_src1", name="S4 1", status=SourceStatus.ENABLED.value, is_read_only=True, is_enabled=True)
    s2 = MarketDataSource(code="s4_src2", name="S4 2", status=SourceStatus.ENABLED.value, is_read_only=True, is_enabled=True)
    db_session.add_all([s1, s2])
    db_session.flush()
    r1 = IngestionRun(source_id=s1.id, status="SUCCESS", started_at=now, finished_at=now)
    r2 = IngestionRun(source_id=s2.id, status="SUCCESS", started_at=now, finished_at=now)
    db_session.add_all([r1, r2])
    db_session.flush()
    l1, _ = upsert_listing_with_observation(
        db_session,
        source=s1,
        dto=MarketListingDTO(
            market="s4_src1",
            listing_id="iso-l1",
            gift=GiftIdentity("Pepe", "Gold", "Midnight", "Crown"),
            price=Decimal("80.00"),
            currency="TON",
            fees=Decimal("2.00"),
            observed_at=now,
            status=ListingStatus.ACTIVE,
        ),
        ingestion_run_id=r1.id,
    )
    upsert_listing_with_observation(
        db_session,
        source=s2,
        dto=MarketListingDTO(
            market="s4_src2",
            listing_id="iso-l2",
            gift=GiftIdentity("Pepe", "Gold", "Midnight", "Crown"),
            price=Decimal("100.00"),
            currency="TON",
            fees=Decimal("0"),
            observed_at=now,
            status=ListingStatus.ACTIVE,
        ),
        ingestion_run_id=r2.id,
    )
    db_session.flush()

    _, op_a_h = _create_user_with_token(db_session, step4_settings, username="op_a", role_code="OPERATOR")
    _, op_b_h = _create_user_with_token(db_session, step4_settings, username="op_b", role_code="OPERATOR")
    _, admin_h = _create_user_with_token(db_session, step4_settings, username="iso_admin", role_code="ADMIN")

    # Operator A creates Telegram account, rule, and evaluates opportunity
    acc_a = client.post(
        "/api/v1/telegram-accounts",
        json={
            "account_code": "acc_a",
            "display_name": "Account A",
            "connection_state": "CONNECTED",
            "last_balance_amount": "200.00",
            "last_balance_currency": "TON",
        },
        headers=op_a_h,
    )
    assert acc_a.status_code == 201
    acc_a_id = acc_a.json()["id"]

    r_a = client.post(
        "/api/v1/opportunities/rules",
        json={"name": "Rule A", "allowed_account_ids": [acc_a_id], "max_buy_price": "90.00"},
        headers=op_a_h,
    )
    assert r_a.status_code == 201
    r_a_id = r_a.json()["id"]

    eval_a = client.post(
        "/api/v1/opportunities/evaluate",
        json={"rule_id": r_a_id, "listing_id": l1.id},
        headers=op_a_h,
    )
    assert eval_a.status_code == 200
    assert eval_a.json()["decision"] == "APPROVED_FOR_DRY_RUN"

    # Operator B sees 0 accounts, 0 rules, 0 opportunities
    assert client.get("/api/v1/telegram-accounts", headers=op_b_h).json() == []
    assert client.get("/api/v1/opportunities/rules", headers=op_b_h).json() == []
    assert client.get("/api/v1/opportunities", headers=op_b_h).json()["total"] == 0

    # Operator B cannot bind rule to Account A, patch Rule A, or evaluate Rule A (403)
    assert (
        client.post(
            "/api/v1/opportunities/rules",
            json={"name": "Steal Account A", "allowed_account_ids": [acc_a_id], "max_buy_price": "90.00"},
            headers=op_b_h,
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/opportunities/rules/{r_a_id}",
            json={"max_buy_price": "50.00"},
            headers=op_b_h,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/opportunities/evaluate",
            json={"rule_id": r_a_id, "listing_id": l1.id},
            headers=op_b_h,
        ).status_code
        == 403
    )

    # ADMIN can still view all
    assert len(client.get("/api/v1/telegram-accounts", headers=admin_h).json()) >= 1
    assert client.get("/api/v1/opportunities", headers=admin_h).json()["total"] >= 1

    # Audit log recorded cross-owner denial attempts
    denials = list(
        db_session.scalars(
            select(SecurityAuditLog).where(SecurityAuditLog.action == "ACCESS_DENIED_CROSS_OWNER")
        ).all()
    )
    assert len(denials) == 3
