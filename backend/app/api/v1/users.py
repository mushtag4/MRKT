"""User & RBAC management REST API endpoints (ADMIN only)."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import get_client_ip, require_roles
from app.modules.users.models import User
from app.modules.users.service import LastAdminProtectionError, UserManagementService

router = APIRouter(prefix="/users", tags=["users"])
_service = UserManagementService()


class UserCreateSchema(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=8, max_length=255)
    roles: list[str] = Field(..., min_length=1)


class UserStatusUpdateSchema(BaseModel):
    is_active: bool


class UserRolesUpdateSchema(BaseModel):
    roles: list[str] = Field(..., min_length=1)


class UserViewSchema(BaseModel):
    id: int
    email: str
    username: str
    is_active: bool
    is_superuser: bool
    roles: list[str]
    created_at: datetime


def _to_schema(user: User) -> UserViewSchema:
    return UserViewSchema(
        id=user.id,
        email=user.email,
        username=user.username,
        is_active=user.is_active,
        is_superuser=user.is_superuser,
        roles=sorted(user.role_codes),
        created_at=user.created_at,
    )


@router.get("", response_model=list[UserViewSchema])
def list_users(
    _: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
) -> list[UserViewSchema]:
    return [_to_schema(u) for u in _service.list_users(db)]


@router.post("", response_model=UserViewSchema, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateSchema,
    request: Request,
    admin_user: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
) -> UserViewSchema:
    try:
        user = _service.create_user(
            db,
            email=payload.email,
            username=payload.username,
            password=payload.password,
            role_codes=payload.roles,
            actor_user_id=admin_user.id,
            ip_address=get_client_ip(request),
        )
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email or username already exists.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return _to_schema(user)


@router.patch("/{user_id}", response_model=UserViewSchema)
def update_user_status(
    user_id: int,
    payload: UserStatusUpdateSchema,
    request: Request,
    admin_user: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
) -> UserViewSchema:
    try:
        user = _service.update_user_status(
            db,
            user_id=user_id,
            is_active=payload.is_active,
            actor_user_id=admin_user.id,
            ip_address=get_client_ip(request),
        )
    except LastAdminProtectionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return _to_schema(user)


@router.put("/{user_id}/roles", response_model=UserViewSchema)
def assign_user_roles(
    user_id: int,
    payload: UserRolesUpdateSchema,
    request: Request,
    admin_user: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
) -> UserViewSchema:
    try:
        user = _service.assign_roles(
            db,
            user_id=user_id,
            role_codes=payload.roles,
            actor_user_id=admin_user.id,
            ip_address=get_client_ip(request),
        )
    except LastAdminProtectionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return _to_schema(user)
