"""Fail-closed exception hierarchy for TON Connect Proof verification."""

from enum import Enum


class ChallengeErrorCode(str, Enum):
    """Internal error codes for TON Proof challenge lifecycle."""

    CHALLENGE_NOT_FOUND = "CHALLENGE_NOT_FOUND"
    CHALLENGE_EXPIRED = "CHALLENGE_EXPIRED"
    CHALLENGE_USER_MISMATCH = "CHALLENGE_USER_MISMATCH"
    INVALID_TON_PROOF = "INVALID_TON_PROOF"
    CHALLENGE_ALREADY_CONSUMED = "CHALLENGE_ALREADY_CONSUMED"
    REDIS_UNAVAILABLE = "REDIS_UNAVAILABLE"


class TonProofError(ValueError):
    """Base error for TON Proof validation and cryptographic verification."""


class TonProofValidationError(TonProofError):
    """Raised when protocol limits, encoding, domain, timestamp, or payload checks fail."""


class TonProofUnsupportedContractError(TonProofError):
    """Raised when StateInit is missing, unknown, or belongs to an unsupported wallet."""


class TonProofVerificationError(TonProofError):
    """Raised when address derivation, public key binding, or Ed25519 verification fails."""


class TonProofChallengeError(TonProofError):
    """Raised for Redis challenge, user-binding, replay, or availability failures."""

    def __init__(self, code: ChallengeErrorCode, message: str) -> None:
        self.code = code
        super().__init__(message)
