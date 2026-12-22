"""Tests for per-currency Telegram account balance fetching, storage, allocation, and RBAC."""

from datetime import datetime, timezone
from decimal import Decimal
import os
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import get_db
from app.main import app
from app.modules.accounts.models import TelegramAccount, TelegramAccountBalance
from app.modules.accounts.service import TelegramAccountService
from app.modules.accounts.telethon_auth import TelegramBalanceSnapshot, set_telethon_client_driver
from app.modules.auth.models import SecurityAuditLog
from app.modules.auth.security import hash_password
from app.modules.execution.service import AccountAllocationService
from app.modules.rules.engine import RuleEngineService
from app.modules.rules.models import BuyRule, BuyRuleAccount
from app.modules.users.models import Role, User, UserRole
from tests.db_isolation import create_isolated_pg_engine


class _FakeBalanceDriver:
    def __init__(self, balances: dict[str, TelegramBalanceSnapshot]) -> None:
        self._balances = balances

    async def check_session(self, *, api_id: int, api_hash: str, session_string: str):
        return True, "CONNECTED", "@fake_user"

    async def fetch_account_balances(self, *, api_id: int, api_hash: str, session_string: str):
        return self._balances


@pytest.fixture()
def pg_bal_env():
    eng, _ = create_isolated_pg_engine()
    SessionLocal = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)

    created_rule_ids: list[int] = []
    created_acc_ids: list[int] = []
    created_user_ids: list[int] = []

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
        yield db, client, {"rules": created_rule_ids, "accs": created_acc_ids, "users": created_user_ids}
    finally:
        set_telethon_client_driver(None)
        app.dependency_overrides.clear()
        client.close()
        if created_rule_ids:
            db.query(BuyRuleAccount).filter(BuyRuleAccount.rule_id.in_(created_rule_ids)).delete(
                synchronize_session=False
            )
            db.query(BuyRule).filter(BuyRule.id.in_(created_rule_ids)).delete(synchronize_session=False)
        if created_acc_ids:
            db.query(TelegramAccountBalance).filter(
                TelegramAccountBalance.account_id.in_(created_acc_ids)
            ).delete(synchronize_session=False)
            db.query(TelegramAccount).filter(TelegramAccount.id.in_(created_acc_ids)).delete(
                synchronize_session=False
            )
        if created_user_ids:
            db.query(SecurityAuditLog).filter(
                SecurityAuditLog.actor_user_id.in_(created_user_ids)
            ).delete(synchronize_session=False)
            db.query(UserRole).filter(UserRole.user_id.in_(created_user_ids)).delete(
                synchronize_session=False
            )
            db.query(User).filter(User.id.in_(created_user_ids)).delete(synchronize_session=False)
        db.commit()
        db.close()
        eng.dispose()


def _create_user(db: Session, role_code: str, tracker: dict[str, list[int]]) -> tuple[User, str]:
    suffix = uuid4().hex[:8]
    pw = f"BalPass_{suffix}!"
    u = User(
        username=f"bal_{role_code.lower()}_{suffix}",
        email=f"bal_{role_code.lower()}_{suffix}@test.local",
        password_hash=hash_password(pw),
        is_active=True,
    )
    db.add(u)
    db.flush()
    role = db.query(Role).filter(Role.code == role_code).one()
    db.add(UserRole(user_id=u.id, role_id=role.id))
    db.commit()
    tracker["users"].append(u.id)
    return u, pw


