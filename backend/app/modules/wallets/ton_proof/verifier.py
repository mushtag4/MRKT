"""TON Connect Proof Verification Core (ton-proof-item-v2, fail-closed)."""

import base64
import binascii
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import hmac
import struct

from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey
from pytoniq_core import Address, Cell, StateInit

from app.modules.wallets.ton_proof.contracts import (
    ApprovedWalletVersion,
    extract_public_key_from_data,
    identify_wallet_contract,
)
from app.modules.wallets.ton_proof.exceptions import (
    TonProofUnsupportedContractError,
    TonProofValidationError,
    TonProofVerificationError,
)

MAX_DOMAIN_BYTES = 128
MAX_PAYLOAD_BYTES = 128
MAX_COMBINED_DOMAIN_PAYLOAD_BYTES = 222
ED25519_SIGNATURE_BYTES = 64
ED25519_PUBLIC_KEY_BYTES = 32
DEFAULT_ALLOWED_CHAINS: frozenset[str] = frozenset({"-239", "-3"})


@dataclass(frozen=True, slots=True)
class TonProofInput:
    """Input payload required for TON Connect Proof verification."""

    address: str
    chain: str
    domain_value: str
    domain_length_bytes: int
    timestamp: int
    payload: str
    signature_b64: str
    state_init_b64: str
    account_public_key_hex: str | None = None


@dataclass(frozen=True, slots=True)
class TonProofVerifiedResult:
    """Verified wallet identity output (never contains private keys or raw signatures)."""

    canonical_address: str
    workchain: int
    address_hash_hex: str
    chain: str
    wallet_version: ApprovedWalletVersion
    public_key_hex: str
    verified_at: datetime


def parse_wallet_address(raw_or_friendly: str) -> tuple[int, bytes, str]:
    """Parse a TON address into (workchain, 32-byte hash_part, canonical_raw)."""
    if not raw_or_friendly or not raw_or_friendly.strip():
        raise TonProofValidationError("Wallet address must be non-empty.")
    try:
        addr = Address(raw_or_friendly.strip())
    except Exception as exc:
        raise TonProofValidationError("Invalid TON wallet address format.") from exc
    if not isinstance(addr.hash_part, bytes) or len(addr.hash_part) != 32:
        raise TonProofValidationError("Invalid TON address hash length.")
    canonical = f"{addr.wc}:{addr.hash_part.hex()}"
    return addr.wc, addr.hash_part, canonical


def validate_network(
    chain: str,
    allowed_chains: frozenset[str] = DEFAULT_ALLOWED_CHAINS,
) -> str:
    """Validate that the TON network/chain identifier is explicitly allowed."""
    normalized = chain.strip() if isinstance(chain, str) else ""
    if normalized not in allowed_chains:
        raise TonProofValidationError("Unsupported or disallowed TON network chain.")
    return normalized


def validate_domain(
    domain_value: str,
    domain_length_bytes: int,
    expected_domain: str,
) -> bytes:
    """Validate dApp domain per TON Connect limits and expected host."""
    if not isinstance(domain_value, str) or not domain_value:
        raise TonProofValidationError("Domain value must be non-empty.")
    domain_bytes = domain_value.encode("utf-8")
    if len(domain_bytes) > MAX_DOMAIN_BYTES:
        raise TonProofValidationError("Domain exceeds 128 UTF-8 bytes limit.")
    if domain_length_bytes != len(domain_bytes):
        raise TonProofValidationError("Domain lengthBytes does not match UTF-8 byte length.")
    if "." not in domain_value:
        raise TonProofValidationError("Invalid dApp domain format (missing dot).")
    if not hmac.compare_digest(domain_value, expected_domain):
        raise TonProofValidationError("Proof domain does not match expected application domain.")
    return domain_bytes


def validate_payload(
    payload: str,
    expected_payload: str,
    domain_bytes_len: int,
) -> bytes:
    """Validate proof payload/nonce limits and exact match."""
    if not isinstance(payload, str) or not payload:
        raise TonProofValidationError("Proof payload must be non-empty.")
    payload_bytes = payload.encode("utf-8")
    if len(payload_bytes) > MAX_PAYLOAD_BYTES:
        raise TonProofValidationError("Payload exceeds 128 UTF-8 bytes limit.")
    if domain_bytes_len + len(payload_bytes) > MAX_COMBINED_DOMAIN_PAYLOAD_BYTES:
        raise TonProofValidationError(
            "Combined domain and payload exceeds 222 UTF-8 bytes limit."
        )
    if not hmac.compare_digest(payload, expected_payload):
        raise TonProofValidationError("Proof payload does not match issued challenge.")
    return payload_bytes


def validate_timestamp(
    timestamp: int,
    now_utc: datetime | None = None,
    max_age_seconds: int = 300,
    max_future_skew_seconds: int = 30,
) -> datetime:
    """Validate proof timestamp freshness window."""
    if isinstance(timestamp, bool) or not isinstance(timestamp, int) or timestamp <= 0:
        raise TonProofValidationError("Invalid proof timestamp.")
    ref = now_utc or datetime.now(timezone.utc)
    now_ts = int(ref.timestamp())
    if timestamp < now_ts - max_age_seconds:
        raise TonProofValidationError("TON Proof timestamp has expired.")
    if timestamp > now_ts + max_future_skew_seconds:
        raise TonProofValidationError("TON Proof timestamp is too far in the future.")
    return ref


