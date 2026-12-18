"""Unit and negative-path tests for TON Connect Proof Verification Core (P8-T1.2).

NOTE: These are synthetic unit tests built with pytoniq-core + PyNaCl to verify
protocol limits, message construction, digest hashing, Ed25519 verification,
StateInit address derivation, data-cell bit offsets, and fail-closed rejection.
Official third-party captured Test Vectors for wallet_v3r2 / v4r2 / v5r1
(with real compiled bytecode BOCs) are NOT bundled here and remain pending.
"""

import base64
from dataclasses import replace
from datetime import datetime, timezone
import struct
from unittest.mock import patch

from nacl.signing import SigningKey
import pytest
from pytoniq_core import Address, Cell, StateInit, begin_cell

from app.modules.wallets.ton_proof import (
    APPROVED_CODE_HASHES,
    ApprovedWalletVersion,
    TonProofInput,
    TonProofUnsupportedContractError,
    TonProofValidationError,
    TonProofVerificationError,
    TonProofVerifier,
)
from app.modules.wallets.ton_proof.contracts import extract_public_key_from_data
from app.modules.wallets.ton_proof.verifier import (
    build_ton_proof_message,
    compute_ton_proof_digest,
)


def _make_wallet_state_and_proof(
    *,
    version: ApprovedWalletVersion,
    signing_key: SigningKey,
    domain: str = "app.mrkt.local",
    payload: str = "nonce_test_123456",
    timestamp: int = 1766000000,
    workchain: int = 0,
    chain: str = "-239",
) -> tuple[TonProofInput, Cell]:
    pubkey_bytes = bytes(signing_key.verify_key)

    # Dummy code cell tagged by version (used with patched APPROVED_CODE_HASHES in unit tests)
    code_cell = begin_cell().store_uint(0xCAFE, 16).store_string(version.value).end_cell()

    if version in (ApprovedWalletVersion.WALLET_V3R2, ApprovedWalletVersion.WALLET_V4R2):
        data_cell = (
            begin_cell()
            .store_uint(0, 32)  # seqno
            .store_uint(698983191, 32)  # subwallet_id
            .store_bytes(pubkey_bytes)
            .end_cell()
        )
    else:
        data_cell = (
            begin_cell()
            .store_uint(1, 1)  # is_signature_allowed
            .store_uint(0, 32)  # seqno
            .store_uint(2147483409, 32)  # wallet_id
            .store_bytes(pubkey_bytes)
            .end_cell()
        )

    state_init = StateInit(code=code_cell, data=data_cell)
    state_cell = state_init.serialize()
    state_init_b64 = base64.b64encode(state_cell.to_boc()).decode("ascii")
    address = Address((workchain, state_cell.hash))

    domain_bytes = domain.encode("utf-8")
    payload_bytes = payload.encode("utf-8")
    msg = build_ton_proof_message(
        workchain=workchain,
        address_hash=address.hash_part,
        domain_bytes=domain_bytes,
        timestamp=timestamp,
        payload_bytes=payload_bytes,
    )
    digest = compute_ton_proof_digest(msg)
    sig_b64 = base64.b64encode(signing_key.sign(digest).signature).decode("ascii")

    proof_input = TonProofInput(
        address=address.to_str(is_user_friendly=False),
        chain=chain,
        domain_value=domain,
        domain_length_bytes=len(domain_bytes),
        timestamp=timestamp,
        payload=payload,
        signature_b64=sig_b64,
        state_init_b64=state_init_b64,
        account_public_key_hex=pubkey_bytes.hex(),
    )
    return proof_input, code_cell


@pytest.mark.parametrize(
    "version",
    [
        ApprovedWalletVersion.WALLET_V3R2,
        ApprovedWalletVersion.WALLET_V4R2,
        ApprovedWalletVersion.WALLET_V5R1,
    ],
)
def test_synthetic_valid_proof_for_approved_data_layouts(version: ApprovedWalletVersion) -> None:
    sk = SigningKey.generate()
    now_ts = 1766000000
    proof_input, code_cell = _make_wallet_state_and_proof(
        version=version,
        signing_key=sk,
        timestamp=now_ts,
    )
    verifier = TonProofVerifier()
    patched_hashes = {code_cell.hash.hex().lower(): version}
    with patch.dict(
        "app.modules.wallets.ton_proof.contracts.APPROVED_CODE_HASHES",
        patched_hashes,
        clear=True,
    ):
        result = verifier.verify(
            proof_input,
            expected_domain="app.mrkt.local",
            expected_payload="nonce_test_123456",
            now_utc=datetime.fromtimestamp(now_ts + 5, tz=timezone.utc),
        )
    assert result.wallet_version == version
    assert result.public_key_hex == bytes(sk.verify_key).hex()
    assert result.chain == "-239"


