"""Integration, unit, negative, and concurrency tests for P8-T1.3 Challenge & Replay Protection."""

import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import time

from nacl.signing import SigningKey
import pytest
from pytoniq_core import Address, StateInit, begin_cell
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.redis import get_redis_client
from app.modules.wallets.ton_proof import (
    ChallengeErrorCode,
    TonProofChallengeError,
    TonProofChallengeService,
    TonProofInput,
)
from app.modules.wallets.ton_proof.verifier import (
    build_ton_proof_message,
    compute_ton_proof_digest,
)
from tests.fixtures.ton_wallet_fixtures import load_v4r2_code_cell


@pytest.fixture
def redis_test_service():
    """Provide TonProofChallengeService backed by real Redis with isolated test prefix."""
    client = get_redis_client()
    client.ping()
    prefix = "test_ton_proof:nonce:"
    service = TonProofChallengeService(redis_client=client, key_prefix=prefix)
    yield service, client, prefix
    for key in client.scan_iter(f"{prefix}*"):
        client.delete(key)


def _build_real_v4r2_proof(
    *,
    nonce: str,
    signing_key: SigningKey,
    domain: str = "app.mrkt.local",
    timestamp: int | None = None,
    chain: str = "-239",
) -> TonProofInput:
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

    return TonProofInput(
        address=addr.to_str(is_user_friendly=False),
        chain=chain,
        domain_value=domain,
        domain_length_bytes=len(domain_bytes),
        timestamp=ts,
        payload=nonce,
        signature_b64=sig_b64,
        state_init_b64=state_b64,
        account_public_key_hex=pubkey.hex(),
    )


def test_issue_challenge_entropy_ttl_and_user_binding(redis_test_service) -> None:
    service, client, prefix = redis_test_service
    challenge = service.issue_challenge(user_id=42, chain="-239", ttl_seconds=300)

    # 256-bit token_urlsafe(32) produces 43 characters
    assert len(challenge.nonce) >= 43
    assert challenge.user_id == 42
    assert challenge.ttl_seconds == 300

    ttl_in_redis = client.ttl(f"{prefix}{challenge.nonce}")
    assert 290 <= ttl_in_redis <= 300
    assert client.get(f"{prefix}{challenge.nonce}") is not None

    with pytest.raises(ValueError):
        service.issue_challenge(user_id=42, ttl_seconds=301)
    with pytest.raises(ValueError):
        service.issue_challenge(user_id=42, ttl_seconds=0)


def test_verify_and_consume_success_and_replay_rejected(redis_test_service) -> None:
    service, client, prefix = redis_test_service
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)
    challenge = service.issue_challenge(user_id=101, now_utc=now_dt)
    proof = _build_real_v4r2_proof(
        nonce=challenge.nonce,
        signing_key=sk,
        timestamp=int(now_dt.timestamp()),
    )

    result = service.verify_and_consume(
        user_id=101,
        proof_input=proof,
        expected_domain="app.mrkt.local",
        now_utc=now_dt + timedelta(seconds=5),
    )
    assert result.public_key_hex == bytes(sk.verify_key).hex()
    assert client.get(f"{prefix}{challenge.nonce}") is None

    # Replay must fail
    with pytest.raises(TonProofChallengeError) as exc_info:
        service.verify_and_consume(
            user_id=101,
            proof_input=proof,
            expected_domain="app.mrkt.local",
            now_utc=now_dt + timedelta(seconds=6),
        )
    assert exc_info.value.code == ChallengeErrorCode.CHALLENGE_NOT_FOUND


def test_challenge_not_found_and_expired(redis_test_service) -> None:
    service, _, _ = redis_test_service
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)

    # Not found
    missing_proof = _build_real_v4r2_proof(nonce="nonexistent_nonce_xyz", signing_key=sk)
    with pytest.raises(TonProofChallengeError) as exc_missing:
        service.verify_and_consume(
            user_id=1,
            proof_input=missing_proof,
            expected_domain="app.mrkt.local",
            now_utc=now_dt,
        )
    assert exc_missing.value.code == ChallengeErrorCode.CHALLENGE_NOT_FOUND

    # Expired logically (before Redis TTL eviction)
    challenge = service.issue_challenge(user_id=1, ttl_seconds=10, now_utc=now_dt)
    expired_proof = _build_real_v4r2_proof(
        nonce=challenge.nonce,
        signing_key=sk,
        timestamp=int(now_dt.timestamp()),
    )
    with pytest.raises(TonProofChallengeError) as exc_exp:
        service.verify_and_consume(
            user_id=1,
            proof_input=expired_proof,
            expected_domain="app.mrkt.local",
            now_utc=now_dt + timedelta(seconds=20),
        )
    assert exc_exp.value.code == ChallengeErrorCode.CHALLENGE_EXPIRED

    # Expired physically in Redis TTL=1s
    short_challenge = service.issue_challenge(user_id=1, ttl_seconds=1)
    time.sleep(1.2)
    ttl_proof = _build_real_v4r2_proof(nonce=short_challenge.nonce, signing_key=sk)
    with pytest.raises(TonProofChallengeError) as exc_ttl:
        service.verify_and_consume(
            user_id=1,
            proof_input=ttl_proof,
            expected_domain="app.mrkt.local",
        )
    assert exc_ttl.value.code == ChallengeErrorCode.CHALLENGE_NOT_FOUND


