"""Approved TON wallet contracts, Code Hashes, and StateInit public-key parsers."""

from enum import Enum

from pytoniq_core import Cell

from app.modules.wallets.ton_proof.exceptions import (
    TonProofUnsupportedContractError,
    TonProofValidationError,
)


class ApprovedWalletVersion(str, Enum):
    """Explicitly supported TON wallet smart-contract versions for v1 TON Proof."""

    WALLET_V3R2 = "wallet_v3r2"
    WALLET_V4R2 = "wallet_v4r2"
    WALLET_V5R1 = "wallet_v5r1"


# Official SHA-256 Code Hashes (lowercase hex) per ton.org TON Connect documentation.
APPROVED_CODE_HASHES: dict[str, ApprovedWalletVersion] = {
    "84dafa449f98a6987789ba232358072bc0f76dc4524002a5d0918b9a75d2d599": ApprovedWalletVersion.WALLET_V3R2,
    "feb5ff6820e2ff0d9483e7e0d62c817d846789fb4ae580c878866d959dabd5c0": ApprovedWalletVersion.WALLET_V4R2,
    "20834b7b72b112147e1b2fb457b84e74d1a30f04f737d4f62a668e9552d2b72f": ApprovedWalletVersion.WALLET_V5R1,
}


def identify_wallet_contract(code_cell: Cell | None) -> ApprovedWalletVersion:
    """Identify an approved wallet contract by its root code cell SHA-256 hash."""
    if code_cell is None:
        raise TonProofUnsupportedContractError("StateInit is missing contract code cell.")
    code_hash_hex = code_cell.hash.hex().lower()
    version = APPROVED_CODE_HASHES.get(code_hash_hex)
    if version is None:
        raise TonProofUnsupportedContractError(
            "Unsupported or unknown wallet contract code hash."
        )
    return version


def extract_public_key_from_data(
    version: ApprovedWalletVersion,
    data_cell: Cell | None,
) -> bytes:
    """Extract the 32-byte Ed25519 public key from a contract-specific data cell."""
    if data_cell is None:
        raise TonProofUnsupportedContractError("StateInit is missing contract data cell.")

    cs = data_cell.begin_parse()
    try:
        if version in (ApprovedWalletVersion.WALLET_V3R2, ApprovedWalletVersion.WALLET_V4R2):
            # storage#_ seqno:32 subwallet_id:32 public_key:256 ...
            cs.load_uint(32)
            cs.load_uint(32)
            return cs.load_bytes(32)

        if version == ApprovedWalletVersion.WALLET_V5R1:
            # contract_state$_ is_signature_allowed:1 seqno:32 wallet_id:32 public_key:256 ...
            cs.load_uint(1)
            cs.load_uint(32)
            cs.load_uint(32)
            return cs.load_bytes(32)
    except Exception as exc:
        raise TonProofValidationError(
            "Malformed wallet data cell layout for supported contract."
        ) from exc

    raise TonProofUnsupportedContractError("No public key parser for wallet contract version.")
