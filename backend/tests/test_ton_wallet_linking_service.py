"""PostgreSQL + real-Redis integration tests for TonWalletLinkingService (P8-T1.4-B Step 2)."""

import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import uuid

from nacl.signing import SigningKey
import pytest
from pytoniq_core import Address, StateInit, begin_cell
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import SessionLocal
from app.core.redis import get_redis_client
from app.modules.auth.models import SecurityAuditLog
from app.modules.users.bootstrap import ensure_default_roles
from app.modules.users.models import Role, User, UserRole
from app.modules.wallets.linking_service import (
    LinkedWalletDTO,
    LinkWalletCommand,
    TonWalletLinkingService,
    WalletLinkingError,
)
from app.modules.wallets.models import LinkedTonWallet
from app.modules.wallets.ton_proof import TonProofChallengeService
from app.modules.wallets.ton_proof.verifier import (
    build_ton_proof_message,
    compute_ton_proof_digest,
)
from tests.fixtures.ton_wallet_fixtures import load_v4r2_code_cell


@pytest.fixture
def linking_env():
    """Isolated PostgreSQL + real Redis environment cleaned up after each test."""
    redis_client = get_redis_client()
    redis_client.ping()
    prefix = f"test_link_{uuid.uuid4().hex[:8]}:nonce:"
    challenge_svc = TonProofChallengeService(redis_client=redis_client, key_prefix=prefix)
    settings = Settings(
        jwt_secret_key="test-secret-for-linking-service-min-32-chars",
        tonconnect_expected_domain="staging.mrkt.local",
    )
    service = TonWalletLinkingService(challenge_service=challenge_svc, settings=settings)

    created_user_ids: list[int] = []
    db = SessionLocal()
    ensure_default_roles(db)
    db.commit()

    def _create_user(role_code: str = "OPERATOR", is_active: bool = True) -> User:
        uname = f"wl_{role_code.lower()}_{uuid.uuid4().hex[:8]}"
        user = User(
            username=uname,
            email=f"{uname}@mrkt.local",
            password_hash="argon2id$test_hash",
            is_active=is_active,
        )
        db.add(user)
        db.flush()
        role = db.scalar(select(Role).where(Role.code == role_code))
        assert role is not None
        db.add(UserRole(user_id=user.id, role_id=role.id))
        db.commit()
        db.refresh(user)
        created_user_ids.append(user.id)
        return user

    try:
        yield db, service, challenge_svc, redis_client, prefix, _create_user
    finally:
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


def _build_link_command(
    *,
    nonce: str,
    signing_key: SigningKey,
    domain: str = "staging.mrkt.local",
    chain_id: int = -239,
    account_chain_id: int = -239,
    timestamp: int | None = None,
    use_friendly_address: bool = False,
) -> tuple[LinkWalletCommand, str]:
    ts = timestamp if timestamp is not None else int(datetime.now(timezone.utc).timestamp())
    pubkey = bytes(signing_key.verify_key)
    code_cell = load_v4r2_code_cell()
    data_cell = (
        begin_cell()
        .store_uint(0, 32)
        .store_uint(698983191, 32)
        .store_bytes(pubkey)
        .store_bit(0)
        .end_cell()
    )
    state_cell = StateInit(code=code_cell, data=data_cell).serialize()
    state_b64 = base64.b64encode(state_cell.to_boc()).decode("ascii")
    addr = Address((0, state_cell.hash))
    canonical = addr.to_str(is_user_friendly=False)
    sent_address = addr.to_str(is_user_friendly=True, is_bounceable=False) if use_friendly_address else canonical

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

    cmd = LinkWalletCommand(
        address=sent_address,
        chain_id=chain_id,
        account_chain_id=account_chain_id,
        wallet_state_init=state_b64,
        timestamp=ts,
        domain_value=domain,
        domain_length_bytes=len(domain_bytes),
        payload=nonce,
        signature=sig_b64,
        account_public_key=pubkey.hex(),
        wallet_app="tonkeeper",
    )
    return cmd, canonical


