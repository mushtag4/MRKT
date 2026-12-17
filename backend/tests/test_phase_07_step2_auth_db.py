"""Tests for Phase 07 Step 2: Auth & RBAC Foundation, Migrations, and Bootstrap Admin."""

from collections.abc import Generator
from decimal import Decimal
import os
from pathlib import Path
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import engine
from app.modules.auth.models import RefreshToken, SecurityAuditLog
from app.modules.auth.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    hash_refresh_token,
    require_jwt_secret,
    verify_password,
)
from app.modules.rules.models import BuyRule, DryRunOpportunity
from app.modules.users.bootstrap import (
    create_bootstrap_admin,
    ensure_default_roles,
    reassign_orphan_records_to_admin,
)
from app.modules.users.models import ROLE_CODES, Role, User, UserRole
from app.modules.wallets.models import SimulatedWallet

BACKEND_DIR = Path(__file__).resolve().parents[1]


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


def test_argon2id_password_hashing_and_no_default_jwt_secret() -> None:
    """Passwords use Argon2id (never plaintext) and JWT_SECRET_KEY has no default."""
    pw_hash = hash_password("StrongPass!2026")
    assert pw_hash.startswith("$argon2id$")
    assert "StrongPass!2026" not in pw_hash
    assert verify_password("StrongPass!2026", pw_hash) is True
    assert verify_password("WrongPass!2026", pw_hash) is False

    # No default secret allowed
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        require_jwt_secret(Settings(jwt_secret_key=None))
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        require_jwt_secret(Settings(jwt_secret_key="too-short"))

    cfg = Settings(jwt_secret_key="a" * 40, access_token_expire_minutes=15)
    token = create_access_token(subject_user_id=7, roles=["ADMIN"], settings=cfg)
    decoded = decode_access_token(token, settings=cfg)
    assert decoded["sub"] == "7"
    assert decoded["roles"] == ["ADMIN"]

    # Refresh token hashes deterministically with SHA-256
    digest = hash_refresh_token("raw-secret-token")
    assert len(digest) == 64
    assert digest != "raw-secret-token"


def test_user_unique_email_and_username_and_roles(db_session: Session) -> None:
    """Enforces unique email & username and links users to seeded RBAC roles."""
    roles = ensure_default_roles(db_session)
    assert set(roles.keys()) == set(ROLE_CODES)

    u1 = User(
        email="alice@example.com",
        username="alice",
        password_hash=hash_password("AlicePass!2026"),
    )
    db_session.add(u1)
    db_session.flush()
    db_session.add(UserRole(user_id=u1.id, role_id=roles["OPERATOR"].id))
    db_session.flush()
    db_session.refresh(u1)
    assert u1.role_codes == {"OPERATOR"}

    # Duplicate email fails
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                User(
                    email="alice@example.com",
                    username="alice2",
                    password_hash=hash_password("OtherPass!2026"),
                )
            )
            db_session.flush()

    # Duplicate username fails
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.add(
                User(
                    email="alice2@example.com",
                    username="alice",
                    password_hash=hash_password("OtherPass!2026"),
                )
            )
            db_session.flush()


def test_bootstrap_admin_and_orphan_reassignment(db_session: Session) -> None:
    """Creates initial ADMIN safely, blocks second bootstrap, and leaves zero orphan rows."""
    res = create_bootstrap_admin(
        db_session,
        email="Admin@Example.com",
        username="mrkt_admin",
        plain_password="AdminStrongPassword!2026",
        commit=False,
    )
    assert res.user.email == "admin@example.com"
    assert res.user.is_superuser is True
    assert res.user.role_codes == {"ADMIN"}

    # Second bootstrap attempt must fail
    with pytest.raises(ValueError, match="already exists"):
        create_bootstrap_admin(
            db_session,
            email="admin2@example.com",
            username="admin2",
            plain_password="AdminStrongPassword!2026",
            commit=False,
        )

    # Verify audit log recorded without exposing password
    logs = list(
        db_session.scalars(
            select(SecurityAuditLog).where(SecurityAuditLog.action == "BOOTSTRAP_ADMIN_CREATED")
        ).all()
    )
    assert len(logs) == 1
    assert "AdminStrongPassword" not in logs[0].details_json

    # Verify zero orphan rows in ownership-protected tables
    assert db_session.scalar(select(SimulatedWallet.id).where(SimulatedWallet.owner_user_id.is_(None))) is None
    assert db_session.scalar(select(BuyRule.id).where(BuyRule.owner_user_id.is_(None))) is None
    assert db_session.scalar(select(DryRunOpportunity.id).where(DryRunOpportunity.owner_user_id.is_(None))) is None

    # Reassign helper runs cleanly on 0 orphans
    w_cnt, r_cnt, o_cnt = reassign_orphan_records_to_admin(db_session, res.user.id)
    assert (w_cnt, r_cnt, o_cnt) == (0, 0, 0)


def test_alembic_upgrade_and_downgrade_in_isolated_database() -> None:
    """Run full Alembic upgrade head, downgrade -1, and re-upgrade on an isolated DB."""
    test_db_name = "mrkt_phase07_mig_test"
    base_url = Settings().database_url
    admin_url = base_url.rsplit("/", 1)[0] + "/postgres"
    isolated_url = base_url.rsplit("/", 1)[0] + f"/{test_db_name}"

    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {test_db_name} WITH (FORCE)"))
            conn.execute(text(f"CREATE DATABASE {test_db_name}"))

        env = {**os.environ, "DATABASE_URL": isolated_url}
        alembic_exe = str(BACKEND_DIR / ".venv" / "Scripts" / "alembic.exe")

        up1 = subprocess.run([alembic_exe, "upgrade", "head"], cwd=str(BACKEND_DIR), env=env, capture_output=True, text=True)
        assert up1.returncode == 0, up1.stderr

        down1 = subprocess.run([alembic_exe, "downgrade", "-1"], cwd=str(BACKEND_DIR), env=env, capture_output=True, text=True)
        assert down1.returncode == 0, down1.stderr

        up2 = subprocess.run([alembic_exe, "upgrade", "head"], cwd=str(BACKEND_DIR), env=env, capture_output=True, text=True)
        assert up2.returncode == 0, up2.stderr

        # Verify seeded roles exist in isolated DB after re-upgrade
        iso_engine = create_engine(isolated_url)
        with iso_engine.connect() as conn:
            role_count = conn.execute(text("SELECT count(*) FROM roles")).scalar()
            assert role_count == 4
        iso_engine.dispose()
    finally:
        with admin_engine.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {test_db_name} WITH (FORCE)"))
        admin_engine.dispose()
