"""API Router & Pydantic Schema tests for TON Wallet Linking (P8-T1.4-B Step 3.2/1)."""

import base64
from datetime import datetime, timezone
from decimal import Decimal
import uuid

from fastapi.testclient import TestClient
from nacl.signing import SigningKey
from pydantic import ValidationError
import pytest
from pytoniq_core import Address, StateInit, begin_cell
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import delete, select

from app.api.v1.ton_wallets import (
    TonChallengeRequestSchema,
    TonVerifyRequestSchema,
    TonWalletBalanceResponseSchema,
    get_balance_service,
    get_challenge_service,
    get_linking_service,
)
from app.core.config import Settings
from app.core.database import SessionLocal
from app.core.redis import get_redis_client
from app.main import app
from app.modules.auth.models import SecurityAuditLog
from app.modules.auth.security import create_access_token
from app.modules.users.bootstrap import ensure_default_roles
from app.modules.users.models import Role, User, UserRole
from app.modules.wallets.linking_service import TonWalletLinkingService
from app.modules.wallets.models import LinkedTonWallet
from app.modules.wallets.ton_proof import TonProofChallengeService
from app.modules.wallets.ton_proof.verifier import (
    build_ton_proof_message,
    compute_ton_proof_digest,
)
from tests.fixtures.ton_wallet_fixtures import load_v4r2_code_cell


@pytest.fixture
def ton_api_env(monkeypatch: pytest.MonkeyPatch):
    """Isolated TestClient + PostgreSQL + Redis setup for /api/v1/wallets/ton tests."""
    jwt_secret = "test-jwt-secret-for-ton-wallets-api-32chars"
    monkeypatch.setenv("JWT_SECRET_KEY", jwt_secret)
    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = Settings(
        jwt_secret_key=jwt_secret,
        tonconnect_expected_domain="staging.mrkt.local",
    )

    redis_client = get_redis_client()
    redis_client.ping()
    prefix = f"test_ton_api_{uuid.uuid4().hex[:8]}:nonce:"
    challenge_svc = TonProofChallengeService(redis_client=redis_client, key_prefix=prefix)
    linking_svc = TonWalletLinkingService(challenge_service=challenge_svc, settings=settings)

    app.dependency_overrides[get_challenge_service] = lambda: challenge_svc
    app.dependency_overrides[get_linking_service] = lambda: linking_svc

    db = SessionLocal()
    ensure_default_roles(db)
    db.commit()
    created_user_ids: list[int] = []

    def _make_user_and_headers(role_code: str = "OPERATOR") -> tuple[User, dict[str, str]]:
        uname = f"tonapi_{role_code.lower()}_{uuid.uuid4().hex[:8]}"
        user = User(
            username=uname,
            email=f"{uname}@mrkt.local",
            password_hash="argon2id$test_hash",
            is_active=True,
        )
        db.add(user)
        db.flush()
        role = db.scalar(select(Role).where(Role.code == role_code))
        assert role is not None
        db.add(UserRole(user_id=user.id, role_id=role.id))
        db.commit()
        db.refresh(user)
        created_user_ids.append(user.id)
        token = create_access_token(
            subject_user_id=user.id,
            roles=[role_code],
            settings=settings,
        )
        return user, {"Authorization": f"Bearer {token}"}

    client = TestClient(app)
    try:
        yield client, db, redis_client, prefix, _make_user_and_headers
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
        for key in redis_client.scan_iter(f"{prefix}*"):
            redis_client.delete(key)
        if created_user_ids:
            db.execute(
                delete(LinkedTonWallet).where(LinkedTonWallet.user_id.in_(created_user_ids))
            )
            db.execute(
                delete(SecurityAuditLog).where(
                    SecurityAuditLog.actor_user_id.in_(created_user_ids)
                )
            )
            db.execute(delete(UserRole).where(UserRole.user_id.in_(created_user_ids)))
            db.execute(delete(User).where(User.id.in_(created_user_ids)))
            db.commit()
        db.close()