def test_verify_and_link_success_normalizes_address_and_omits_secrets(linking_env) -> None:
    db, service, challenge_svc, redis_client, prefix, create_user = linking_env
    user = create_user("OPERATOR")
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)

    ch = challenge_svc.issue_challenge(user_id=user.id, chain="-239", now_utc=now_dt)
    cmd, canonical = _build_link_command(
        nonce=ch.nonce,
        signing_key=sk,
        timestamp=int(now_dt.timestamp()),
        use_friendly_address=True,  # UQ... friendly format
    )

    dto = service.verify_and_link_wallet(
        db,
        actor_user=user,
        command=cmd,
        ip_address="127.0.0.1",
        now_utc=now_dt + timedelta(seconds=3),
    )

    assert isinstance(dto, LinkedWalletDTO)
    assert dto.public_address == canonical
    assert dto.chain_id == -239
    assert dto.is_active is True
    assert not hasattr(dto, "public_key")
    assert not hasattr(dto, "state_init_hash")

    # Nonce consumed
    assert redis_client.get(f"{prefix}{ch.nonce}") is None

    # Audit log recorded atomically without sensitive proof fields
    audit = db.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.actor_user_id == user.id,
            SecurityAuditLog.action == "TON_WALLET_LINKED",
            SecurityAuditLog.status == "SUCCESS",
        )
    )
    assert audit is not None
    assert ch.nonce not in audit.details_json
    assert cmd.signature not in audit.details_json


def test_domain_and_chain_context_mismatches_do_not_consume_nonce(linking_env) -> None:
    db, service, challenge_svc, redis_client, prefix, create_user = linking_env
    user = create_user("OPERATOR")
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)
    ch = challenge_svc.issue_challenge(user_id=user.id, chain="-239", now_utc=now_dt)
    valid_cmd, _ = _build_link_command(nonce=ch.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))

    # 1. Spoofed domain
    spoofed_domain_cmd = replace(valid_cmd, domain_value="evil.attacker.com", domain_length_bytes=17)
    with pytest.raises(WalletLinkingError) as exc_dom:
        service.verify_and_link_wallet(db, actor_user=user, command=spoofed_domain_cmd, now_utc=now_dt)
    assert exc_dom.value.code == "INVALID_TON_PROOF"
    assert redis_client.get(f"{prefix}{ch.nonce}") is not None

    # 2. request.chain_id != account_chain_id
    mismatch_cmd = replace(valid_cmd, account_chain_id=-3)
    with pytest.raises(WalletLinkingError) as exc_chain:
        service.verify_and_link_wallet(db, actor_user=user, command=mismatch_cmd, now_utc=now_dt)
    assert exc_chain.value.code == "CHAIN_CONTEXT_MISMATCH"
    assert redis_client.get(f"{prefix}{ch.nonce}") is not None

    # 3. Both client chain_ids set to -3 while Redis challenge was -239
    wrong_ctx_cmd = replace(valid_cmd, chain_id=-3, account_chain_id=-3)
    with pytest.raises(WalletLinkingError) as exc_redis_chain:
        service.verify_and_link_wallet(db, actor_user=user, command=wrong_ctx_cmd, now_utc=now_dt)
    assert exc_redis_chain.value.code == "INVALID_TON_PROOF"
    assert redis_client.get(f"{prefix}{ch.nonce}") is not None


def test_duplicate_active_wallet_conflict_and_nonce_not_restored(linking_env) -> None:
    db, service, challenge_svc, redis_client, prefix, create_user = linking_env
    user_a = create_user("OPERATOR")
    user_b = create_user("OPERATOR")
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)

    # User A links wallet
    ch_a = challenge_svc.issue_challenge(user_id=user_a.id, chain="-239", now_utc=now_dt)
    cmd_a, _ = _build_link_command(nonce=ch_a.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))
    service.verify_and_link_wallet(db, actor_user=user_a, command=cmd_a, now_utc=now_dt)

    # User B tries to link the SAME wallet with a valid proof -> 409 WALLET_ALREADY_LINKED
    ch_b = challenge_svc.issue_challenge(user_id=user_b.id, chain="-239", now_utc=now_dt)
    cmd_b, _ = _build_link_command(nonce=ch_b.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))
    with pytest.raises(WalletLinkingError) as exc_dup:
        service.verify_and_link_wallet(db, actor_user=user_b, command=cmd_b, now_utc=now_dt)
    assert exc_dup.value.code == "WALLET_ALREADY_LINKED"
    assert exc_dup.value.status_code == 409
    assert str(user_a.id) not in str(exc_dup.value)

    # Nonce of User B was consumed and MUST NOT be restored after DB failure
    assert redis_client.get(f"{prefix}{ch_b.nonce}") is None
    with pytest.raises(WalletLinkingError) as exc_replay:
        service.verify_and_link_wallet(db, actor_user=user_b, command=cmd_b, now_utc=now_dt)
    assert exc_replay.value.code == "CHALLENGE_NOT_FOUND"