def _auth_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"identifier": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_telegram_account_balances_lifecycle_and_allocation(pg_bal_env, monkeypatch) -> None:
    db, client, tracker = pg_bal_env
    settings = get_settings()
    if not settings.telegram_api_id or not settings.telegram_api_hash or not settings.telegram_session_encryption_key:
        pytest.skip("Telegram credentials/encryption key not configured in environment.")

    op1, op1_pw = _create_user(db, "OPERATOR", tracker)
    op2, op2_pw = _create_user(db, "OPERATOR", tracker)
    analyst, analyst_pw = _create_user(db, "ANALYST", tracker)
    h_op1 = _auth_headers(client, op1.username, op1_pw)
    h_op2 = _auth_headers(client, op2.username, op2_pw)
    h_analyst = _auth_headers(client, analyst.username, analyst_pw)

    from nacl.secret import SecretBox
    from nacl.utils import random as nacl_random
    import base64
    from app.modules.marketplaces.adapters.telegram_session import encrypt_session_string

    acc_svc = TelegramAccountService()
    suffix = uuid4().hex[:6]
    acc = acc_svc.create_account(
        db,
        account_code=f"bal_acc_{suffix}",
        display_name="Balance Test Account",
        raw_session_string="dummy_session_string_for_unit_test",
        encryption_key=settings.telegram_session_encryption_key,
        connection_state="CONNECTED",
        owner_user_id=op1.id,
        commit=True,
    )
    tracker["accs"].append(acc.id)

    # 1. Initially NULL balances -> unverified, not eligible
    rule_svc = RuleEngineService()
    rule_ton = rule_svc.create_rule(
        db,
        name=f"Bal TON Rule {suffix}",
        currency="TON",
        max_buy_price=Decimal("10.00"),
        allowed_account_ids=[acc.id],
        owner_user_id=op1.id,
        commit=True,
    )
    rule_stars = rule_svc.create_rule(
        db,
        name=f"Bal STARS Rule {suffix}",
        currency="STARS",
        max_buy_price=Decimal("100.00"),
        allowed_account_ids=[acc.id],
        owner_user_id=op1.id,
        commit=True,
    )
    tracker["rules"].extend([rule_ton.id, rule_stars.id])

    alloc_null = AccountAllocationService.allocate_account(
        db, rule=rule_ton, required_currency="TON", required_total_cost=Decimal("5.00")
    )
    assert alloc_null.account is None
    assert "unverified (NULL)" in " ".join(alloc_null.reasons)

    # 2. Fetch zero STARS and zero TON -> stored as 0 (not NULL), rejected for >0 cost
    now = datetime.now(timezone.utc)
    set_telethon_client_driver(
        _FakeBalanceDriver(
            {
                "STARS": TelegramBalanceSnapshot("STARS", Decimal("0"), now, None),
                "TON": TelegramBalanceSnapshot("TON", Decimal("0"), now, None),
            }
        )
    )
    res_zero = client.post(f"/api/v1/telegram-accounts/{acc.id}/refresh-balance", headers=h_op1)
    assert res_zero.status_code == 200, res_zero.text
    body_zero = res_zero.json()
    assert "encrypted_session" not in body_zero
    by_cur = {b["currency"]: b for b in body_zero["balances"]}
    assert Decimal(by_cur["STARS"]["balance_amount"]) == Decimal("0")
    assert Decimal(by_cur["TON"]["balance_amount"]) == Decimal("0")
    assert by_cur["STARS"]["verified_at"] is not None
    assert by_cur["TON"]["verified_at"] is not None

    db.expire_all()
    acc_refreshed = acc_svc.get_account(db, acc.id)
    assert acc_refreshed is not None
    alloc_zero = AccountAllocationService.allocate_account(
        db, rule=rule_ton, required_currency="TON", required_total_cost=Decimal("5.00")
    )
    assert alloc_zero.account is None
    assert alloc_zero.rejection_decision == "REJECTED_INSUFFICIENT_BALANCE"
    assert "balance=0" in " ".join(alloc_zero.reasons)

    # 3. Positive TON & zero STARS -> TON rule allocates, STARS rule rejects (no currency mixing)
    now2 = datetime.now(timezone.utc)
    set_telethon_client_driver(
        _FakeBalanceDriver(
            {
                "STARS": TelegramBalanceSnapshot("STARS", Decimal("0"), now2, None),
                "TON": TelegramBalanceSnapshot("TON", Decimal("25.500000000"), now2, None),
            }
        )
    )
    res_pos = client.post(f"/api/v1/telegram-accounts/{acc.id}/reconnect", headers=h_op1)
    assert res_pos.status_code == 200, res_pos.text
    by_cur_pos = {b["currency"]: b for b in res_pos.json()["balances"]}
    assert Decimal(by_cur_pos["TON"]["balance_amount"]) == Decimal("25.5")
    assert Decimal(by_cur_pos["STARS"]["balance_amount"]) == Decimal("0")

    db.expire_all()
    alloc_ton_ok = AccountAllocationService.allocate_account(
        db, rule=rule_ton, required_currency="TON", required_total_cost=Decimal("10.00")
    )
    assert alloc_ton_ok.account is not None
    assert alloc_ton_ok.account.id == acc.id

    alloc_stars_fail = AccountAllocationService.allocate_account(
        db, rule=rule_stars, required_currency="STARS", required_total_cost=Decimal("50.00")
    )
    assert alloc_stars_fail.account is None
    assert alloc_stars_fail.rejection_decision == "REJECTED_INSUFFICIENT_BALANCE"

    # 4. Partial failure: STARS succeeds with 500, TON fails -> TON keeps 25.5 & records last_error
    now3 = datetime.now(timezone.utc)
    set_telethon_client_driver(
        _FakeBalanceDriver(
            {
                "STARS": TelegramBalanceSnapshot("STARS", Decimal("500"), now3, None),
                "TON": TelegramBalanceSnapshot("TON", None, None, "TimeoutError"),
            }
        )
    )
    res_partial = client.post(f"/api/v1/telegram-accounts/{acc.id}/refresh-balance", headers=h_op1)
    assert res_partial.status_code == 200
    by_cur_part = {b["currency"]: b for b in res_partial.json()["balances"]}
    assert Decimal(by_cur_part["STARS"]["balance_amount"]) == Decimal("500")
    assert Decimal(by_cur_part["TON"]["balance_amount"]) == Decimal("25.5")
    assert by_cur_part["TON"]["last_error"] == "TimeoutError"

    # 5. RBAC checks
    assert client.post(f"/api/v1/telegram-accounts/{acc.id}/refresh-balance", headers=h_analyst).status_code == 403
    assert client.post(f"/api/v1/telegram-accounts/{acc.id}/refresh-balance", headers=h_op2).status_code == 403