def _sign_wallet_verify_body(
    *,
    nonce: str,
    signing_key: SigningKey,
    version: str = "v4r2",
    domain: str = "staging.mrkt.local",
    chain_id: int = -239,
    account_chain_id: int = -239,
) -> dict:
    from tests.fixtures.ton_wallet_fixtures import (
        load_v3r2_code_cell,
        load_v5r1_code_cell,
    )

    ts = int(datetime.now(timezone.utc).timestamp())
    pubkey = bytes(signing_key.verify_key)
    if version == "v3r2":
        code_cell = load_v3r2_code_cell()
        data_cell = (
            begin_cell()
            .store_uint(0, 32)
            .store_uint(698983191, 32)
            .store_bytes(pubkey)
            .end_cell()
        )
    elif version == "v4r2":
        code_cell = load_v4r2_code_cell()
        data_cell = (
            begin_cell()
            .store_uint(0, 32)
            .store_uint(698983191, 32)
            .store_bytes(pubkey)
            .store_bit(0)
            .end_cell()
        )
    elif version == "v5r1":
        code_cell = load_v5r1_code_cell()
        data_cell = (
            begin_cell()
            .store_uint(1, 1)
            .store_uint(0, 32)
            .store_uint(2147483409, 32)
            .store_bytes(pubkey)
            .end_cell()
        )
    else:
        raise ValueError(f"Unsupported version: {version}")

    state_cell = StateInit(code=code_cell, data=data_cell).serialize()
    state_b64 = base64.b64encode(state_cell.to_boc()).decode("ascii")
    addr = Address((0, state_cell.hash))
    domain_bytes = domain.encode("utf-8")

    msg = build_ton_proof_message(
        workchain=0,
        address_hash=addr.hash_part,
        domain_bytes=domain_bytes,
        timestamp=ts,
        payload_bytes=nonce.encode("utf-8"),
    )
    digest = compute_ton_proof_digest(msg)
    sig_b64 = base64.b64encode(signing_key.sign(digest).signature).decode("ascii")

    return {
        "address": addr.to_str(is_user_friendly=True, is_bounceable=False),
        "chain_id": chain_id,
        "account_chain_id": account_chain_id,
        "account_public_key": pubkey.hex(),
        "wallet_state_init": state_b64,
        "timestamp": ts,
        "domain_value": domain,
        "domain_length_bytes": len(domain_bytes),
        "payload": nonce,
        "signature": sig_b64,
        "wallet_app": "tonkeeper",
    }


def _sign_v4r2_verify_body(
    *,
    nonce: str,
    signing_key: SigningKey,
    domain: str = "staging.mrkt.local",
    chain_id: int = -239,
    account_chain_id: int = -239,
) -> dict:
    return _sign_wallet_verify_body(
        nonce=nonce,
        signing_key=signing_key,
        version="v4r2",
        domain=domain,
        chain_id=chain_id,
        account_chain_id=account_chain_id,
    )


def test_pydantic_schemas_forbid_extra_fields_and_validate_bounds() -> None:
    with pytest.raises(ValidationError):
        TonChallengeRequestSchema(chain_id=-239, user_id=1)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        TonChallengeRequestSchema(chain_id=1)  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        TonVerifyRequestSchema(
            address="0:" + "ab" * 32,
            chain_id=-239,
            account_chain_id=-239,
            wallet_state_init="abc",
            timestamp=1,
            domain_value="staging.mrkt.local",
            domain_length_bytes=18,
            payload="nonce",
            signature="sig",
            user_id=999,  # type: ignore[call-arg]
        )
    with pytest.raises(ValidationError):
        TonVerifyRequestSchema(
            address="0:" + "ab" * 32,
            chain_id=-239,
            account_chain_id=-239,
            wallet_state_init="abc",
            timestamp=0,
            domain_value="staging.mrkt.local",
            domain_length_bytes=18,
            payload="nonce",
            signature="sig",
        )


