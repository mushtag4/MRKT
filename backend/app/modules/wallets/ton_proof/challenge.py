"""Redis-backed TON Proof Challenge & Atomic Replay Protection (P8-T1.3)."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import secrets

from redis import Redis
from redis.exceptions import RedisError

from app.core.redis import borrow_redis_client
from app.modules.wallets.ton_proof.exceptions import (
    ChallengeErrorCode,
    TonProofChallengeError,
    TonProofError,
)
from app.modules.wallets.ton_proof.verifier import (
    DEFAULT_ALLOWED_CHAINS,
    TonProofInput,
    TonProofVerifiedResult,
    TonProofVerifier,
    validate_network,
)

MAX_CHALLENGE_TTL_SECONDS = 300
CHALLENGE_KEY_PREFIX = "ton_proof:nonce:"

# Atomic Lua script: verifies key exists and belongs to expected user_id before deleting.
_CONSUME_CHALLENGE_LUA = """
local raw = redis.call("GET", KEYS[1])
if not raw then
    return "NOT_FOUND"
end
local ok, data = pcall(cjson.decode, raw)
if not ok or not data or tostring(data["user_id"]) ~= ARGV[1] then
    return "USER_MISMATCH"
end
redis.call("DEL", KEYS[1])
return "OK"
"""


@dataclass(frozen=True, slots=True)
class TonProofChallengeDTO:
    """Issued challenge metadata returned to the caller."""

    nonce: str
    user_id: int
    chain: str
    ttl_seconds: int
    issued_at: datetime
    expires_at: datetime


class TonProofChallengeService:
    """Manages single-use, user-bound TON Proof challenges in Redis."""

    def __init__(
        self,
        *,
        redis_client: Redis | None = None,
        verifier: TonProofVerifier | None = None,
        key_prefix: str = CHALLENGE_KEY_PREFIX,
    ) -> None:
        self._redis = redis_client
        self._verifier = verifier or TonProofVerifier()
        self._key_prefix = key_prefix

    def _redis_key(self, nonce: str) -> str:
        return f"{self._key_prefix}{nonce}"

    def revoke_challenge(self, nonce: str) -> None:
        """Best-effort delete an unissued challenge on DB/audit rollback (never logs nonce)."""
        if not nonce:
            return
        try:
            with borrow_redis_client(self._redis) as client:
                client.delete(self._redis_key(nonce))
        except RedisError:
            # TTL (<= 300s) bounds lifetime if Redis also becomes unreachable.
            pass

    def issue_challenge(
        self,
        *,
        user_id: int,
        chain: str = "-239",
        ttl_seconds: int = MAX_CHALLENGE_TTL_SECONDS,
        now_utc: datetime | None = None,
    ) -> TonProofChallengeDTO:
        """Issue a 256-bit CSPRNG challenge bound to user_id with TTL <= 300s."""
        if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
            raise ValueError("user_id must be a positive integer.")
        if isinstance(ttl_seconds, bool) or ttl_seconds <= 0 or ttl_seconds > MAX_CHALLENGE_TTL_SECONDS:
            raise ValueError("ttl_seconds must be between 1 and 300.")
        normalized_chain = validate_network(chain)

        issued_at = now_utc or datetime.now(timezone.utc)
        expires_at = issued_at + timedelta(seconds=ttl_seconds)
        nonce = secrets.token_urlsafe(32)  # 256-bit CSPRNG entropy
        key = self._redis_key(nonce)
        payload = json.dumps(
            {
                "user_id": user_id,
                "chain": normalized_chain,
                "issued_at": issued_at.isoformat(),
                "expires_at": expires_at.isoformat(),
            },
            separators=(",", ":"),
        )

        try:
            with borrow_redis_client(self._redis) as client:
                created = client.set(key, payload, ex=ttl_seconds, nx=True)
        except RedisError as exc:
            raise TonProofChallengeError(
                ChallengeErrorCode.REDIS_UNAVAILABLE,
                "Challenge store is unavailable.",
            ) from exc

        if not created:
            raise TonProofChallengeError(
                ChallengeErrorCode.REDIS_UNAVAILABLE,
                "Could not store unique TON Proof challenge.",
            )

        return TonProofChallengeDTO(
            nonce=nonce,
            user_id=user_id,
            chain=normalized_chain,
            ttl_seconds=ttl_seconds,
            issued_at=issued_at,
            expires_at=expires_at,
        )

    def verify_and_consume(
        self,
        *,
        user_id: int,
        proof_input: TonProofInput,
        expected_domain: str,
        expected_chain: str | None = None,
        allowed_chains: frozenset[str] = DEFAULT_ALLOWED_CHAINS,
        now_utc: datetime | None = None,
        max_age_seconds: int = MAX_CHALLENGE_TTL_SECONDS,
        max_future_skew_seconds: int = 30,
    ) -> TonProofVerifiedResult:
        """Verify challenge existence, ownership, TON Proof, then atomically consume."""
        if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
            raise TonProofChallengeError(
                ChallengeErrorCode.CHALLENGE_USER_MISMATCH,
                "Invalid authenticated user.",
            )

        nonce = proof_input.payload
        if not isinstance(nonce, str) or not nonce.strip():
            raise TonProofChallengeError(
                ChallengeErrorCode.INVALID_TON_PROOF,
                "Proof payload is required.",
            )

        key = self._redis_key(nonce)
        ref_now = now_utc or datetime.now(timezone.utc)

        # 1. Non-destructive read & ownership/expiry check
        try:
            with borrow_redis_client(self._redis) as client:
                raw = client.get(key)
        except RedisError as exc:
            raise TonProofChallengeError(
                ChallengeErrorCode.REDIS_UNAVAILABLE,
                "Challenge store is unavailable.",
            ) from exc

        if raw is None:
            raise TonProofChallengeError(
                ChallengeErrorCode.CHALLENGE_NOT_FOUND,
                "TON Proof challenge was not found or has expired.",
            )

        try:
            stored = json.loads(raw)
        except Exception as exc:
            raise TonProofChallengeError(
                ChallengeErrorCode.CHALLENGE_NOT_FOUND,
                "TON Proof challenge payload is invalid.",
            ) from exc

        if stored.get("user_id") != user_id:
            # Never delete the original user's challenge on mismatch
            raise TonProofChallengeError(
                ChallengeErrorCode.CHALLENGE_USER_MISMATCH,
                "TON Proof challenge does not belong to the authenticated user.",
            )

        if expected_chain is not None and stored.get("chain") != expected_chain:
            raise TonProofChallengeError(
                ChallengeErrorCode.INVALID_TON_PROOF,
                "Declared network context does not match challenge network.",
            )

        expires_raw = stored.get("expires_at")
        if expires_raw:
            expires_dt = datetime.fromisoformat(expires_raw)
            if ref_now > expires_dt:
                raise TonProofChallengeError(
                    ChallengeErrorCode.CHALLENGE_EXPIRED,
                    "TON Proof challenge has expired.",
                )

        # 2. Full cryptographic & protocol TON Proof verification (before consumption)
        try:
            verified = self._verifier.verify(
                proof_input,
                expected_domain=expected_domain,
                expected_payload=nonce,
                allowed_chains=allowed_chains,
                now_utc=ref_now,
                max_age_seconds=max_age_seconds,
                max_future_skew_seconds=max_future_skew_seconds,
            )
        except TonProofError as exc:
            raise TonProofChallengeError(
                ChallengeErrorCode.INVALID_TON_PROOF,
                str(exc),
            ) from exc

        # 3. Atomic Lua consumption ONLY after TON Proof verification succeeds
        try:
            with borrow_redis_client(self._redis) as client:
                consume_result = client.eval(_CONSUME_CHALLENGE_LUA, 1, key, str(user_id))
        except RedisError as exc:
            raise TonProofChallengeError(
                ChallengeErrorCode.REDIS_UNAVAILABLE,
                "Challenge store is unavailable.",
            ) from exc

        if consume_result == "NOT_FOUND":
            raise TonProofChallengeError(
                ChallengeErrorCode.CHALLENGE_ALREADY_CONSUMED,
                "TON Proof challenge has already been consumed.",
            )
        if consume_result == "USER_MISMATCH":
            raise TonProofChallengeError(
                ChallengeErrorCode.CHALLENGE_USER_MISMATCH,
                "TON Proof challenge does not belong to the authenticated user.",
            )
        if consume_result != "OK":
            raise TonProofChallengeError(
                ChallengeErrorCode.REDIS_UNAVAILABLE,
                "Unexpected challenge consumption state.",
            )

        return verified
