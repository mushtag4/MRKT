"""Cryptographic helpers for Argon2id password hashing and HS256 JWT tokens."""

from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Any

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import Settings, get_settings

_password_hash = PasswordHash((Argon2Hasher(),))


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    if not plain_password or len(plain_password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    return _password_hash.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    if not plain_password or not password_hash:
        return False
    return _password_hash.verify(plain_password, password_hash)


def hash_refresh_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest of a raw refresh token for safe DB storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_raw_token() -> str:
    """Generate a cryptographically secure URL-safe random token."""
    return secrets.token_urlsafe(48)


def require_jwt_secret(settings: Settings | None = None) -> str:
    """Return configured JWT_SECRET_KEY or fail closed when missing/weak."""
    cfg = settings or get_settings()
    secret = (cfg.jwt_secret_key or "").strip()
    if len(secret) < 32:
        raise RuntimeError(
            "JWT_SECRET_KEY must be configured with at least 32 characters (no default secret allowed)."
        )
    return secret


def create_access_token(
    *,
    subject_user_id: int,
    roles: list[str],
    settings: Settings | None = None,
    now: datetime | None = None,
) -> str:
    """Issue a short-lived HS256 JWT access token (default 15 minutes)."""
    cfg = settings or get_settings()
    secret = require_jwt_secret(cfg)
    issued_at = now or datetime.now(timezone.utc)
    expires_at = issued_at + timedelta(minutes=cfg.access_token_expire_minutes)
    payload: dict[str, Any] = {
        "sub": str(subject_user_id),
        "roles": sorted(set(roles)),
        "type": "access",
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    return jwt.encode(payload, secret, algorithm=cfg.jwt_algorithm)


def decode_access_token(
    token: str,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Decode and validate an HS256 JWT access token."""
    cfg = settings or get_settings()
    secret = require_jwt_secret(cfg)
    payload = jwt.decode(
        token,
        secret,
        algorithms=[cfg.jwt_algorithm],
        options={"require": ["sub", "exp", "iat", "type"]},
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type.")
    return payload