def test_unlink_ownership_isolation_and_relink_after_unlink(linking_env) -> None:
    db, service, challenge_svc, _, _, create_user = linking_env
    user_a = create_user("OPERATOR")
    user_b = create_user("OPERATOR")
    analyst = create_user("ANALYST")
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)

    # Analyst forbidden
    ch_an = challenge_svc.issue_challenge(user_id=analyst.id, chain="-239", now_utc=now_dt)
    cmd_an, _ = _build_link_command(nonce=ch_an.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))
    with pytest.raises(WalletLinkingError) as exc_an:
        service.verify_and_link_wallet(db, actor_user=analyst, command=cmd_an, now_utc=now_dt)
    assert exc_an.value.status_code == 403

    # User A links
    ch_a = challenge_svc.issue_challenge(user_id=user_a.id, chain="-239", now_utc=now_dt)
    cmd_a, canonical = _build_link_command(nonce=ch_a.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))
    wallet_a = service.verify_and_link_wallet(db, actor_user=user_a, command=cmd_a, now_utc=now_dt)

    # User B cannot unlink User A's wallet -> 404 + UNAUTHORIZED_WALLET_ACCESS audit
    with pytest.raises(WalletLinkingError) as exc_idor:
        service.unlink_wallet(db, actor_user=user_b, wallet_id=wallet_a.id, now_utc=now_dt)
    assert exc_idor.value.status_code == 404
    unauth_log = db.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.actor_user_id == user_b.id,
            SecurityAuditLog.action == "UNAUTHORIZED_WALLET_ACCESS",
        )
    )
    assert unauth_log is not None

    # User A unlinks cleanly
    unlinked = service.unlink_wallet(db, actor_user=user_a, wallet_id=wallet_a.id, now_utc=now_dt)
    assert unlinked.is_active is False
    assert unlinked.unlinked_at is not None
    assert service.list_wallets(db, actor_user=user_a) == []

    # User B can now link the same wallet with a fresh challenge
    ch_b = challenge_svc.issue_challenge(user_id=user_b.id, chain="-239", now_utc=now_dt)
    cmd_b, _ = _build_link_command(nonce=ch_b.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))
    wallet_b = service.verify_and_link_wallet(db, actor_user=user_b, command=cmd_b, now_utc=now_dt)
    assert wallet_b.public_address == canonical
    assert wallet_b.is_active is True


def test_audit_failure_rolls_back_wallet_insert_and_operational_error_returns_503(linking_env) -> None:
    db, service, challenge_svc, redis_client, prefix, create_user = linking_env
    user = create_user("OPERATOR")
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)

    # 1. AuditService fails during TON_WALLET_LINKED -> wallet insert MUST roll back
    ch1 = challenge_svc.issue_challenge(user_id=user.id, chain="-239", now_utc=now_dt)
    cmd1, _ = _build_link_command(nonce=ch1.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))
    with patch("app.modules.wallets.linking_service.AuditService.log_event") as mock_log:
        mock_log.side_effect = [RuntimeError("audit write failed"), None]
        with pytest.raises(WalletLinkingError) as exc_audit:
            service.verify_and_link_wallet(db, actor_user=user, command=cmd1, now_utc=now_dt)
    assert exc_audit.value.status_code == 500
    assert service.list_wallets(db, actor_user=user, include_inactive=True) == []
    assert redis_client.get(f"{prefix}{ch1.nonce}") is None

    # 2. OperationalError on commit -> 503 DATABASE_UNAVAILABLE
    ch2 = challenge_svc.issue_challenge(user_id=user.id, chain="-239", now_utc=now_dt)
    cmd2, _ = _build_link_command(nonce=ch2.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))
    with patch.object(db, "commit", side_effect=OperationalError("stmt", {}, Exception("db down"))):
        with pytest.raises(WalletLinkingError) as exc_db:
            service.verify_and_link_wallet(db, actor_user=user, command=cmd2, now_utc=now_dt)
    assert exc_db.value.code == "DATABASE_UNAVAILABLE"
    assert exc_db.value.status_code == 503


