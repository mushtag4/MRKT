"""Non-custodial TON wallet linking and unlinking service (P8-T1.4-B Step 2)."""

from dataclasses import dataclass
from datetime import datetime, timezone
import logging

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.modules.auth.audit import AuditService
from app.modules.users.models import User
from app.modules.wallets.models import LinkedTonWallet
from app.modules.wallets.ton_proof import (
    ChallengeErrorCode,
    TonProofChallengeError,
    TonProofChallengeService,
    TonProofInput,
)

logger = logging.getLogger(__name__)

ALLOWED_CHAIN_IDS: frozenset[int] = frozenset({-239, -3})
ALLOWED_WALLET_LINK_ROLES: frozenset[str] = frozenset({"ADMIN", "OPERATOR"})


class WalletLinkingError(RuntimeError):
    """Safe, structured domain error for TON wallet linking/unlinking."""

    def __init__(self, code: str, status_code: int, message: str) -> None:
        self.code = code
        self.status_code = status_code
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class LinkWalletCommand:
    """Validated input for verifying TON Proof and linking a wallet."""

    address: str
    chain_id: int
    account_chain_id: int
    wallet_state_init: str
    timestamp: int
    domain_value: str
    domain_length_bytes: int
    payload: str
    signature: str
    account_public_key: str | None = None
    wallet_app: str | None = None


@dataclass(frozen=True, slots=True)
class LinkedWalletDTO:
    """Public wallet link DTO (strictly omits public_key and state_init_hash)."""

    id: int
    public_address: str
    workchain: int
    chain_id: int
    wallet_version: str
    wallet_app: str | None
    ton_proof_verified_at: datetime
    is_active: bool
    created_at: datetime
    unlinked_at: datetime | None


def _to_dto(wallet: LinkedTonWallet) -> LinkedWalletDTO:
    return LinkedWalletDTO(
        id=wallet.id,
        public_address=wallet.public_address,
        workchain=wallet.workchain,
        chain_id=wallet.chain_id,
        wallet_version=wallet.wallet_version,
        wallet_app=wallet.wallet_app,
        ton_proof_verified_at=wallet.ton_proof_verified_at,
        is_active=wallet.is_active,
        created_at=wallet.created_at,
        unlinked_at=wallet.unlinked_at,
    )


def _require_wallet_role(actor_user: User) -> None:
    if not actor_user.is_active:
        raise WalletLinkingError("USER_INACTIVE", 401, "User account is inactive.")
    if not (actor_user.role_codes & ALLOWED_WALLET_LINK_ROLES):
        raise WalletLinkingError("FORBIDDEN", 403, "Insufficient permissions for wallet operations.")


def _require_expected_domain(settings: Settings) -> str:
    domain = (settings.tonconnect_expected_domain or "").strip()
    if settings.app_env.strip().lower() == "production":
        lowered = domain.lower()
        if not lowered or lowered == "localhost" or lowered.endswith(".local"):
            raise WalletLinkingError(
                "INTERNAL_SERVER_ERROR",
                500,
                "TON Connect expected domain is not configured for production.",
            )
    return domain or "app.mrkt.local"
