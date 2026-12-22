"""Authentication persistence, cookie/CSRF security, refresh rotation, and logout tests."""

from __future__ import annotations

from collections.abc import Generator
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import get_db
from app.main import app
from app.modules.auth.security import hash_password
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


@pytest.mark.parametrize("role_code", ["ADMIN", "OPERATOR"])
def test_login_refresh_csrf_and_logout_persistence(
    role_code: str,
    isolated_pg: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    suffix = uuid4().hex[:8]
    settings = Settings(
        _env_file=None,
        app_env="development",
        jwt_secret_key="authp_" + "k" * 44,
        cors_origins=["http://localhost:4200"],
    )
    for mod in (
        "app.api.v1.auth.get_settings",
        "app.modules.auth.dependencies.get_settings",
    ):
        monkeypatch.setattr(mod, lambda s=settings: s)

    roles = ensure_default_roles(isolated_pg)
    user = User(
        email=f"ap_{role_code.lower()}_{suffix}@example.com",
        username=f"ap_{role_code.lower()}_{suffix}",
        password_hash=hash_password("StrongPass123!"),
        is_active=True,
        is_superuser=(role_code == "ADMIN"),
    )
    isolated_pg.add(user)
    isolated_pg.flush()
    isolated_pg.add(UserRole(user_id=user.id, role_id=roles[role_code].id))
    isolated_pg.flush()

    def _override_db():
        yield _RollbackSessionProxy(isolated_pg)

    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as client:
            # 1. Login issues HttpOnly refresh cookie + readable CSRF cookie
            login_resp = client.post(
                "/api/v1/auth/login",
                json={"identifier": user.username, "password": "StrongPass123!"},
                headers={"Origin": "http://localhost:4200"},
            )
            assert login_resp.status_code == 200
            csrf1 = login_resp.json()["csrf_token"]
            assert settings.auth_cookie_name in login_resp.cookies
            assert login_resp.cookies.get(settings.csrf_cookie_name) == csrf1

            # 2. Refresh WITHOUT X-CSRF-Token header MUST fail with 403 (CSRF protection preserved)
            no_csrf = client.post(
                "/api/v1/auth/refresh",
                headers={"Origin": "http://localhost:4200"},
            )
            assert no_csrf.status_code == 403

            # 3. Refresh WITH X-CSRF-Token + same-origin cookies succeeds (200) and rotates tokens
            ref_resp = client.post(
                "/api/v1/auth/refresh",
                headers={"Origin": "http://localhost:4200", "X-CSRF-Token": csrf1},
            )
            assert ref_resp.status_code == 200
            csrf2 = ref_resp.json()["csrf_token"]
            new_access = ref_resp.json()["access_token"]
            assert ref_resp.json()["user"]["username"] == user.username
            assert role_code in ref_resp.json()["user"]["roles"]

            # 4. /auth/me works with rotated access token
            me_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_access}"})
            assert me_resp.status_code == 200
            assert me_resp.json()["username"] == user.username

            # 5. Logout revokes refresh session
            out_resp = client.post(
                "/api/v1/auth/logout",
                headers={"Origin": "http://localhost:4200", "X-CSRF-Token": csrf2},
            )
            assert out_resp.status_code == 204

            # 6. Refresh after logout fails (401 or 403 since cookies cleared)
            after_out = client.post(
                "/api/v1/auth/refresh",
                headers={"Origin": "http://localhost:4200", "X-CSRF-Token": csrf2},
            )
            assert after_out.status_code in (401, 403)
    finally:
        app.dependency_overrides.pop(get_db, None)