def test_challenge_verify_list_unlink_and_ownership_via_api(ton_api_env) -> None:
    client, db, _, _, make_user = ton_api_env
    user_a, headers_a = make_user("OPERATOR")
    user_b, headers_b = make_user("OPERATOR")
    admin, headers_admin = make_user("ADMIN")

    # 1. Issue challenge
    ch_resp = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_a)
    assert ch_resp.status_code == 201
    ch_data = ch_resp.json()
    assert ch_data["chain_id"] == -239
    assert ch_data["ttl_seconds"] == 300
    nonce = ch_data["nonce"]

    # Audit log recorded without nonce
    ch_audit = db.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.actor_user_id == user_a.id,
            SecurityAuditLog.action == "TON_PROOF_CHALLENGE_ISSUED",
        )
    )
    assert ch_audit is not None
    assert nonce not in ch_audit.details_json

    # 2. Verify & link
    sk = SigningKey.generate()
    verify_body = _sign_v4r2_verify_body(nonce=nonce, signing_key=sk)
    v_resp = client.post("/api/v1/wallets/ton/verify", json=verify_body, headers=headers_a)
    assert v_resp.status_code == 201
    wallet_data = v_resp.json()
    assert "public_key" not in wallet_data
    assert "state_init_hash" not in wallet_data
    wallet_id = wallet_data["id"]

    # Replay same nonce -> 401 CHALLENGE_NOT_FOUND
    replay_resp = client.post("/api/v1/wallets/ton/verify", json=verify_body, headers=headers_a)
    assert replay_resp.status_code == 401
    assert replay_resp.json()["detail"]["code"] == "CHALLENGE_NOT_FOUND"

    # Extra user_id rejected -> 422
    extra_body = {**verify_body, "user_id": user_b.id}
    assert client.post("/api/v1/wallets/ton/verify", json=extra_body, headers=headers_a).status_code == 422

    # User B tries to link same active wallet -> 409 WALLET_ALREADY_LINKED
    ch_b = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_b).json()
    verify_b = _sign_v4r2_verify_body(nonce=ch_b["nonce"], signing_key=sk)
    dup_resp = client.post("/api/v1/wallets/ton/verify", json=verify_b, headers=headers_b)
    assert dup_resp.status_code == 409
    assert dup_resp.json()["detail"]["code"] == "WALLET_ALREADY_LINKED"

    # 3. List wallets & RBAC cross-user
    list_a = client.get("/api/v1/wallets/ton/", headers=headers_a)
    assert list_a.status_code == 200
    assert len(list_a.json()["items"]) == 1
    assert "public_key" not in list_a.json()["items"][0]

    assert client.get(f"/api/v1/wallets/ton/?user_id={user_a.id}", headers=headers_b).status_code == 403
    list_admin = client.get(f"/api/v1/wallets/ton/?user_id={user_a.id}", headers=headers_admin)
    assert list_admin.status_code == 200
    assert len(list_admin.json()["items"]) == 1

    # 4. Unlink ownership isolation (non-owner -> 404, owner -> 200)
    assert client.delete(f"/api/v1/wallets/ton/{wallet_id}", headers=headers_b).status_code == 404
    del_resp = client.delete(f"/api/v1/wallets/ton/{wallet_id}", headers=headers_a)
    assert del_resp.status_code == 200
    assert del_resp.json()["is_active"] is False
    assert del_resp.json()["unlinked_at"] is not None


