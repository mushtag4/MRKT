"""Tests for independent Telegram operational account Telethon login, 2FA, lifecycle, and monitoring isolation."""

from __future__ import annotations

from collections.abc import Generator
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.main import app
from app.modules.accounts.models import TelegramAccount
from app.modules.accounts.telethon_auth import (
    InvalidVerificationCodeError,
    TelegramAuthIdentity,
    TwoFactorPasswordRequiredError,
    get_telethon_client_driver,
    set_telethon_client_driver,
)
from app.modules.auth.models import SecurityAuditLog
from app.modules.auth.security import create_access_token, hash_password
from app.modules.marketplaces.models import TelegramMonitorState
from app.modules.marketplaces.adapters.telegram_session import decrypt_session_string
from app.modules.users.bootstrap import ensure_default_roles
from app.modules.users.models import User, UserRole

from tests.db_isolation import create_isolated_pg_engine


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
    pg_engine, _ = create_isolated_pg_engine()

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


class _FakeTelethonDriver:
    def __init__(self) -> None:
        self.last_checked_session: str | None = None

    async def send_code(self, *, api_id: int, api_hash: str, phone: str) -> tuple[str, str]:
        return f"hash_{phone[-4:]}", f"pending_sess_{phone[-4:]}"

    async def verify_code(
        self,
        *,
        api_id: int,
        api_hash: str,
        session_string: str,
        phone: str,
        code: str,
        phone_code_hash: str,
        password: str | None = None,
    ) -> TelegramAuthIdentity:
        if code == "00000":
            raise InvalidVerificationCodeError("Verification code is invalid or expired.")
        if phone.endswith("2222") and not password:
            raise TwoFactorPasswordRequiredError("Two-Step Verification password is required.")
        if phone.endswith("2222") and password != "correct-2fa":
            raise InvalidVerificationCodeError("Wrong 2FA password.")
        tg_uid = 900000 + int(phone[-4:])
        return TelegramAuthIdentity(
            telegram_user_id=tg_uid,
            username=f"@op_{phone[-4:]}",
            display_name=f"Op {phone[-4:]}",
            session_string=f"final_secret_session_{tg_uid}",
        )

    async def check_session(
        self,
        *,
        api_id: int,
        api_hash: str,
        session_string: str,
    ) -> tuple[bool, str, str | None]:
        self.last_checked_session = session_string
        return True, "CONNECTED", "@op_checked"