def test_concurrent_linking_same_wallet_different_challenges_allows_one_winner(linking_env) -> None:
    _, _, challenge_svc, _, _, create_user = linking_env
    user_a = create_user("OPERATOR")
    user_b = create_user("OPERATOR")
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)

    ch_a = challenge_svc.issue_challenge(user_id=user_a.id, chain="-239", now_utc=now_dt)
    cmd_a, canonical = _build_link_command(nonce=ch_a.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))
    ch_b = challenge_svc.issue_challenge(user_id=user_b.id, chain="-239", now_utc=now_dt)
    cmd_b, _ = _build_link_command(nonce=ch_b.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))

    settings = Settings(
        jwt_secret_key="test-secret-for-linking-service-min-32-chars",
        tonconnect_expected_domain="staging.mrkt.local",
    )

    def _run(user: User, cmd: LinkWalletCommand):
        local_db = SessionLocal()
        try:
            svc = TonWalletLinkingService(challenge_service=challenge_svc, settings=settings)
            dto = svc.verify_and_link_wallet(
                local_db,
                actor_user=user,
                command=cmd,
                now_utc=now_dt + timedelta(seconds=2),
            )
            return ("OK", dto.id)
        except WalletLinkingError as exc:
            return ("ERR", exc.code)
        finally:
            local_db.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_run, user_a, cmd_a)
        f2 = pool.submit(_run, user_b, cmd_b)
        results = [f1.result(), f2.result()]

    oks = [r for r in results if r[0] == "OK"]
    errs = [r for r in results if r[0] == "ERR"]
    assert len(oks) == 1
    assert len(errs) == 1
    assert errs[0][1] == "WALLET_ALREADY_LINKED"

    check_db = SessionLocal()
    try:
        active = check_db.scalars(
            select(LinkedTonWallet).where(
                LinkedTonWallet.public_address == canonical,
                LinkedTonWallet.is_active.is_(True),
            )
        ).all()
        assert len(active) == 1
    finally:
        check_db.close()


def test_viewer_and_inactive_user_rejected(linking_env) -> None:
    db, service, challenge_svc, _, _, create_user = linking_env
    viewer = create_user("VIEWER")
    inactive = create_user("OPERATOR", is_active=False)
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)

    # VIEWER -> 403 on list and verify
    with pytest.raises(WalletLinkingError) as exc_v_list:
        service.list_wallets(db, actor_user=viewer)
    assert exc_v_list.value.status_code == 403

    ch_v = challenge_svc.issue_challenge(user_id=viewer.id, chain="-239", now_utc=now_dt)
    cmd_v, _ = _build_link_command(nonce=ch_v.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))
    with pytest.raises(WalletLinkingError) as exc_v_link:
        service.verify_and_link_wallet(db, actor_user=viewer, command=cmd_v, now_utc=now_dt)
    assert exc_v_link.value.status_code == 403

    # Inactive user -> 401
    with pytest.raises(WalletLinkingError) as exc_inact:
        service.list_wallets(db, actor_user=inactive)
    assert exc_inact.value.status_code == 401


def test_admin_cross_user_list_and_unlink_with_audit(linking_env) -> None:
    db, service, challenge_svc, _, _, create_user = linking_env
    admin = create_user("ADMIN")
    owner = create_user("OPERATOR")
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)

    ch = challenge_svc.issue_challenge(user_id=owner.id, chain="-239", now_utc=now_dt)
    cmd, _ = _build_link_command(nonce=ch.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))
    linked = service.verify_and_link_wallet(db, actor_user=owner, command=cmd, now_utc=now_dt)

    # Owner listing own wallets must NOT create ADMIN_WALLET_LIST audit
    own_list = service.list_wallets(db, actor_user=owner)
    assert len(own_list) == 1
    own_audit = db.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.actor_user_id == owner.id,
            SecurityAuditLog.action == "ADMIN_WALLET_LIST",
        )
    )
    assert own_audit is None

    # ADMIN listing owner's wallets creates ADMIN_WALLET_LIST audit without sensitive fields
    admin_list = service.list_wallets(db, actor_user=admin, target_user_id=owner.id, ip_address="127.0.0.1")
    assert len(admin_list) == 1
    admin_audit = db.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.actor_user_id == admin.id,
            SecurityAuditLog.action == "ADMIN_WALLET_LIST",
            SecurityAuditLog.target_id == str(owner.id),
        )
    )
    assert admin_audit is not None
    assert ch.nonce not in admin_audit.details_json

    # If AuditService fails on ADMIN cross-user list, list_wallets must fail (500)
    with patch("app.modules.wallets.linking_service.AuditService.log_event", side_effect=RuntimeError("audit fail")):
        with pytest.raises(WalletLinkingError) as exc_audit:
            service.list_wallets(db, actor_user=admin, target_user_id=owner.id)
        assert exc_audit.value.status_code == 500

    # ADMIN unlinking owner's wallet succeeds + logs TON_WALLET_UNLINKED
    unlinked = service.unlink_wallet(db, actor_user=admin, wallet_id=linked.id, now_utc=now_dt)
    assert unlinked.is_active is False
    unlink_audit = db.scalar(
        select(SecurityAuditLog).where(
            SecurityAuditLog.actor_user_id == admin.id,
            SecurityAuditLog.action == "TON_WALLET_UNLINKED",
            SecurityAuditLog.target_id == str(linked.id),
        )
    )
    assert unlink_audit is not None


