"""Authentication REST API endpoints (/auth/login, /refresh, /logout, /me)."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.modules.auth.dependencies import (
    get_client_ip,
    get_current_active_user,
    verify_cookie_csrf_and_origin,
)
from app.modules.auth.rate_limit import RateLimitExceededError
from app.modules.auth.service import (
    AccountDisabledError,
    AuthService,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    RefreshReuseDetectedError,
)
from app.modules.users.models import User

router = APIRouter(prefix="/auth", tags=["auth"])
_auth_service = AuthService()


class LoginRequestSchema(BaseModel):
    identifier: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=1, max_length=255)


class AuthUserSchema(BaseModel):
    id: int
    email: str
    username: str
    is_active: bool
    roles: list[str]


class TokenResponseSchema(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    csrf_token: str
    user: AuthUserSchema


def _set_auth_cookies(
    response: Response,
    *,
    refresh_token: str,
    csrf_token: str,
    settings: Settings,
) -> None:
    is_prod = settings.app_env.strip().lower() == "production"
    max_age = settings.refresh_token_expire_days * 86400
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=refresh_token,
        httponly=True,
        secure=is_prod,
        samesite="lax",
        path="/api/v1/auth",
        max_age=max_age,
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=is_prod,
        samesite="lax",
        path="/",
        max_age=max_age,
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(key=settings.auth_cookie_name, path="/api/v1/auth")
    response.delete_cookie(key=settings.csrf_cookie_name, path="/")


def _to_user_schema(user: User) -> AuthUserSchema:
    return AuthUserSchema(
        id=user.id,
        email=user.email,
        username=user.username,
        is_active=user.is_active,
        roles=sorted(user.role_codes),
    )


@router.post("/login", response_model=TokenResponseSchema)
def login(
    payload: LoginRequestSchema,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponseSchema:
    """Authenticate user by email or username, issue JWT access token & HttpOnly refresh cookie."""
    settings = get_settings()
    try:
        result = _auth_service.login(
            db,
            identifier=payload.identifier,
            password=payload.password,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            settings=settings,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    except AccountDisabledError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    _set_auth_cookies(
        response,
        refresh_token=result.refresh_token,
        csrf_token=result.csrf_token,
        settings=settings,
    )
    return TokenResponseSchema(
        access_token=result.access_token,
        expires_in=result.expires_in_seconds,
        csrf_token=result.csrf_token,
        user=_to_user_schema(result.user),
    )


@router.post("/refresh", response_model=TokenResponseSchema)
def refresh_tokens(
    request: Request,
    response: Response,
    _: None = Depends(verify_cookie_csrf_and_origin),
    db: Session = Depends(get_db),
) -> TokenResponseSchema:
    """Rotate HttpOnly refresh token and issue a fresh short-lived access token."""
    settings = get_settings()
    raw_refresh = request.cookies.get(settings.auth_cookie_name)
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing refresh token cookie.",
        )

    try:
        result = _auth_service.refresh(
            db,
            raw_refresh_token=raw_refresh,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
            settings=settings,
        )
    except AccountDisabledError as exc:
        _clear_auth_cookies(response, settings)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (RefreshReuseDetectedError, InvalidRefreshTokenError) as exc:
        _clear_auth_cookies(response, settings)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    _set_auth_cookies(
        response,
        refresh_token=result.refresh_token,
        csrf_token=result.csrf_token,
        settings=settings,
    )
    return TokenResponseSchema(
        access_token=result.access_token,
        expires_in=result.expires_in_seconds,
        csrf_token=result.csrf_token,
        user=_to_user_schema(result.user),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    _: None = Depends(verify_cookie_csrf_and_origin),
    db: Session = Depends(get_db),
) -> None:
    """Revoke current refresh session and clear auth cookies."""
    settings = get_settings()
    raw_refresh = request.cookies.get(settings.auth_cookie_name)
    _auth_service.logout(
        db,
        raw_refresh_token=raw_refresh,
        ip_address=get_client_ip(request),
    )
    _clear_auth_cookies(response, settings)


@router.get("/me", response_model=AuthUserSchema)
def get_me(current_user: User = Depends(get_current_active_user)) -> AuthUserSchema:
    """Return authenticated active user profile and roles."""
    return _to_user_schema(current_user)
