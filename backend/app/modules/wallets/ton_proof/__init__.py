"""TON Connect Proof Verification Core & Challenge package."""

from app.modules.wallets.ton_proof.challenge import (
    CHALLENGE_KEY_PREFIX,
    MAX_CHALLENGE_TTL_SECONDS,
    TonProofChallengeDTO,
    TonProofChallengeService,
)
from app.modules.wallets.ton_proof.contracts import (
    APPROVED_CODE_HASHES,
    ApprovedWalletVersion,
)
from app.modules.wallets.ton_proof.exceptions import (
    ChallengeErrorCode,
    TonProofChallengeError,
    TonProofError,
    TonProofUnsupportedContractError,
    TonProofValidationError,
    TonProofVerificationError,
)
from app.modules.wallets.ton_proof.verifier import (
    TonProofInput,
    TonProofVerifiedResult,
    TonProofVerifier,
)

__all__ = [
    "APPROVED_CODE_HASHES",
    "ApprovedWalletVersion",
    "CHALLENGE_KEY_PREFIX",
    "ChallengeErrorCode",
    "MAX_CHALLENGE_TTL_SECONDS",
    "TonProofChallengeDTO",
    "TonProofChallengeError",
    "TonProofChallengeService",
    "TonProofError",
    "TonProofInput",
    "TonProofUnsupportedContractError",
    "TonProofValidationError",
    "TonProofVerificationError",
    "TonProofVerifiedResult",
    "TonProofVerifier",
]
