"""FastAPI authentication, RBAC, and CSRF/Origin verification dependencies."""

from collections.abc import Callable
import secrets

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.database import get_db
from app.modules.auth.audit import AuditService
from app.modules.auth.security import decode_access_token
from app.modules.users.models import User, UserRole

_bearer_scheme = HTTPBearer(auto_error=False)


def get_client_ip(request: Request) -> str:
    """Extract client IP address safely."""
    return request.client.host if request.client else "unknown"


def get_current_active_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Validate Bearer JWT access token and return the active User."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
        )

    settings = get_settings()
    try:
        payload = decode_access_token(credentials.credentials, settings=settings)
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
        ) from exc

    user = db.scalar(
        select(User)
        .options(joinedload(User.role_links).joinedload(UserRole.role))
        .where(User.id == user_id)
    )
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or does not exist.",
        )
    return user


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    """Dependency factory enforcing RBAC role membership."""
    allowed_set = {r.upper() for r in allowed_roles}

    def _checker(
        request: Request,
        current_user: User = Depends(get_current_active_user),
        db: Session = Depends(get_db),
    ) -> User:
        if not (current_user.role_codes & allowed_set):
            AuditService.log_event(
                db,
                actor_user_id=current_user.id,
                action="RBAC_ACCESS_DENIED",
                status="FAILURE",
                target_type="endpoint",
                target_id=request.url.path,
                ip_address=get_client_ip(request),
                details={"required_roles": sorted(allowed_set), "user_roles": sorted(current_user.role_codes)},
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions.",
            )
        return current_user

    return _checker


def verify_cookie_csrf_and_origin(request: Request) -> None:
    """Verify Origin (when present) and double-submit CSRF token for cookie-authenticated endpoints."""
    settings = get_settings()

    origin = request.headers.get("origin")
    if origin and settings.cors_origins and origin not in settings.cors_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Untrusted request origin.",
        )

    csrf_cookie = request.cookies.get(settings.csrf_cookie_name)
    csrf_header = request.headers.get("x-csrf-token")
    if not csrf_cookie or not csrf_header or not secrets.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF validation failed.",
        )