def test_data_cell_offset_extraction_v3_v4_v5() -> None:
    sk = SigningKey.generate()
    pk = bytes(sk.verify_key)

    v3_data = begin_cell().store_uint(1, 32).store_uint(2, 32).store_bytes(pk).end_cell()
    v5_data = begin_cell().store_uint(1, 1).store_uint(1, 32).store_uint(2, 32).store_bytes(pk).end_cell()

    assert extract_public_key_from_data(ApprovedWalletVersion.WALLET_V3R2, v3_data) == pk
    assert extract_public_key_from_data(ApprovedWalletVersion.WALLET_V4R2, v3_data) == pk
    assert extract_public_key_from_data(ApprovedWalletVersion.WALLET_V5R1, v5_data) == pk


def test_unknown_code_hash_and_unsupported_wallet_rejected_fail_closed() -> None:
    sk = SigningKey.generate()
    proof_input, _ = _make_wallet_state_and_proof(
        version=ApprovedWalletVersion.WALLET_V4R2,
        signing_key=sk,
    )
    verifier = TonProofVerifier()
    # Using real APPROVED_CODE_HASHES, synthetic code cell is unknown -> fail closed
    with pytest.raises(TonProofUnsupportedContractError):
        verifier.verify(
            proof_input,
            expected_domain="app.mrkt.local",
            expected_payload="nonce_test_123456",
            now_utc=datetime.fromtimestamp(1766000005, tz=timezone.utc),
        )


def test_forged_signature_rejected() -> None:
    sk = SigningKey.generate()
    proof_input, code_cell = _make_wallet_state_and_proof(
        version=ApprovedWalletVersion.WALLET_V4R2,
        signing_key=sk,
    )
    bad_sig = base64.b64encode(b"\x01" * 64).decode("ascii")
    forged = replace(proof_input, signature_b64=bad_sig)
    verifier = TonProofVerifier()
    with patch.dict(
        "app.modules.wallets.ton_proof.contracts.APPROVED_CODE_HASHES",
        {code_cell.hash.hex().lower(): ApprovedWalletVersion.WALLET_V4R2},
        clear=True,
    ):
        with pytest.raises(TonProofVerificationError):
            verifier.verify(
                forged,
                expected_domain="app.mrkt.local",
                expected_payload="nonce_test_123456",
                now_utc=datetime.fromtimestamp(1766000005, tz=timezone.utc),
            )


def test_wrong_domain_and_protocol_limits_rejected() -> None:
    sk = SigningKey.generate()
    proof_input, _ = _make_wallet_state_and_proof(
        version=ApprovedWalletVersion.WALLET_V4R2,
        signing_key=sk,
    )
    verifier = TonProofVerifier()

    # Wrong domain
    with pytest.raises(TonProofValidationError):
        verifier.verify(
            proof_input,
            expected_domain="evil.example.com",
            expected_payload="nonce_test_123456",
            now_utc=datetime.fromtimestamp(1766000005, tz=timezone.utc),
        )

    # Domain missing dot
    no_dot = replace(proof_input, domain_value="localhost", domain_length_bytes=9)
    with pytest.raises(TonProofValidationError):
        verifier.verify(
            no_dot,
            expected_domain="localhost",
            expected_payload="nonce_test_123456",
            now_utc=datetime.fromtimestamp(1766000005, tz=timezone.utc),
        )

    # Domain > 128 bytes (126 + 3 = 129 bytes)
    long_domain = "a" * 126 + ".io"
    over_domain = replace(
        proof_input, domain_value=long_domain, domain_length_bytes=len(long_domain)
    )
    with pytest.raises(TonProofValidationError):
        verifier.verify(
            over_domain,
            expected_domain=long_domain,
            expected_payload="nonce_test_123456",
            now_utc=datetime.fromtimestamp(1766000005, tz=timezone.utc),
        )

    # Combined domain + payload > 222 bytes (120 + 110 = 230 > 222)
    d120 = "a" * 116 + ".com"
    p110 = "b" * 110
    combined_over = replace(
        proof_input, domain_value=d120, domain_length_bytes=120, payload=p110
    )
    with pytest.raises(TonProofValidationError):
        verifier.verify(
            combined_over,
            expected_domain=d120,
            expected_payload=p110,
            now_utc=datetime.fromtimestamp(1766000005, tz=timezone.utc),
        )