def decode_ed25519_signature(signature_b64: str) -> bytes:
    """Strictly decode Base64 signature and enforce 64-byte Ed25519 length."""
    if not isinstance(signature_b64, str) or not signature_b64.strip():
        raise TonProofValidationError("Signature must be a non-empty Base64 string.")
    try:
        raw = base64.b64decode(signature_b64.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise TonProofValidationError("Malformed Base64 signature encoding.") from exc
    if len(raw) != ED25519_SIGNATURE_BYTES:
        raise TonProofValidationError("Decoded Ed25519 signature must be exactly 64 bytes.")
    return raw


def parse_and_validate_state_init(
    state_init_b64: str,
    expected_workchain: int,
    expected_hash_part: bytes,
) -> tuple[ApprovedWalletVersion, bytes]:
    """Parse StateInit BOC, verify contractAddress derivation, and extract public key."""
    if not isinstance(state_init_b64, str) or not state_init_b64.strip():
        raise TonProofUnsupportedContractError("walletStateInit is required.")
    try:
        boc_bytes = base64.b64decode(state_init_b64.strip(), validate=True)
        root_cell = Cell.one_from_boc(boc_bytes)
        state_init = StateInit.deserialize(root_cell.begin_parse())
    except Exception as exc:
        raise TonProofValidationError("Malformed walletStateInit BOC.") from exc

    # contractAddress(workchain, stateInit) -> root cell hash in the target workchain
    derived_hash = root_cell.hash
    if derived_hash != expected_hash_part:
        raise TonProofVerificationError(
            "Derived contractAddress(workchain, stateInit) does not match claimed address."
        )
    _ = expected_workchain  # workchain is bound into the signed canonical message

    version = identify_wallet_contract(state_init.code)
    public_key = extract_public_key_from_data(version, state_init.data)
    if len(public_key) != ED25519_PUBLIC_KEY_BYTES:
        raise TonProofVerificationError("Extracted public key length is invalid.")
    return version, public_key


def build_ton_proof_message(
    workchain: int,
    address_hash: bytes,
    domain_bytes: bytes,
    timestamp: int,
    payload_bytes: bytes,
) -> bytes:
    """Construct canonical ton-proof-item-v2 binary message."""
    return (
        b"ton-proof-item-v2/"
        + struct.pack(">i", workchain)
        + address_hash
        + struct.pack("<I", len(domain_bytes))
        + domain_bytes
        + struct.pack("<Q", timestamp)
        + payload_bytes
    )


def compute_ton_proof_digest(message: bytes) -> bytes:
    """Compute final SHA-256 digest wrapped with 0xffff || 'ton-connect'."""
    message_hash = sha256(message).digest()
    full_data = b"\xff\xff" + b"ton-connect" + message_hash
    return sha256(full_data).digest()


def verify_ed25519_signature(
    public_key: bytes,
    digest: bytes,
    signature: bytes,
) -> None:
    """Verify Ed25519 signature over the TON Proof digest using PyNaCl."""
    try:
        VerifyKey(public_key).verify(digest, signature)
    except BadSignatureError as exc:
        raise TonProofVerificationError("TON Proof Ed25519 signature verification failed.") from exc
    except Exception as exc:
        raise TonProofVerificationError("Invalid Ed25519 key or signature.") from exc


class TonProofVerifier:
    """Stateless, fail-closed verifier for TON Connect ton_proof payloads."""

    def verify(
        self,
        proof_input: TonProofInput,
        *,
        expected_domain: str,
        expected_payload: str,
        allowed_chains: frozenset[str] = DEFAULT_ALLOWED_CHAINS,
        now_utc: datetime | None = None,
        max_age_seconds: int = 300,
        max_future_skew_seconds: int = 30,
    ) -> TonProofVerifiedResult:
        """Validate protocol bounds, StateInit/contractAddress, and Ed25519 signature."""
        chain = validate_network(proof_input.chain, allowed_chains=allowed_chains)
        workchain, address_hash, canonical_address = parse_wallet_address(proof_input.address)
        domain_bytes = validate_domain(
            proof_input.domain_value,
            proof_input.domain_length_bytes,
            expected_domain=expected_domain,
        )
        payload_bytes = validate_payload(
            proof_input.payload,
            expected_payload=expected_payload,
            domain_bytes_len=len(domain_bytes),
        )
        verified_at = validate_timestamp(
            proof_input.timestamp,
            now_utc=now_utc,
            max_age_seconds=max_age_seconds,
            max_future_skew_seconds=max_future_skew_seconds,
        )
        signature = decode_ed25519_signature(proof_input.signature_b64)

        version, extracted_pubkey = parse_and_validate_state_init(
            proof_input.state_init_b64,
            expected_workchain=workchain,
            expected_hash_part=address_hash,
        )

        if proof_input.account_public_key_hex is not None:
            claimed_hex = proof_input.account_public_key_hex.strip().lower()
            if not hmac.compare_digest(claimed_hex, extracted_pubkey.hex().lower()):
                raise TonProofVerificationError(
                    "Claimed account.publicKey does not match StateInit public key."
                )

        message = build_ton_proof_message(
            workchain=workchain,
            address_hash=address_hash,
            domain_bytes=domain_bytes,
            timestamp=proof_input.timestamp,
            payload_bytes=payload_bytes,
        )
        digest = compute_ton_proof_digest(message)
        verify_ed25519_signature(extracted_pubkey, digest, signature)

        return TonProofVerifiedResult(
            canonical_address=canonical_address,
            workchain=workchain,
            address_hash_hex=address_hash.hex(),
            chain=chain,
            wallet_version=version,
            public_key_hex=extracted_pubkey.hex(),
            verified_at=verified_at,
        )