def test_rbac_anonymous_analyst_viewer_and_balance_di_boundary(ton_api_env) -> None:
    client, _, _, _, make_user = ton_api_env
    _, headers_op = make_user("OPERATOR")
    _, headers_analyst = make_user("ANALYST")
    _, headers_viewer = make_user("VIEWER")

    endpoints = [
        ("POST", "/api/v1/wallets/ton/challenge", {"chain_id": -239}),
        ("POST", "/api/v1/wallets/ton/verify", {"address": "x", "chain_id": -239, "account_chain_id": -239, "wallet_state_init": "x", "timestamp": 1, "domain_value": "a.b", "domain_length_bytes": 3, "payload": "p", "signature": "s"}),
        ("GET", "/api/v1/wallets/ton/", None),
        ("DELETE", "/api/v1/wallets/ton/1", None),
        ("GET", "/api/v1/wallets/ton/1/balance", None),
    ]
    for method, url, body in endpoints:
        # Anonymous -> 401
        r_anon = client.request(method, url, json=body)
        assert r_anon.status_code == 401
        # ANALYST & VIEWER -> 403
        assert client.request(method, url, json=body, headers=headers_analyst).status_code == 403
        assert client.request(method, url, json=body, headers=headers_viewer).status_code == 403

    # Balance endpoint now wired to TonWalletBalanceService -> 404 WALLET_NOT_FOUND for unknown wallet
    r_bal = client.get("/api/v1/wallets/ton/999999/balance", headers=headers_op)
    assert r_bal.status_code == 404
    assert r_bal.json()["detail"]["code"] == "WALLET_NOT_FOUND"

    # With DI override, schema contract validates cleanly
    class StubBalanceProvider:
        def get_wallet_balance(self, db, *, actor_user, wallet_id, ip_address=None):
            return TonWalletBalanceResponseSchema(
                wallet_id=wallet_id,
                public_address="0:" + "ab" * 32,
                chain_id=-239,
                balance_ton=Decimal("1.500000000"),
                balance_nanotons="1500000000",
                fetched_at=datetime.now(timezone.utc),
                cached=False,
                source="toncenter",
            )

    app.dependency_overrides[get_balance_service] = lambda: StubBalanceProvider()
    r_stub = client.get("/api/v1/wallets/ton/1/balance", headers=headers_op)
    assert r_stub.status_code == 200
    assert r_stub.json()["balance_nanotons"] == "1500000000"


def test_challenge_redis_unavailable_returns_503(ton_api_env) -> None:
    client, _, _, _, make_user = ton_api_env
    _, headers_op = make_user("OPERATOR")

    class BrokenRedis:
        def set(self, *args, **kwargs):
            raise RedisConnectionError("down")

    app.dependency_overrides[get_challenge_service] = lambda: TonProofChallengeService(
        redis_client=BrokenRedis()  # type: ignore[arg-type]
    )
    resp = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_op)
    assert resp.status_code == 503
    assert resp.json()["detail"]["code"] == "REDIS_UNAVAILABLE"


def test_wallet_id_path_validation_returns_422_for_zero_and_negative(ton_api_env) -> None:
    client, _, _, _, make_user = ton_api_env
    _, headers_op = make_user("OPERATOR")

    for bad_id in (0, -1):
        assert client.delete(f"/api/v1/wallets/ton/{bad_id}", headers=headers_op).status_code == 422
        assert client.get(f"/api/v1/wallets/ton/{bad_id}/balance", headers=headers_op).status_code == 422


def test_challenge_audit_failure_revokes_redis_orphan_key(ton_api_env) -> None:
    from unittest.mock import patch

    client, _, redis_client, prefix, make_user = ton_api_env
    _, headers_op = make_user("OPERATOR")

    with patch("app.api.v1.ton_wallets.AuditService.log_event", side_effect=RuntimeError("audit fail")):
        resp = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_op)

    assert resp.status_code == 500
    assert resp.json()["detail"]["code"] == "INTERNAL_SERVER_ERROR"
    assert list(redis_client.scan_iter(f"{prefix}*")) == []


