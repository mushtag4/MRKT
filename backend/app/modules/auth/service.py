"""Authentication service: login, refresh rotation with reuse detection, and logout."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings, get_settings
from app.modules.auth.audit import AuditService
from app.modules.auth.models import RefreshToken
from app.modules.auth.rate_limit import LoginRateLimiter
from app.modules.auth.security import (
    create_access_token,
    generate_raw_token,
    hash_refresh_token,
    verify_password,
)
from app.modules.marketplaces.policies import ensure_utc
from app.modules.users.models import User, UserRole


class InvalidCredentialsError(RuntimeError):
    """Raised when username/email or password is invalid."""


class AccountDisabledError(RuntimeError):
    """Raised when an inactive user attempts to authenticate."""


class InvalidRefreshTokenError(RuntimeError):
    """Raised when a refresh token is missing, invalid, or expired."""


class RefreshReuseDetectedError(InvalidRefreshTokenError):
    """Raised when a previously rotated/revoked refresh token is reused."""


@dataclass(frozen=True, slots=True)
class TokenPairResult:
    """Issued access token, raw refresh token, CSRF token, and user summary."""

    access_token: str
    refresh_token: str
    csrf_token: str
    expires_in_seconds: int
    user: User


class AuthService:
    """Handles login, token rotation, reuse detection, logout, and session revocation."""

    def __init__(self, rate_limiter: LoginRateLimiter | None = None) -> None:
        self.rate_limiter = rate_limiter or LoginRateLimiter()

    def login(
        self,
        db: Session,
        *,
        identifier: str,
        password: str,
        ip_address: str = "127.0.0.1",
        user_agent: str | None = None,
        settings: Settings | None = None,
        now: datetime | None = None,
    ) -> TokenPairResult:
        cfg = settings or get_settings()
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        ident = identifier.strip()

        try:
            self.rate_limiter.check_allowed(ip_address, ident)
        except Exception:
            AuditService.log_event(
                db,
                action="AUTH_LOGIN_RATE_LIMITED",
                status="FAILURE",
                ip_address=ip_address,
                details={"identifier": ident},
            )
            db.commit()
            raise

        user = db.scalar(
            select(User)
            .options(joinedload(User.role_links).joinedload(UserRole.role))
            .where(or_(User.email == ident.lower(), User.username == ident))
        )

        if user is None or not verify_password(password, user.password_hash):
            self.rate_limiter.record_failure(ip_address, ident)
            if user is not None:
                user.failed_login_attempts += 1
            AuditService.log_event(
                db,
                actor_user_id=user.id if user else None,
                action="AUTH_LOGIN_FAILURE",
                status="FAILURE",
                target_type="user" if user else None,
                target_id=str(user.id) if user else None,
                ip_address=ip_address,
                details={"reason": "invalid_credentials"},
            )
            db.commit()
            raise InvalidCredentialsError("Invalid credentials.")

        if not user.is_active:
            AuditService.log_event(
                db,
                actor_user_id=user.id,
                action="AUTH_LOGIN_FAILURE",
                status="FAILURE",
                target_type="user",
                target_id=str(user.id),
                ip_address=ip_address,
                details={"reason": "account_disabled"},
            )
            db.commit()
            raise AccountDisabledError("Account is disabled.")

        self.rate_limiter.reset(ip_address, ident)
        user.failed_login_attempts = 0
        user.locked_until = None

        roles = sorted(user.role_codes)
        access_token = create_access_token(
            subject_user_id=user.id,
            roles=roles,
            settings=cfg,
            now=now_utc,
        )
        raw_refresh = generate_raw_token()
        csrf_token = generate_raw_token()
        family_id = uuid.uuid4().hex

        refresh_row = RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(raw_refresh),
            family_id=family_id,
            expires_at=now_utc + timedelta(days=cfg.refresh_token_expire_days),
            created_ip=ip_address,
            user_agent=(user_agent or "")[:255] or None,
        )
        db.add(refresh_row)
        AuditService.log_event(
            db,
            actor_user_id=user.id,
            action="AUTH_LOGIN_SUCCESS",
            status="SUCCESS",
            target_type="user",
            target_id=str(user.id),
            ip_address=ip_address,
            details={"roles": roles},
        )
        db.commit()
        db.refresh(user)

        return TokenPairResult(
            access_token=access_token,
            refresh_token=raw_refresh,
            csrf_token=csrf_token,
            expires_in_seconds=cfg.access_token_expire_minutes * 60,
            user=user,
        )

    def refresh(
        self,
        db: Session,
        *,
        raw_refresh_token: str,
        ip_address: str = "127.0.0.1",
        user_agent: str | None = None,
        settings: Settings | None = None,
        now: datetime | None = None,
    ) -> TokenPairResult:
        cfg = settings or get_settings()
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        token_digest = hash_refresh_token(raw_refresh_token)

        existing = db.scalar(
            select(RefreshToken)
            .options(
                joinedload(RefreshToken.user)
                .joinedload(User.role_links)
                .joinedload(UserRole.role)
            )
            .where(RefreshToken.token_hash == token_digest)
        )
        if existing is None:
            raise InvalidRefreshTokenError("Invalid refresh token.")

        # Reuse detection: if token was already revoked/rotated, revoke entire family
        if existing.revoked_at is not None:
            db.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.family_id == existing.family_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=now_utc)
            )
            AuditService.log_event(
                db,
                actor_user_id=existing.user_id,
                action="AUTH_REFRESH_REUSE_DETECTED",
                status="FAILURE",
                target_type="refresh_family",
                target_id=existing.family_id,
                ip_address=ip_address,
                details={"revoked_family": existing.family_id},
            )
            db.commit()
            raise RefreshReuseDetectedError("Refresh token reuse detected; session family revoked.")

        if ensure_utc(existing.expires_at) <= now_utc:
            existing.revoked_at = now_utc
            db.commit()
            raise InvalidRefreshTokenError("Refresh token expired.")

        user = existing.user
        if not user.is_active:
            self.revoke_all_user_sessions(db, user.id, now=now_utc)
            db.commit()
            raise AccountDisabledError("Account is disabled.")

        # Rotate: issue new token in same family and revoke old token
        raw_new_refresh = generate_raw_token()
        csrf_token = generate_raw_token()
        new_row = RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(raw_new_refresh),
            family_id=existing.family_id,
            expires_at=now_utc + timedelta(days=cfg.refresh_token_expire_days),
            created_ip=ip_address,
            user_agent=(user_agent or "")[:255] or None,
        )
        db.add(new_row)
        db.flush()

        existing.revoked_at = now_utc
        existing.replaced_by_id = new_row.id

        roles = sorted(user.role_codes)
        access_token = create_access_token(
            subject_user_id=user.id,
            roles=roles,
            settings=cfg,
            now=now_utc,
        )
        AuditService.log_event(
            db,
            actor_user_id=user.id,
            action="AUTH_REFRESH_ROTATED",
            status="SUCCESS",
            target_type="refresh_family",
            target_id=existing.family_id,
            ip_address=ip_address,
        )
        db.commit()

        return TokenPairResult(
            access_token=access_token,
            refresh_token=raw_new_refresh,
            csrf_token=csrf_token,
            expires_in_seconds=cfg.access_token_expire_minutes * 60,
            user=user,
        )

    def logout(
        self,
        db: Session,
        *,
        raw_refresh_token: str | None,
        actor_user_id: int | None = None,
        ip_address: str = "127.0.0.1",
        now: datetime | None = None,
    ) -> None:
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        resolved_actor = actor_user_id
        if raw_refresh_token:
            token_digest = hash_refresh_token(raw_refresh_token)
            existing = db.scalar(
                select(RefreshToken).where(RefreshToken.token_hash == token_digest)
            )
            if existing is not None:
                resolved_actor = resolved_actor or existing.user_id
                if existing.revoked_at is None:
                    existing.revoked_at = now_utc

        AuditService.log_event(
            db,
            actor_user_id=resolved_actor,
            action="AUTH_LOGOUT",
            status="SUCCESS",
            ip_address=ip_address,
        )
        db.commit()

    @staticmethod
    def revoke_all_user_sessions(
        db: Session, user_id: int, *, now: datetime | None = None
    ) -> int:
        now_utc = ensure_utc(now or datetime.now(timezone.utc))
        res = db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now_utc)
        )
        return int(res.rowcount or 0)