def test_expired_and_future_timestamp_rejected() -> None:
    sk = SigningKey.generate()
    proof_input, _ = _make_wallet_state_and_proof(
        version=ApprovedWalletVersion.WALLET_V4R2,
        signing_key=sk,
        timestamp=1766000000,
    )
    verifier = TonProofVerifier()
    with pytest.raises(TonProofValidationError):
        verifier.verify(
            proof_input,
            expected_domain="app.mrkt.local",
            expected_payload="nonce_test_123456",
            now_utc=datetime.fromtimestamp(1766000400, tz=timezone.utc),  # expired (>300s)
        )
    with pytest.raises(TonProofValidationError):
        verifier.verify(
            proof_input,
            expected_domain="app.mrkt.local",
            expected_payload="nonce_test_123456",
            now_utc=datetime.fromtimestamp(1765999900, tz=timezone.utc),  # future (>30s skew)
        )


def test_payload_mismatch_rejected() -> None:
    sk = SigningKey.generate()
    proof_input, _ = _make_wallet_state_and_proof(
        version=ApprovedWalletVersion.WALLET_V4R2,
        signing_key=sk,
    )
    verifier = TonProofVerifier()
    with pytest.raises(TonProofValidationError):
        verifier.verify(
            proof_input,
            expected_domain="app.mrkt.local",
            expected_payload="different_nonce",
            now_utc=datetime.fromtimestamp(1766000005, tz=timezone.utc),
        )


def test_address_mismatch_with_state_init_rejected() -> None:
    sk = SigningKey.generate()
    proof_input, _ = _make_wallet_state_and_proof(
        version=ApprovedWalletVersion.WALLET_V4R2,
        signing_key=sk,
    )
    wrong_addr = Address((0, b"\x99" * 32)).to_str(is_user_friendly=False)
    mismatched = replace(proof_input, address=wrong_addr)
    verifier = TonProofVerifier()
    with pytest.raises(TonProofVerificationError):
        verifier.verify(
            mismatched,
            expected_domain="app.mrkt.local",
            expected_payload="nonce_test_123456",
            now_utc=datetime.fromtimestamp(1766000005, tz=timezone.utc),
        )


def test_public_key_mismatch_rejected() -> None:
    sk = SigningKey.generate()
    proof_input, code_cell = _make_wallet_state_and_proof(
        version=ApprovedWalletVersion.WALLET_V4R2,
        signing_key=sk,
    )
    mismatched = replace(proof_input, account_public_key_hex="aa" * 32)
    verifier = TonProofVerifier()
    with patch.dict(
        "app.modules.wallets.ton_proof.contracts.APPROVED_CODE_HASHES",
        {code_cell.hash.hex().lower(): ApprovedWalletVersion.WALLET_V4R2},
        clear=True,
    ):
        with pytest.raises(TonProofVerificationError):
            verifier.verify(
                mismatched,
                expected_domain="app.mrkt.local",
                expected_payload="nonce_test_123456",
                now_utc=datetime.fromtimestamp(1766000005, tz=timezone.utc),
            )


def test_malformed_boc_and_malformed_signature_rejected() -> None:
    sk = SigningKey.generate()
    proof_input, _ = _make_wallet_state_and_proof(
        version=ApprovedWalletVersion.WALLET_V4R2,
        signing_key=sk,
    )
    verifier = TonProofVerifier()

    # Malformed Base64 signature
    bad_b64 = replace(proof_input, signature_b64="!!!not-base64!!!")
    with pytest.raises(TonProofValidationError):
        verifier.verify(
            bad_b64,
            expected_domain="app.mrkt.local",
            expected_payload="nonce_test_123456",
            now_utc=datetime.fromtimestamp(1766000005, tz=timezone.utc),
        )

    # Wrong Ed25519 signature length (32 bytes instead of 64)
    short_sig = replace(
        proof_input, signature_b64=base64.b64encode(b"\x02" * 32).decode("ascii")
    )
    with pytest.raises(TonProofValidationError):
        verifier.verify(
            short_sig,
            expected_domain="app.mrkt.local",
            expected_payload="nonce_test_123456",
            now_utc=datetime.fromtimestamp(1766000005, tz=timezone.utc),
        )

    # Malformed BOC
    bad_boc = replace(
        proof_input, state_init_b64=base64.b64encode(b"not-a-boc").decode("ascii")
    )
    with pytest.raises(TonProofValidationError):
        verifier.verify(
            bad_boc,
            expected_domain="app.mrkt.local",
            expected_payload="nonce_test_123456",
            now_utc=datetime.fromtimestamp(1766000005, tz=timezone.utc),
        )