def test_verify_chain_mismatch_domain_mismatch_and_other_user_challenge_via_api(ton_api_env) -> None:
    client, _, redis_client, prefix, make_user = ton_api_env
    _, headers_a = make_user("OPERATOR")
    _, headers_b = make_user("OPERATOR")
    sk = SigningKey.generate()

    ch_a = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_a).json()
    nonce_a = ch_a["nonce"]

    # 1. chain_id != account_chain_id -> 422 CHAIN_CONTEXT_MISMATCH
    bad_chain_body = _sign_v4r2_verify_body(
        nonce=nonce_a,
        signing_key=sk,
        chain_id=-239,
        account_chain_id=-3,
    )
    r_chain = client.post("/api/v1/wallets/ton/verify", json=bad_chain_body, headers=headers_a)
    assert r_chain.status_code == 422
    assert r_chain.json()["detail"]["code"] == "CHAIN_CONTEXT_MISMATCH"
    assert redis_client.get(f"{prefix}{nonce_a}") is not None

    # 2. domain mismatch -> 422 INVALID_TON_PROOF
    bad_domain_body = _sign_v4r2_verify_body(
        nonce=nonce_a,
        signing_key=sk,
        domain="evil.attacker.com",
    )
    r_dom = client.post("/api/v1/wallets/ton/verify", json=bad_domain_body, headers=headers_a)
    assert r_dom.status_code == 422
    assert r_dom.json()["detail"]["code"] == "INVALID_TON_PROOF"
    assert redis_client.get(f"{prefix}{nonce_a}") is not None

    # 3. User B tries to use User A's challenge -> 403 CHALLENGE_USER_MISMATCH (challenge intact)
    valid_a_body = _sign_v4r2_verify_body(nonce=nonce_a, signing_key=sk)
    r_user = client.post("/api/v1/wallets/ton/verify", json=valid_a_body, headers=headers_b)
    assert r_user.status_code == 403
    assert r_user.json()["detail"]["code"] == "CHALLENGE_USER_MISMATCH"
    assert redis_client.get(f"{prefix}{nonce_a}") is not None

    # User A can still verify
    assert client.post("/api/v1/wallets/ton/verify", json=valid_a_body, headers=headers_a).status_code == 201


def test_inactive_user_jwt_admin_unlink_and_include_inactive_via_api(ton_api_env) -> None:
    client, db, _, _, make_user = ton_api_env
    user_a, headers_a = make_user("OPERATOR")
    admin, headers_admin = make_user("ADMIN")
    sk = SigningKey.generate()

    # Link wallet for User A
    ch = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_a).json()
    body = _sign_v4r2_verify_body(nonce=ch["nonce"], signing_key=sk)
    linked = client.post("/api/v1/wallets/ton/verify", json=body, headers=headers_a).json()
    wallet_id = linked["id"]

    # ADMIN unlinks User A's wallet
    del_resp = client.delete(f"/api/v1/wallets/ton/{wallet_id}", headers=headers_admin)
    assert del_resp.status_code == 200
    assert del_resp.json()["is_active"] is False

    unlink_audit = db.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.actor_user_id == admin.id,
            SecurityAuditLog.action == "TON_WALLET_UNLINKED",
            SecurityAuditLog.target_id == str(wallet_id),
        )
    )
    assert unlink_audit is not None

    # include_inactive=true returns the unlinked wallet; default returns empty
    assert client.get("/api/v1/wallets/ton/", headers=headers_a).json()["items"] == []
    hist = client.get("/api/v1/wallets/ton/?include_inactive=true", headers=headers_a).json()["items"]
    assert len(hist) == 1
    assert hist[0]["id"] == wallet_id
    assert hist[0]["is_active"] is False

    # Deactivate User A -> valid JWT must now get 401 on all 5 endpoints
    user_a.is_active = False
    db.commit()
    assert client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_a).status_code == 401
    assert client.post("/api/v1/wallets/ton/verify", json=body, headers=headers_a).status_code == 401
    assert client.get("/api/v1/wallets/ton/", headers=headers_a).status_code == 401
    assert client.delete(f"/api/v1/wallets/ton/{wallet_id}", headers=headers_a).status_code == 401
    assert client.get(f"/api/v1/wallets/ton/{wallet_id}/balance", headers=headers_a).status_code == 401