def test_user_mismatch_does_not_delete_original_challenge(redis_test_service) -> None:
    service, client, prefix = redis_test_service
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)
    challenge = service.issue_challenge(user_id=10, now_utc=now_dt)
    proof = _build_real_v4r2_proof(
        nonce=challenge.nonce,
        signing_key=sk,
        timestamp=int(now_dt.timestamp()),
    )

    # Attacker user_id=99 fails and does NOT delete user 10's challenge
    with pytest.raises(TonProofChallengeError) as exc_info:
        service.verify_and_consume(
            user_id=99,
            proof_input=proof,
            expected_domain="app.mrkt.local",
            now_utc=now_dt + timedelta(seconds=2),
        )
    assert exc_info.value.code == ChallengeErrorCode.CHALLENGE_USER_MISMATCH
    assert client.get(f"{prefix}{challenge.nonce}") is not None

    # Legitimate user_id=10 can still verify and consume
    result = service.verify_and_consume(
        user_id=10,
        proof_input=proof,
        expected_domain="app.mrkt.local",
        now_utc=now_dt + timedelta(seconds=3),
    )
    assert result.public_key_hex == bytes(sk.verify_key).hex()


def test_failed_ton_proof_does_not_consume_challenge(redis_test_service) -> None:
    service, client, prefix = redis_test_service
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)
    challenge = service.issue_challenge(user_id=25, now_utc=now_dt)
    valid_proof = _build_real_v4r2_proof(
        nonce=challenge.nonce,
        signing_key=sk,
        timestamp=int(now_dt.timestamp()),
    )

    # Forged signature, wrong domain, invalid timestamp must NOT consume nonce
    bad_cases = [
        (replace(valid_proof, signature_b64=base64.b64encode(b"\x00" * 64).decode("ascii")), "app.mrkt.local", now_dt),
        (valid_proof, "wrong.domain.com", now_dt),
        (replace(valid_proof, timestamp=int((now_dt - timedelta(seconds=500)).timestamp())), "app.mrkt.local", now_dt),
    ]
    for bad_proof, dom, ref_now in bad_cases:
        with pytest.raises(TonProofChallengeError) as exc_info:
            service.verify_and_consume(
                user_id=25,
                proof_input=bad_proof,
                expected_domain=dom,
                now_utc=ref_now,
            )
        assert exc_info.value.code == ChallengeErrorCode.INVALID_TON_PROOF
        assert client.get(f"{prefix}{challenge.nonce}") is not None

    # Payload mismatch (cannot find challenge key)
    wrong_payload = replace(valid_proof, payload="wrong_nonce_payload")
    with pytest.raises(TonProofChallengeError) as exc_payload:
        service.verify_and_consume(
            user_id=25,
            proof_input=wrong_payload,
            expected_domain="app.mrkt.local",
            now_utc=now_dt,
        )
    assert exc_payload.value.code == ChallengeErrorCode.CHALLENGE_NOT_FOUND
    assert client.get(f"{prefix}{challenge.nonce}") is not None

    # Original valid proof still succeeds
    result = service.verify_and_consume(
        user_id=25,
        proof_input=valid_proof,
        expected_domain="app.mrkt.local",
        now_utc=now_dt + timedelta(seconds=5),
    )
    assert result.public_key_hex == bytes(sk.verify_key).hex()


def test_redis_unavailable_fails_closed() -> None:
    class BrokenRedis:
        def set(self, *args, **kwargs):
            raise RedisConnectionError("Redis down")

        def get(self, *args, **kwargs):
            raise RedisConnectionError("Redis down")

    service = TonProofChallengeService(redis_client=BrokenRedis())  # type: ignore[arg-type]
    with pytest.raises(TonProofChallengeError) as exc_issue:
        service.issue_challenge(user_id=1)
    assert exc_issue.value.code == ChallengeErrorCode.REDIS_UNAVAILABLE

    sk = SigningKey.generate()
    proof = _build_real_v4r2_proof(nonce="any_nonce", signing_key=sk)
    with pytest.raises(TonProofChallengeError) as exc_verify:
        service.verify_and_consume(
            user_id=1,
            proof_input=proof,
            expected_domain="app.mrkt.local",
        )
    assert exc_verify.value.code == ChallengeErrorCode.REDIS_UNAVAILABLE


def test_concurrent_verify_allows_exactly_one_consumer(redis_test_service) -> None:
    service, client, prefix = redis_test_service
    sk = SigningKey.generate()
    now_dt = datetime.now(timezone.utc)
    challenge = service.issue_challenge(user_id=777, now_utc=now_dt)
    proof = _build_real_v4r2_proof(
        nonce=challenge.nonce,
        signing_key=sk,
        timestamp=int(now_dt.timestamp()),
    )

    def _attempt():
        try:
            res = service.verify_and_consume(
                user_id=777,
                proof_input=proof,
                expected_domain="app.mrkt.local",
                now_utc=now_dt + timedelta(seconds=2),
            )
            return ("OK", res.public_key_hex)
        except TonProofChallengeError as exc:
            return ("ERR", exc.code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_attempt)
        f2 = pool.submit(_attempt)
        outcomes = [f1.result(), f2.result()]

    successes = [o for o in outcomes if o[0] == "OK"]
    failures = [o for o in outcomes if o[0] == "ERR"]

    assert len(successes) == 1
    assert len(failures) == 1
    assert failures[0][1] in {
        ChallengeErrorCode.CHALLENGE_ALREADY_CONSUMED,
        ChallengeErrorCode.CHALLENGE_NOT_FOUND,
    }
    assert client.get(f"{prefix}{challenge.nonce}") is None