def test_approved_code_hashes_match_official_spec_constants() -> None:
    assert APPROVED_CODE_HASHES[
        "84dafa449f98a6987789ba232358072bc0f76dc4524002a5d0918b9a75d2d599"
    ] == ApprovedWalletVersion.WALLET_V3R2
    assert APPROVED_CODE_HASHES[
        "feb5ff6820e2ff0d9483e7e0d62c817d846789fb4ae580c878866d959dabd5c0"
    ] == ApprovedWalletVersion.WALLET_V4R2
    assert APPROVED_CODE_HASHES[
        "20834b7b72b112147e1b2fb457b84e74d1a30f04f737d4f62a668e9552d2b72f"
    ] == ApprovedWalletVersion.WALLET_V5R1


from tests.fixtures.ton_wallet_fixtures import (
    WALLET_V3R2_EXPECTED_HASH,
    WALLET_V4R2_EXPECTED_HASH,
    WALLET_V5R1_EXPECTED_HASH,
    load_v3r2_code_cell,
    load_v4r2_code_cell,
    load_v5r1_code_cell,
)


@pytest.mark.parametrize(
    ("version", "loader", "expected_hash"),
    [
        (ApprovedWalletVersion.WALLET_V3R2, load_v3r2_code_cell, WALLET_V3R2_EXPECTED_HASH),
        (ApprovedWalletVersion.WALLET_V4R2, load_v4r2_code_cell, WALLET_V4R2_EXPECTED_HASH),
        (ApprovedWalletVersion.WALLET_V5R1, load_v5r1_code_cell, WALLET_V5R1_EXPECTED_HASH),
    ],
)
def test_official_compiled_wallet_code_boc_end_to_end(
    version: ApprovedWalletVersion,
    loader,
    expected_hash: str,
) -> None:
    """End-to-end TON Proof verification using real official compiled code BOCs (no mocking)."""
    code_cell = loader()
    assert code_cell.hash.hex().lower() == expected_hash

    sk = SigningKey.generate()
    pubkey_bytes = bytes(sk.verify_key)
    workchain = 0
    now_ts = 1766000000

    if version == ApprovedWalletVersion.WALLET_V3R2:
        data_cell = begin_cell().store_uint(0, 32).store_uint(698983191, 32).store_bytes(pubkey_bytes).end_cell()
    elif version == ApprovedWalletVersion.WALLET_V4R2:
        data_cell = (
            begin_cell()
            .store_uint(0, 32)
            .store_uint(698983191, 32)
            .store_bytes(pubkey_bytes)
            .store_bit(0)
            .end_cell()
        )
    else:
        data_cell = (
            begin_cell()
            .store_uint(1, 1)
            .store_uint(0, 32)
            .store_uint(2147483409, 32)
            .store_bytes(pubkey_bytes)
            .store_bit(0)
            .end_cell()
        )

    state_init = StateInit(code=code_cell, data=data_cell)
    state_cell = state_init.serialize()
    state_init_b64 = base64.b64encode(state_cell.to_boc()).decode("ascii")
    derived_address = Address((workchain, state_cell.hash))

    domain = "app.mrkt.local"
    payload = "official_boc_nonce_001"
    domain_bytes = domain.encode("utf-8")
    msg = build_ton_proof_message(
        workchain=workchain,
        address_hash=derived_address.hash_part,
        domain_bytes=domain_bytes,
        timestamp=now_ts,
        payload_bytes=payload.encode("utf-8"),
    )
    digest = compute_ton_proof_digest(msg)
    sig_b64 = base64.b64encode(sk.sign(digest).signature).decode("ascii")

    proof_input = TonProofInput(
        address=derived_address.to_str(is_user_friendly=False),
        chain="-239",
        domain_value=domain,
        domain_length_bytes=len(domain_bytes),
        timestamp=now_ts,
        payload=payload,
        signature_b64=sig_b64,
        state_init_b64=state_init_b64,
        account_public_key_hex=pubkey_bytes.hex(),
    )

    result = TonProofVerifier().verify(
        proof_input,
        expected_domain=domain,
        expected_payload=payload,
        now_utc=datetime.fromtimestamp(now_ts + 5, tz=timezone.utc),
    )
    assert result.wallet_version == version
    assert result.canonical_address == derived_address.to_str(is_user_friendly=False)
    assert result.public_key_hex == pubkey_bytes.hex()
