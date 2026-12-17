"""Integration tests for Phase 07 Step 3: Auth, Refresh Rotation, Reuse Detection, CSRF, Redis Rate Limit & RBAC."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import engine, get_db
from app.main import app
from app.modules.auth.models import RefreshToken, SecurityAuditLog
from app.modules.auth.rate_limit import LoginRateLimiter
from app.modules.auth.security import create_access_token, hash_refresh_token
from app.modules.users.bootstrap import create_bootstrap_admin, ensure_default_roles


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
def auth_settings() -> Settings:
    return Settings(
        app_env="development",
        jwt_secret_key="s" * 48,
        jwt_algorithm="HS256",
        access_token_expire_minutes=15,
        refresh_token_expire_days=7,
        cors_origins=["http://localhost:4200", "http://127.0.0.1:4200"],
    )


@pytest.fixture
def api_client(
    db_session: Session,
    auth_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    for mod in (
        "app.api.v1.auth.get_settings",
        "app.modules.auth.dependencies.get_settings",
    ):
        monkeypatch.setattr(mod, lambda s=auth_settings: s)

    # Prevent service commits from closing the rolled-back test transaction prematurely
    monkeypatch.setattr(db_session, "commit", db_session.flush)

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


def _clear_rl(identifier: str) -> None:
    limiter = LoginRateLimiter()
    for ip in ("testclient", "127.0.0.1", "unknown"):
        limiter.reset(ip, identifier)


def test_login_me_refresh_rotation_reuse_detection_and_logout(
    db_session: Session, api_client: TestClient, auth_settings: Settings
) -> None:
    _clear_rl("admin@example.com")
    _clear_rl("mrkt_admin")
    try:
        create_bootstrap_admin(
            db_session,
            email="admin@example.com",
            username="mrkt_admin",
            plain_password="AdminStrongPassword!2026",
            commit=False,
        )

        # 1) Login failure does not leak user existence
        bad_resp = api_client.post(
            "/api/v1/auth/login",
            json={"identifier": "nonexistent@example.com", "password": "WrongPassword!"},
        )
        assert bad_resp.status_code == 401
        assert bad_resp.json()["detail"] == "Invalid credentials."

        # 2) Login success with username & verify HttpOnly/SameSite/Path cookies
        login_resp = api_client.post(
            "/api/v1/auth/login",
            json={"identifier": "mrkt_admin", "password": "AdminStrongPassword!2026"},
        )
        assert login_resp.status_code == 200
        body = login_resp.json()
        access_1 = body["access_token"]
        assert body["user"]["roles"] == ["ADMIN"]
        assert "refresh_token" not in body

        refresh_cookie_1 = api_client.cookies.get(auth_settings.auth_cookie_name)
        csrf_cookie_1 = api_client.cookies.get(auth_settings.csrf_cookie_name)
        assert refresh_cookie_1 and csrf_cookie_1
        set_cookie_headers = login_resp.headers.get_list("set-cookie")
        refresh_header = next(h for h in set_cookie_headers if auth_settings.auth_cookie_name in h)
        assert "httponly" in refresh_header.lower()
        assert "path=/api/v1/auth" in refresh_header.lower()
        assert "samesite=lax" in refresh_header.lower()

        # Refresh token in DB is SHA-256 hashed, never plaintext
        db_tok = db_session.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(refresh_cookie_1))
        )
        assert db_tok is not None
        assert db_tok.token_hash != refresh_cookie_1

        # 3) /auth/me succeeds with Bearer token
        me_resp = api_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_1}"})
        assert me_resp.status_code == 200
        assert me_resp.json()["username"] == "mrkt_admin"

        # 4) Expired access token rejected with 401
        expired_tok = create_access_token(
            subject_user_id=body["user"]["id"],
            roles=["ADMIN"],
            settings=auth_settings,
            now=datetime.now(timezone.utc) - timedelta(minutes=30),
        )
        assert (
            api_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_tok}"}).status_code
            == 401
        )

        # 5) CSRF & Origin protection on /auth/refresh
        assert api_client.post("/api/v1/auth/refresh").status_code == 403
        assert (
            api_client.post(
                "/api/v1/auth/refresh",
                headers={"X-CSRF-Token": csrf_cookie_1, "Origin": "https://evil.example"},
            ).status_code
            == 403
        )

        # 6) Valid Refresh Rotation
        ref_resp = api_client.post(
            "/api/v1/auth/refresh",
            headers={"X-CSRF-Token": csrf_cookie_1, "Origin": "http://localhost:4200"},
        )
        assert ref_resp.status_code == 200
        refresh_cookie_2 = api_client.cookies.get(auth_settings.auth_cookie_name)
        csrf_cookie_2 = api_client.cookies.get(auth_settings.csrf_cookie_name)
        assert refresh_cookie_2 != refresh_cookie_1

        # 7) Reuse Detection: replaying refresh_cookie_1 revokes entire family
        api_client.cookies.set(auth_settings.auth_cookie_name, refresh_cookie_1, path="/api/v1/auth")
        reuse_resp = api_client.post(
            "/api/v1/auth/refresh",
            headers={"X-CSRF-Token": csrf_cookie_2},
        )
        assert reuse_resp.status_code == 401
        assert "reuse" in reuse_resp.json()["detail"].lower()

        # Even refresh_cookie_2 from the same family is now revoked
        api_client.cookies.set(auth_settings.auth_cookie_name, refresh_cookie_2, path="/api/v1/auth")
        assert (
            api_client.post(
                "/api/v1/auth/refresh",
                headers={"X-CSRF-Token": csrf_cookie_2},
            ).status_code
            == 401
        )

        # 8) Login again and test Logout
        login_2 = api_client.post(
            "/api/v1/auth/login",
            json={"identifier": "admin@example.com", "password": "AdminStrongPassword!2026"},
        )
        assert login_2.status_code == 200
        csrf_3 = api_client.cookies.get(auth_settings.csrf_cookie_name)
        logout_resp = api_client.post(
            "/api/v1/auth/logout",
            headers={"X-CSRF-Token": csrf_3},
        )
        assert logout_resp.status_code == 204
    finally:
        _clear_rl("admin@example.com")
        _clear_rl("mrkt_admin")
        _clear_rl("nonexistent@example.com")


def test_redis_rate_limiting_blocks_after_five_failures(
    db_session: Session, api_client: TestClient
) -> None:
    ident = "rl_target@example.com"
    _clear_rl(ident)
    try:
        ensure_default_roles(db_session)
        for _ in range(5):
            r = api_client.post("/api/v1/auth/login", json={"identifier": ident, "password": "wrong"})
            assert r.status_code == 401

        blocked = api_client.post("/api/v1/auth/login", json={"identifier": ident, "password": "wrong"})
        assert blocked.status_code == 429
    finally:
        _clear_rl(ident)


def test_user_management_last_admin_disabled_user_and_audit_logs(
    db_session: Session, api_client: TestClient
) -> None:
    _clear_rl("root_admin@example.com")
    _clear_rl("op_user@example.com")
    try:
        admin_res = create_bootstrap_admin(
            db_session,
            email="root_admin@example.com",
            username="root_admin",
            plain_password="RootAdminPassword!2026",
            commit=False,
        )
        admin_tok = api_client.post(
            "/api/v1/auth/login",
            json={"identifier": "root_admin@example.com", "password": "RootAdminPassword!2026"},
        ).json()["access_token"]
        admin_hdr = {"Authorization": f"Bearer {admin_tok}"}

        # Last ADMIN cannot be disabled or demoted
        assert (
            api_client.patch(
                f"/api/v1/users/{admin_res.user.id}",
                json={"is_active": False},
                headers=admin_hdr,
            ).status_code
            == 409
        )
        assert (
            api_client.put(
                f"/api/v1/users/{admin_res.user.id}/roles",
                json={"roles": ["OPERATOR"]},
                headers=admin_hdr,
            ).status_code
            == 409
        )

        # Create OPERATOR user
        create_op = api_client.post(
            "/api/v1/users",
            json={
                "email": "op_user@example.com",
                "username": "op_user",
                "password": "OperatorPassword!2026",
                "roles": ["OPERATOR"],
            },
            headers=admin_hdr,
        )
        assert create_op.status_code == 201
        op_id = create_op.json()["id"]

        # OPERATOR cannot access /users or /audit-logs (403)
        op_tok = api_client.post(
            "/api/v1/auth/login",
            json={"identifier": "op_user@example.com", "password": "OperatorPassword!2026"},
        ).json()["access_token"]
        op_hdr = {"Authorization": f"Bearer {op_tok}"}
        assert api_client.get("/api/v1/users", headers=op_hdr).status_code == 403
        assert api_client.get("/api/v1/audit-logs", headers=op_hdr).status_code == 403

        # Disable OPERATOR -> revokes sessions & blocks login and Bearer token
        assert (
            api_client.patch(
                f"/api/v1/users/{op_id}",
                json={"is_active": False},
                headers=admin_hdr,
            ).status_code
            == 200
        )
        assert api_client.get("/api/v1/auth/me", headers=op_hdr).status_code == 401
        assert (
            api_client.post(
                "/api/v1/auth/login",
                json={"identifier": "op_user@example.com", "password": "OperatorPassword!2026"},
            ).status_code
            == 403
        )

        # Audit logs recorded without exposing secrets/passwords
        logs_resp = api_client.get("/api/v1/audit-logs?limit=50", headers=admin_hdr)
        assert logs_resp.status_code == 200
        raw_text = logs_resp.text
        assert "OperatorPassword!2026" not in raw_text
        assert "RootAdminPassword!2026" not in raw_text
        actions = {row["action"] for row in logs_resp.json()}
        assert {"AUTH_LOGIN_SUCCESS", "USER_CREATED", "RBAC_ACCESS_DENIED", "USER_DISABLED"} <= actions
    finally:
        _clear_rl("root_admin@example.com")
        _clear_rl("op_user@example.com")
