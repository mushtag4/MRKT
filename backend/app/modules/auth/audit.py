"""Append-only Security Audit Logging service (never logs secrets or credentials)."""

import json
from typing import Any

from sqlalchemy.orm import Session

from app.modules.auth.models import SecurityAuditLog

_REDACTED_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "plain_password",
        "password_hash",
        "token",
        "access_token",
        "refresh_token",
        "cookie",
        "cookies",
        "secret",
        "jwt_secret_key",
        "authorization",
        "api_id",
        "api_hash",
        "telegram_api_id",
        "telegram_api_hash",
        "session",
        "session_string",
        "encrypted_session",
        "telegram_session_encryption_key",
        "phone",
        "phone_number",
        "phone_code",
        "password_2fa",
        "two_fa_password",
        "private_key",
        "seed_phrase",
        "mnemonic",
    }
)


def _sanitize_details(details: dict[str, Any] | None) -> str:
    if not details:
        return "{}"
    cleaned: dict[str, Any] = {}
    for k, v in details.items():
        if k.strip().lower() in _REDACTED_KEYS:
            cleaned[k] = "[REDACTED]"
        else:
            cleaned[k] = v
    return json.dumps(cleaned, default=str)


class AuditService:
    """Persists sanitized security audit log entries."""

    @staticmethod
    def log_event(
        db: Session,
        *,
        action: str,
        status: str,
        actor_user_id: int | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        ip_address: str | None = None,
        details: dict[str, Any] | None = None,
        flush: bool = True,
    ) -> SecurityAuditLog:
        entry = SecurityAuditLog(
            actor_user_id=actor_user_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            status=status,
            ip_address=ip_address,
            details_json=_sanitize_details(details),
        )
        db.add(entry)
        if flush:
            db.flush()
        return entry