def test_challenge_db_commit_failure_rolls_back_and_deletes_redis_key(ton_api_env) -> None:
    from unittest.mock import patch
    from sqlalchemy.exc import OperationalError

    client, db, redis_client, prefix, make_user = ton_api_env
    user, headers_op = make_user("OPERATOR")

    real_commit = db.commit
    commit_calls = {"count": 0}

    def _failing_commit():
        commit_calls["count"] += 1
        raise OperationalError("COMMIT", {}, Exception("db commit failed"))

    from app.core.database import get_db

    def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    with patch.object(db, "commit", side_effect=_failing_commit):
        with patch.object(db, "rollback", wraps=db.rollback) as mock_rollback:
            resp = client.post(
                "/api/v1/wallets/ton/challenge",
                json={"chain_id": -239},
                headers=headers_op,
            )
            assert mock_rollback.call_count >= 1

    app.dependency_overrides.pop(get_db, None)
    assert commit_calls["count"] == 1
    assert resp.status_code == 500
    assert resp.json()["detail"]["code"] == "INTERNAL_SERVER_ERROR"
    assert "nonce" not in resp.json()
    assert list(redis_client.scan_iter(f"{prefix}*")) == []

    # Confirm no TON_PROOF_CHALLENGE_ISSUED row persisted in PostgreSQL
    audit = db.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.actor_user_id == user.id,
            SecurityAuditLog.action == "TON_PROOF_CHALLENGE_ISSUED",
        )
    )
    assert audit is None
    _ = real_commit


def test_revoke_challenge_redis_failure_still_fails_500_without_leaking_nonce(
    ton_api_env,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from unittest.mock import patch

    client, _, redis_client, prefix, make_user = ton_api_env
    _, headers_op = make_user("OPERATOR")

    issued_nonces: list[str] = []
    real_svc = app.dependency_overrides[get_challenge_service]()
    real_issue = real_svc.issue_challenge

    def _capturing_issue(**kwargs):
        dto = real_issue(**kwargs)
        issued_nonces.append(dto.nonce)
        return dto

    with caplog.at_level("DEBUG"):
        with patch.object(real_svc, "issue_challenge", side_effect=_capturing_issue):
            with patch("app.api.v1.ton_wallets.AuditService.log_event", side_effect=RuntimeError("audit fail")):
                with patch.object(redis_client, "delete", side_effect=RedisConnectionError("redis delete failed")):
                    resp = client.post(
                        "/api/v1/wallets/ton/challenge",
                        json={"chain_id": -239},
                        headers=headers_op,
                    )

    assert len(issued_nonces) == 1
    leaked_nonce = issued_nonces[0]
    assert resp.status_code == 500
    assert leaked_nonce not in resp.text
    assert leaked_nonce not in caplog.text
    # When Redis delete itself fails, the key remains bounded by its 300s TTL
    assert redis_client.ttl(f"{prefix}{leaked_nonce}") > 0


def test_revoke_challenge_deletes_only_target_nonce_not_other_users(ton_api_env) -> None:
    client, _, redis_client, prefix, make_user = ton_api_env
    _, headers_a = make_user("OPERATOR")
    _, headers_b = make_user("OPERATOR")

    nonce_a = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_a).json()["nonce"]
    nonce_b = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_b).json()["nonce"]

    svc = app.dependency_overrides[get_challenge_service]()
    svc.revoke_challenge(nonce_a)

    assert redis_client.get(f"{prefix}{nonce_a}") is None
    assert redis_client.get(f"{prefix}{nonce_b}") is not None