def _validate_chain_id(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value not in ALLOWED_CHAIN_IDS:
        raise WalletLinkingError(
            "CHAIN_CONTEXT_MISMATCH",
            422,
            f"Unsupported TON network {field_name}.",
        )
    return value


class TonWalletLinkingService:
    """Coordinates TON Proof challenge verification, atomic DB linking, and unlinking."""

    def __init__(
        self,
        *,
        challenge_service: TonProofChallengeService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._challenge_service = challenge_service or TonProofChallengeService()
        self._settings = settings or get_settings()

    @staticmethod
    def _record_failure_audit_best_effort(
        db: Session,
        *,
        actor_user_id: int,
        action: str,
        target_type: str,
        target_id: str | None,
        ip_address: str | None,
        reason_code: str,
    ) -> None:
        """Persist failure audit safely without masking the original domain error."""
        try:
            AuditService.log_event(
                db,
                actor_user_id=actor_user_id,
                action=action,
                status="FAILURE",
                target_type=target_type,
                target_id=target_id,
                ip_address=ip_address,
                details={"reason_code": reason_code},
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.warning(
                "Sanitized wallet audit log fallback: action=%s actor_user_id=%s reason=%s",
                action,
                actor_user_id,
                reason_code,
            )

    def verify_and_link_wallet(
        self,
        db: Session,
        *,
        actor_user: User,
        command: LinkWalletCommand,
        ip_address: str | None = None,
        now_utc: datetime | None = None,
    ) -> LinkedWalletDTO:
        """Verify TON Proof, atomically consume Redis nonce, and persist wallet + audit."""
        _require_wallet_role(actor_user)

        req_chain = _validate_chain_id(command.chain_id, "chain_id")
        acc_chain = _validate_chain_id(command.account_chain_id, "account_chain_id")
        if req_chain != acc_chain:
            self._record_failure_audit_best_effort(
                db,
                actor_user_id=actor_user.id,
                action="TON_WALLET_LINK_FAILED",
                target_type="ton_wallet",
                target_id=None,
                ip_address=ip_address,
                reason_code="CHAIN_CONTEXT_MISMATCH",
            )
            raise WalletLinkingError(
                "CHAIN_CONTEXT_MISMATCH",
                422,
                "Declared request chain_id and account_chain_id do not match.",
            )

        proof_input = TonProofInput(
            address=command.address,
            chain=str(acc_chain),
            domain_value=command.domain_value,
            domain_length_bytes=command.domain_length_bytes,
            timestamp=command.timestamp,
            payload=command.payload,
            signature_b64=command.signature,
            state_init_b64=command.wallet_state_init,
            account_public_key_hex=command.account_public_key,
        )

        # Verify challenge ownership, declared chain, TON Proof, and consume nonce atomically.
        expected_domain = _require_expected_domain(self._settings)
        try:
            verified = self._challenge_service.verify_and_consume(
                user_id=actor_user.id,
                proof_input=proof_input,
                expected_domain=expected_domain,
                expected_chain=str(req_chain),
                now_utc=now_utc,
            )
        except TonProofChallengeError as exc:
            code = exc.code
            if code in {
                ChallengeErrorCode.CHALLENGE_NOT_FOUND,
                ChallengeErrorCode.CHALLENGE_EXPIRED,
                ChallengeErrorCode.CHALLENGE_ALREADY_CONSUMED,
            }:
                mapped_code, status_code = "CHALLENGE_NOT_FOUND", 401
            elif code == ChallengeErrorCode.CHALLENGE_USER_MISMATCH:
                mapped_code, status_code = "CHALLENGE_USER_MISMATCH", 403
            elif code == ChallengeErrorCode.REDIS_UNAVAILABLE:
                mapped_code, status_code = "REDIS_UNAVAILABLE", 503
            else:
                mapped_code, status_code = "INVALID_TON_PROOF", 422

            self._record_failure_audit_best_effort(
                db,
                actor_user_id=actor_user.id,
                action="TON_WALLET_LINK_FAILED",
                target_type="ton_wallet",
                target_id=None,
                ip_address=ip_address,
                reason_code=mapped_code,
            )
            raise WalletLinkingError(mapped_code, status_code, str(exc)) from exc

        # Nonce is now consumed; persist LinkedTonWallet + TON_WALLET_LINKED in ONE transaction.
        # Never restore consumed nonce if DB fails.
        sanitized_app = command.wallet_app.strip()[:64] if command.wallet_app else None
        wallet = LinkedTonWallet(
            user_id=actor_user.id,
            public_address=verified.canonical_address,
            workchain=verified.workchain,
            chain_id=req_chain,
            wallet_version=verified.wallet_version.value,
            wallet_app=sanitized_app,
            public_key=verified.public_key_hex,
            state_init_hash=verified.address_hash_hex,
            ton_proof_verified_at=verified.verified_at,
            is_active=True,
            unlinked_at=None,
        )

        try:
            db.add(wallet)
            db.flush()
            AuditService.log_event(
                db,
                actor_user_id=actor_user.id,
                action="TON_WALLET_LINKED",
                status="SUCCESS",
                target_type="linked_ton_wallet",
                target_id=str(wallet.id),
                ip_address=ip_address,
                details={
                    "chain_id": req_chain,
                    "workchain": verified.workchain,
                    "wallet_version": verified.wallet_version.value,
                    "public_address": verified.canonical_address,
                },
                flush=True,
            )
            db.commit()
            db.refresh(wallet)
            return _to_dto(wallet)
        except IntegrityError as exc:
            db.rollback()
            self._record_failure_audit_best_effort(
                db,
                actor_user_id=actor_user.id,
                action="TON_WALLET_LINK_FAILED",
                target_type="ton_wallet",
                target_id=None,
                ip_address=ip_address,
                reason_code="WALLET_ALREADY_LINKED",
            )
            raise WalletLinkingError(
                "WALLET_ALREADY_LINKED",
                409,
                "This TON wallet is already actively linked.",
            ) from exc
        except OperationalError as exc:
            db.rollback()
            logger.warning("Database unavailable during TON wallet linking: user_id=%s", actor_user.id)
            raise WalletLinkingError(
                "DATABASE_UNAVAILABLE",
                503,
                "Database is temporarily unavailable.",
            ) from exc
        except Exception as exc:
            db.rollback()
            self._record_failure_audit_best_effort(
                db,
                actor_user_id=actor_user.id,
                action="TON_WALLET_LINK_FAILED",
                target_type="ton_wallet",
                target_id=None,
                ip_address=ip_address,
                reason_code="INTERNAL_SERVER_ERROR",
            )
            raise WalletLinkingError(
                "INTERNAL_SERVER_ERROR",
                500,
                "Failed to persist linked wallet.",
            ) from exc

    def list_wallets(
        self,
        db: Session,
        *,
        actor_user: User,
        target_user_id: int | None = None,
        include_inactive: bool = False,
        ip_address: str | None = None,
    ) -> list[LinkedWalletDTO]:
        """List linked wallets for actor_user (or target_user_id for ADMIN with audit)."""
        _require_wallet_role(actor_user)

        is_admin = "ADMIN" in actor_user.role_codes
        is_cross_user = target_user_id is not None and target_user_id != actor_user.id
        effective_user_id = actor_user.id
        if is_cross_user:
            if not is_admin:
                raise WalletLinkingError("FORBIDDEN", 403, "Insufficient permissions.")
            effective_user_id = target_user_id

        stmt = select(LinkedTonWallet).where(LinkedTonWallet.user_id == effective_user_id)
        if not include_inactive:
            stmt = stmt.where(LinkedTonWallet.is_active.is_(True))
        stmt = stmt.order_by(LinkedTonWallet.created_at.desc(), LinkedTonWallet.id.desc())
        rows = list(db.scalars(stmt).all())

        if is_cross_user:
            try:
                AuditService.log_event(
                    db,
                    actor_user_id=actor_user.id,
                    action="ADMIN_WALLET_LIST",
                    status="SUCCESS",
                    target_type="user",
                    target_id=str(effective_user_id),
                    ip_address=ip_address,
                    details={
                        "target_user_id": effective_user_id,
                        "include_inactive": include_inactive,
                        "result_count": len(rows),
                    },
                    flush=True,
                )
                db.commit()
            except Exception as exc:
                db.rollback()
                raise WalletLinkingError(
                    "INTERNAL_SERVER_ERROR",
                    500,
                    "Failed to record admin wallet access audit log.",
                ) from exc

        return [_to_dto(row) for row in rows]

    def unlink_wallet(
        self,
        db: Session,
        *,
        actor_user: User,
        wallet_id: int,
        ip_address: str | None = None,
        now_utc: datetime | None = None,
    ) -> LinkedWalletDTO:
        """Soft-unlink an active wallet and record TON_WALLET_UNLINKED atomically."""
        _require_wallet_role(actor_user)

        wallet = db.scalar(select(LinkedTonWallet).where(LinkedTonWallet.id == wallet_id))
        if wallet is None:
            raise WalletLinkingError("WALLET_NOT_FOUND", 404, "Linked wallet not found.")

        is_admin = "ADMIN" in actor_user.role_codes
        if wallet.user_id != actor_user.id and not is_admin:
            self._record_failure_audit_best_effort(
                db,
                actor_user_id=actor_user.id,
                action="UNAUTHORIZED_WALLET_ACCESS",
                target_type="linked_ton_wallet",
                target_id=str(wallet_id),
                ip_address=ip_address,
                reason_code="NOT_OWNER",
            )
            raise WalletLinkingError("WALLET_NOT_FOUND", 404, "Linked wallet not found.")

        if not wallet.is_active:
            raise WalletLinkingError("WALLET_ALREADY_UNLINKED", 409, "Wallet is already unlinked.")

        try:
            wallet.is_active = False
            wallet.unlinked_at = now_utc or datetime.now(timezone.utc)
            db.flush()
            AuditService.log_event(
                db,
                actor_user_id=actor_user.id,
                action="TON_WALLET_UNLINKED",
                status="SUCCESS",
                target_type="linked_ton_wallet",
                target_id=str(wallet.id),
                ip_address=ip_address,
                details={
                    "owner_user_id": wallet.user_id,
                    "chain_id": wallet.chain_id,
                    "public_address": wallet.public_address,
                },
                flush=True,
            )
            db.commit()
            db.refresh(wallet)
            return _to_dto(wallet)
        except OperationalError as exc:
            db.rollback()
            raise WalletLinkingError(
                "DATABASE_UNAVAILABLE",
                503,
                "Database is temporarily unavailable.",
            ) from exc
        except Exception as exc:
            db.rollback()
            raise WalletLinkingError(
                "INTERNAL_SERVER_ERROR",
                500,
                "Failed to unlink wallet.",
            ) from exc