def test_unlink_audit_failure_rolls_back_in_postgresql(linking_env) -> None:
    db, service, challenge_svc, _, _, create_user = linking_env
    user = create_user("OPERATOR")
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)

    ch = challenge_svc.issue_challenge(user_id=user.id, chain="-239", now_utc=now_dt)
    cmd, _ = _build_link_command(nonce=ch.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))
    linked = service.verify_and_link_wallet(db, actor_user=user, command=cmd, now_utc=now_dt)

    with patch("app.modules.wallets.linking_service.AuditService.log_event", side_effect=RuntimeError("audit down")):
        with pytest.raises(WalletLinkingError) as exc_unlink:
            service.unlink_wallet(db, actor_user=user, wallet_id=linked.id, now_utc=now_dt)
        assert exc_unlink.value.status_code == 500

    # Verify in a fresh SessionLocal that PostgreSQL rolled back is_active & unlinked_at
    check_db = SessionLocal()
    try:
        persisted = check_db.scalar(select(LinkedTonWallet).where(LinkedTonWallet.id == linked.id))
        assert persisted is not None
        assert persisted.is_active is True
        assert persisted.unlinked_at is None
    finally:
        check_db.close()


def test_concurrent_verify_and_link_same_nonce_allows_one_winner(linking_env) -> None:
    _, _, challenge_svc, _, _, create_user = linking_env
    user = create_user("OPERATOR")
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)

    ch = challenge_svc.issue_challenge(user_id=user.id, chain="-239", now_utc=now_dt)
    cmd, canonical = _build_link_command(nonce=ch.nonce, signing_key=sk, timestamp=int(now_dt.timestamp()))
    settings = Settings(
        jwt_secret_key="test-secret-for-linking-service-min-32-chars",
        tonconnect_expected_domain="staging.mrkt.local",
    )

    def _attempt():
        local_db = SessionLocal()
        try:
            svc = TonWalletLinkingService(challenge_service=challenge_svc, settings=settings)
            dto = svc.verify_and_link_wallet(
                local_db,
                actor_user=user,
                command=cmd,
                now_utc=now_dt + timedelta(seconds=2),
            )
            return ("OK", dto.id)
        except WalletLinkingError as exc:
            return ("ERR", exc.code)
        finally:
            local_db.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_attempt)
        f2 = pool.submit(_attempt)
        results = [f1.result(), f2.result()]

    oks = [r for r in results if r[0] == "OK"]
    errs = [r for r in results if r[0] == "ERR"]
    assert len(oks) == 1
    assert len(errs) == 1
    assert errs[0][1] == "CHALLENGE_NOT_FOUND"

    check_db = SessionLocal()
    try:
        rows = check_db.scalars(
            select(LinkedTonWallet).where(
                LinkedTonWallet.user_id == user.id,
                LinkedTonWallet.public_address == canonical,
            )
        ).all()
        assert len(rows) == 1
    finally:
        check_db.close()


def test_production_requires_non_local_tonconnect_expected_domain() -> None:
    from app.modules.wallets.linking_service import _require_expected_domain

    with pytest.raises(WalletLinkingError):
        _require_expected_domain(Settings(app_env="production", tonconnect_expected_domain=None))
    with pytest.raises(WalletLinkingError):
        _require_expected_domain(
            Settings(app_env="production", tonconnect_expected_domain="staging.mrkt.local")
        )
    with pytest.raises(WalletLinkingError):
        _require_expected_domain(
            Settings(app_env="production", tonconnect_expected_domain="localhost")
        )

    assert (
        _require_expected_domain(
            Settings(app_env="production", tonconnect_expected_domain="app.mrkt-prod.example")
        )
        == "app.mrkt-prod.example"
    )