def test_http_challenge_422_and_v3r2_v5r1_verify_via_api(ton_api_env) -> None:
    """Covers TC-API-02 and TC-API-04 (V3R2 & V5R1 via HTTP /verify)."""
    client, db, _, _, make_user = ton_api_env
    user, headers = make_user("OPERATOR")

    # TC-API-02: invalid chain_id and extra user_id rejected over HTTP with 422.
    assert (
        client.post("/api/v1/wallets/ton/challenge", json={"chain_id": 1}, headers=headers).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/wallets/ton/challenge",
            json={"chain_id": -239, "user_id": user.id},
            headers=headers,
        ).status_code
        == 422
    )

    # TC-API-04: V3R2 & V5R1 verify & link over HTTP.
    for version, expected_ver in (("v3r2", "wallet_v3r2"), ("v5r1", "wallet_v5r1")):
        ch = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers).json()
        body = _sign_wallet_verify_body(
            nonce=ch["nonce"],
            signing_key=SigningKey.generate(),
            version=version,
        )
        resp = client.post("/api/v1/wallets/ton/verify", json=body, headers=headers)
        assert resp.status_code == 201
        data = resp.json()
        assert data["wallet_version"] == expected_ver
        assert "public_key" not in data
        assert "state_init_hash" not in data
        audit = db.scalar(
            select(SecurityAuditLog).where(
                SecurityAuditLog.actor_user_id == user.id,
                SecurityAuditLog.action == "TON_WALLET_LINKED",
                SecurityAuditLog.target_id == str(data["id"]),
            )
        )
        assert audit is not None


def test_http_verify_redis_chain_mismatch_expired_missing_and_db_503(ton_api_env) -> None:
    """Covers TC-API-06 (Redis chain), TC-API-08 (missing & expired), TC-API-10, and TC-API-11."""
    from datetime import timedelta
    import json
    from unittest.mock import patch
    from sqlalchemy.exc import OperationalError

    client, db, redis_client, prefix, make_user = ton_api_env
    user_a, headers_a = make_user("OPERATOR")
    _, headers_b = make_user("OPERATOR")
    sk = SigningKey.generate()

    # 1. TC-API-06: Challenge issued for -239, client submits -3 for both chain_id & account_chain_id -> 422, nonce kept.
    ch = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_a).json()
    nonce = ch["nonce"]
    mismatch_body = _sign_wallet_verify_body(
        nonce=nonce,
        signing_key=sk,
        chain_id=-3,
        account_chain_id=-3,
    )
    r_mismatch = client.post("/api/v1/wallets/ton/verify", json=mismatch_body, headers=headers_a)
    assert r_mismatch.status_code == 422
    assert r_mismatch.json()["detail"]["code"] == "INVALID_TON_PROOF"
    assert redis_client.get(f"{prefix}{nonce}") is not None

    # 2. TC-API-08: Nonexistent nonce & expired nonce both return unified 401 CHALLENGE_NOT_FOUND.
    missing_body = _sign_wallet_verify_body(nonce="nonexistent_nonce_value_123456", signing_key=sk)
    r_missing = client.post("/api/v1/wallets/ton/verify", json=missing_body, headers=headers_a)
    assert r_missing.status_code == 401
    assert r_missing.json()["detail"]["code"] == "CHALLENGE_NOT_FOUND"

    ch_exp = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_a).json()
    exp_nonce = ch_exp["nonce"]
    raw_stored = json.loads(redis_client.get(f"{prefix}{exp_nonce}"))
    raw_stored["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
    redis_client.set(f"{prefix}{exp_nonce}", json.dumps(raw_stored), ex=60)
    exp_body = _sign_wallet_verify_body(nonce=exp_nonce, signing_key=sk)
    r_exp = client.post("/api/v1/wallets/ton/verify", json=exp_body, headers=headers_a)
    assert r_exp.status_code == 401
    assert r_exp.json()["detail"]["code"] == "CHALLENGE_NOT_FOUND"

    # 3. TC-API-11: DB OperationalError after nonce consumption -> 503 DATABASE_UNAVAILABLE & nonce NOT restored.
    ch_db = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_a).json()
    db_nonce = ch_db["nonce"]
    db_body = _sign_wallet_verify_body(nonce=db_nonce, signing_key=sk)

    from app.core.database import get_db

    def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    with patch.object(db, "commit", side_effect=OperationalError("COMMIT", {}, Exception("db down"))):
        r_503 = client.post("/api/v1/wallets/ton/verify", json=db_body, headers=headers_a)
    app.dependency_overrides.pop(get_db, None)
    assert r_503.status_code == 503
    assert r_503.json()["detail"]["code"] == "DATABASE_UNAVAILABLE"
    assert redis_client.get(f"{prefix}{db_nonce}") is None
    r_retry = client.post("/api/v1/wallets/ton/verify", json=db_body, headers=headers_a)
    assert r_retry.status_code == 401
    assert r_retry.json()["detail"]["code"] == "CHALLENGE_NOT_FOUND"

    # 4. TC-API-10: Duplicate wallet -> 409 WALLET_ALREADY_LINKED (no owner leak) & nonce stays consumed.
    valid_a_body = _sign_wallet_verify_body(
        nonce=nonce, signing_key=sk, chain_id=-239, account_chain_id=-239
    )
    assert client.post("/api/v1/wallets/ton/verify", json=valid_a_body, headers=headers_a).status_code == 201
    ch_dup = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_b).json()
    dup_nonce = ch_dup["nonce"]
    dup_body = _sign_wallet_verify_body(nonce=dup_nonce, signing_key=sk)
    r_dup = client.post("/api/v1/wallets/ton/verify", json=dup_body, headers=headers_b)
    assert r_dup.status_code == 409
    assert r_dup.json()["detail"]["code"] == "WALLET_ALREADY_LINKED"
    assert user_a.username not in r_dup.text
    assert str(user_a.id) not in r_dup.text
    assert client.post("/api/v1/wallets/ton/verify", json=dup_body, headers=headers_b).status_code == 401