def test_operational_telethon_login_2fa_lifecycle_isolation_and_rbac(
    isolated_pg: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from nacl.secret import SecretBox
    from nacl.utils import random as nacl_random
    import base64

    suffix = uuid4().hex[:8]
    enc_key = base64.urlsafe_b64encode(nacl_random(SecretBox.KEY_SIZE)).decode("ascii")
    settings = Settings(
        _env_file=None,
        app_env="development",
        jwt_secret_key="tga_" + "k" * 44,
        telegram_api_id=123456,
        telegram_api_hash="dummy_api_hash_not_logged",
        telegram_session_encryption_key=enc_key,
    )
    for mod in (
        "app.api.v1.telegram_accounts.get_settings",
        "app.api.v1.telegram_monitoring.get_settings",
        "app.modules.auth.dependencies.get_settings",
    ):
        monkeypatch.setattr(mod, lambda s=settings: s)

    orig_driver = get_telethon_client_driver()
    fake_driver = _FakeTelethonDriver()
    set_telethon_client_driver(fake_driver)

    roles = ensure_default_roles(isolated_pg)

    def _mk(role_code: str, tag: str) -> tuple[User, dict[str, str]]:
        u = User(
            email=f"tga_{tag}_{suffix}@example.com",
            username=f"tga_{tag}_{suffix}",
            password_hash=hash_password("StrongPass123!"),
            is_active=True,
            is_superuser=(role_code == "ADMIN"),
        )
        isolated_pg.add(u)
        isolated_pg.flush()
        isolated_pg.add(UserRole(user_id=u.id, role_id=roles[role_code].id))
        isolated_pg.flush()
        tok = create_access_token(subject_user_id=u.id, roles=[role_code], settings=settings)
        return u, {"Authorization": f"Bearer {tok}"}

    _, admin_hdr = _mk("ADMIN", "adm")
    _, op_a_hdr = _mk("OPERATOR", "opa")
    _, op_b_hdr = _mk("OPERATOR", "opb")
    _, viewer_hdr = _mk("VIEWER", "vw")

    # Seed monitoring service state (@ki_g_19) to prove isolation
    mon_state = isolated_pg.scalar(
        select(TelegramMonitorState).where(TelegramMonitorState.source_code == "telegram_native")
    )
    if mon_state is None:
        mon_state = TelegramMonitorState(
            source_code="telegram_native",
            desired_state="RUNNING",
            worker_status="RUNNING",
            connection_state="CONNECTED",
            account_label="@ki_g_19",
            collection_target="Plush Pepe",
        )
        isolated_pg.add(mon_state)
        isolated_pg.flush()
    else:
        mon_state.connection_state = "CONNECTED"
        mon_state.account_label = "@ki_g_19"
        isolated_pg.flush()

    def _override_db():
        yield _RollbackSessionProxy(isolated_pg)

    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as client:
            # 1. Service account @ki_g_19 does NOT appear in operational telegram_accounts
            list_init = client.get("/api/v1/telegram-accounts", headers=admin_hdr)
            assert list_init.status_code == 200
            assert not any(a.get("account_label") == "@ki_g_19" for a in list_init.json())

            # 2. Invalid OTP code -> 422
            s1 = client.post(
                "/api/v1/telegram-accounts/auth/start",
                json={"phone_number": "+966500001111", "display_name": "Acc 1111"},
                headers=op_a_hdr,
            )
            assert s1.status_code == 200
            tok1 = s1.json()["login_token"]
            bad_v = client.post(
                "/api/v1/telegram-accounts/auth/verify",
                json={"login_token": tok1, "code": "00000"},
                headers=op_a_hdr,
            )
            assert bad_v.status_code == 422

            # 3. Valid OTP -> CONNECTED with encrypted session & masked phone (no secrets leaked)
            ok_v = client.post(
                "/api/v1/telegram-accounts/auth/verify",
                json={"login_token": tok1, "code": "12345"},
                headers=op_a_hdr,
            )
            assert ok_v.status_code == 200
            body1 = ok_v.json()
            assert body1["status"] == "CONNECTED"
            acc1 = body1["account"]
            assert acc1["account_label"] == "@op_1111"
            assert acc1["masked_phone"].startswith("+966") and "*" in acc1["masked_phone"]
            assert acc1["has_encrypted_session"] is True
            assert "final_secret_session" not in str(body1)

            db_acc1 = isolated_pg.get(TelegramAccount, acc1["id"])
            assert db_acc1 is not None and db_acc1.encrypted_session is not None
            assert decrypt_session_string(db_acc1.encrypted_session, enc_key) == "final_secret_session_901111"

            # 4. Duplicate phone blocked -> 409
            dup_s = client.post(
                "/api/v1/telegram-accounts/auth/start",
                json={"phone_number": "+966500001111"},
                headers=op_a_hdr,
            )
            assert dup_s.status_code == 409

            # 5. Two-Step Verification (2FA) flow
            s2 = client.post(
                "/api/v1/telegram-accounts/auth/start",
                json={"phone_number": "+966500002222", "display_name": "Acc 2222"},
                headers=op_a_hdr,
            )
            assert s2.status_code == 200
            tok2 = s2.json()["login_token"]
            req_2fa = client.post(
                "/api/v1/telegram-accounts/auth/verify",
                json={"login_token": tok2, "code": "54321"},
                headers=op_a_hdr,
            )
            assert req_2fa.status_code == 200
            assert req_2fa.json()["status"] == "PASSWORD_REQUIRED"

            ok_2fa = client.post(
                "/api/v1/telegram-accounts/auth/verify",
                json={"login_token": tok2, "code": "54321", "password": "correct-2fa"},
                headers=op_a_hdr,
            )
            assert ok_2fa.status_code == 200
            assert ok_2fa.json()["status"] == "CONNECTED"
            acc2_id = ok_2fa.json()["account"]["id"]

            # 6. RBAC & Cross-owner isolation: VIEWER & OPERATOR B cannot touch OPERATOR A's account
            assert client.post("/api/v1/telegram-accounts/auth/start", json={"phone_number": "+966500003333"}, headers=viewer_hdr).status_code == 403
            assert client.post(f"/api/v1/telegram-accounts/{acc1['id']}/disconnect", headers=op_b_hdr).status_code == 403
            assert client.post(f"/api/v1/telegram-accounts/{acc1['id']}/reconnect", headers=op_b_hdr).status_code == 403
            assert client.delete(f"/api/v1/telegram-accounts/{acc1['id']}", headers=op_b_hdr).status_code == 403

            # 7. Disconnect acc1 -> does NOT affect acc2 or monitoring service (@ki_g_19)!
            disc = client.post(f"/api/v1/telegram-accounts/{acc1['id']}/disconnect", headers=op_a_hdr)
            assert disc.status_code == 200
            assert disc.json()["connection_state"] == "DISCONNECTED"
            isolated_pg.refresh(mon_state)
            assert mon_state.connection_state == "CONNECTED"
            assert mon_state.account_label == "@ki_g_19"
            db_acc2 = isolated_pg.get(TelegramAccount, acc2_id)
            assert db_acc2 is not None and db_acc2.connection_state == "CONNECTED"

            # 8. Reconnect acc1 + Remove acc2
            reconn = client.post(f"/api/v1/telegram-accounts/{acc1['id']}/reconnect", headers=op_a_hdr)
            assert reconn.status_code == 200
            assert reconn.json()["connection_state"] == "CONNECTED"
            assert fake_driver.last_checked_session == "final_secret_session_901111"

            dele = client.delete(f"/api/v1/telegram-accounts/{acc2_id}", headers=admin_hdr)
            assert dele.status_code == 204
            assert isolated_pg.get(TelegramAccount, acc2_id) is None

            # Verify no secrets in audit logs
            logs = list(isolated_pg.scalars(select(SecurityAuditLog)).all())
            for log in logs:
                assert "final_secret_session" not in (log.details_json or "")
                assert "correct-2fa" not in (log.details_json or "")
    finally:
        set_telethon_client_driver(orig_driver)
        app.dependency_overrides.pop(get_db, None)