def test_http_listing_and_unlink_audit_contracts(ton_api_env) -> None:
    """Covers TC-API-12, TC-API-13 (ADMIN audit & 500 fail-closed), and TC-API-15."""
    from unittest.mock import patch

    client, db, _, _, make_user = ton_api_env
    user_a, headers_a = make_user("OPERATOR")
    user_b, headers_b = make_user("OPERATOR")
    admin, headers_admin = make_user("ADMIN")

    ch = client.post("/api/v1/wallets/ton/challenge", json={"chain_id": -239}, headers=headers_a).json()
    wallet = client.post(
        "/api/v1/wallets/ton/verify",
        json=_sign_wallet_verify_body(nonce=ch["nonce"], signing_key=SigningKey.generate()),
        headers=headers_a,
    ).json()

    # TC-API-12: Self-list writes NO ADMIN_WALLET_LIST audit.
    assert client.get("/api/v1/wallets/ton/", headers=headers_a).status_code == 200
    assert (
        db.scalar(
            select(SecurityAuditLog).where(
                SecurityAuditLog.actor_user_id == user_a.id,
                SecurityAuditLog.action == "ADMIN_WALLET_LIST",
            )
        )
        is None
    )

    # TC-API-13: ADMIN cross-user list persists ADMIN_WALLET_LIST audit; fails 500 if audit fails.
    assert (
        client.get(f"/api/v1/wallets/ton/?user_id={user_a.id}", headers=headers_admin).status_code == 200
    )
    admin_audit = db.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.actor_user_id == admin.id,
            SecurityAuditLog.action == "ADMIN_WALLET_LIST",
            SecurityAuditLog.target_id == str(user_a.id),
        )
    )
    assert admin_audit is not None

    with patch("app.modules.wallets.linking_service.AuditService.log_event", side_effect=RuntimeError("audit fail")):
        r_admin_500 = client.get(f"/api/v1/wallets/ton/?user_id={user_a.id}", headers=headers_admin)
        assert r_admin_500.status_code == 500

    # TC-API-15: Non-owner OPERATOR DELETE -> 404 WALLET_NOT_FOUND + UNAUTHORIZED_WALLET_ACCESS audit.
    r_idor = client.delete(f"/api/v1/wallets/ton/{wallet['id']}", headers=headers_b)
    assert r_idor.status_code == 404
    assert r_idor.json()["detail"]["code"] == "WALLET_NOT_FOUND"
    idor_audit = db.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.actor_user_id == user_b.id,
            SecurityAuditLog.action == "UNAUTHORIZED_WALLET_ACCESS",
            SecurityAuditLog.target_id == str(wallet["id"]),
        )
    )
    assert idor_audit is not None
