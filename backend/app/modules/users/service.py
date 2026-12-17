"""User & RBAC management service with Last-Admin protection and session revocation."""

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, joinedload

from app.modules.auth.audit import AuditService
from app.modules.auth.security import hash_password
from app.modules.auth.service import AuthService
from app.modules.users.models import ROLE_CODES, Role, User, UserRole


class LastAdminProtectionError(ValueError):
    """Raised when attempting to disable or demote the last active ADMIN user."""


class UserManagementService:
    """Manages users, activation status, and role assignments."""

    def list_users(self, db: Session) -> list[User]:
        return list(
            db.scalars(
                select(User)
                .options(joinedload(User.role_links).joinedload(UserRole.role))
                .order_by(User.id.asc())
            )
            .unique()
            .all()
        )

    def create_user(
        self,
        db: Session,
        *,
        email: str,
        username: str,
        password: str,
        role_codes: list[str],
        actor_user_id: int | None,
        ip_address: str = "127.0.0.1",
    ) -> User:
        normalized_email = email.strip().lower()
        normalized_username = username.strip()
        if not normalized_email or "@" not in normalized_email:
            raise ValueError("Valid email is required.")
        if not normalized_username:
            raise ValueError("Username is required.")
        if not role_codes:
            raise ValueError("At least one role is required.")

        normalized_roles = [r.strip().upper() for r in role_codes]
        for code in normalized_roles:
            if code not in ROLE_CODES:
                raise ValueError(f"Unsupported role: {code}")

        roles_by_code = {
            r.code: r
            for r in db.scalars(select(Role).where(Role.code.in_(normalized_roles))).all()
        }
        if len(roles_by_code) != len(set(normalized_roles)):
            raise ValueError("One or more roles are not seeded in database.")

        user = User(
            email=normalized_email,
            username=normalized_username,
            password_hash=hash_password(password),
            is_active=True,
            is_superuser=("ADMIN" in normalized_roles),
        )
        db.add(user)
        db.flush()

        for code in set(normalized_roles):
            db.add(UserRole(user_id=user.id, role_id=roles_by_code[code].id))

        AuditService.log_event(
            db,
            actor_user_id=actor_user_id,
            action="USER_CREATED",
            status="SUCCESS",
            target_type="user",
            target_id=str(user.id),
            ip_address=ip_address,
            details={"roles": sorted(set(normalized_roles))},
        )
        db.commit()
        return self._get_user_with_roles(db, user.id)

    def update_user_status(
        self,
        db: Session,
        *,
        user_id: int,
        is_active: bool,
        actor_user_id: int | None,
        ip_address: str = "127.0.0.1",
    ) -> User | None:
        user = self._get_user_with_roles(db, user_id)
        if user is None:
            return None

        if not is_active and "ADMIN" in user.role_codes and user.is_active:
            if self._count_other_active_admins(db, exclude_user_id=user.id) == 0:
                AuditService.log_event(
                    db,
                    actor_user_id=actor_user_id,
                    action="USER_DISABLED",
                    status="FAILURE",
                    target_type="user",
                    target_id=str(user.id),
                    ip_address=ip_address,
                    details={"reason": "last_active_admin"},
                )
                db.commit()
                raise LastAdminProtectionError("Cannot disable the last active ADMIN user.")

        user.is_active = is_active
        revoked_count = 0
        if not is_active:
            revoked_count = AuthService.revoke_all_user_sessions(db, user.id)

        AuditService.log_event(
            db,
            actor_user_id=actor_user_id,
            action="USER_ACTIVATED" if is_active else "USER_DISABLED",
            status="SUCCESS",
            target_type="user",
            target_id=str(user.id),
            ip_address=ip_address,
            details={"revoked_sessions": revoked_count},
        )
        db.commit()
        return self._get_user_with_roles(db, user.id)

    def assign_roles(
        self,
        db: Session,
        *,
        user_id: int,
        role_codes: list[str],
        actor_user_id: int | None,
        ip_address: str = "127.0.0.1",
    ) -> User | None:
        user = self._get_user_with_roles(db, user_id)
        if user is None:
            return None
        if not role_codes:
            raise ValueError("At least one role is required.")

        normalized_roles = sorted({r.strip().upper() for r in role_codes})
        for code in normalized_roles:
            if code not in ROLE_CODES:
                raise ValueError(f"Unsupported role: {code}")

        if "ADMIN" in user.role_codes and "ADMIN" not in normalized_roles and user.is_active:
            if self._count_other_active_admins(db, exclude_user_id=user.id) == 0:
                AuditService.log_event(
                    db,
                    actor_user_id=actor_user_id,
                    action="USER_ROLE_CHANGED",
                    status="FAILURE",
                    target_type="user",
                    target_id=str(user.id),
                    ip_address=ip_address,
                    details={"reason": "last_active_admin"},
                )
                db.commit()
                raise LastAdminProtectionError("Cannot remove ADMIN role from the last active ADMIN.")

        roles_by_code = {
            r.code: r
            for r in db.scalars(select(Role).where(Role.code.in_(normalized_roles))).all()
        }
        db.execute(delete(UserRole).where(UserRole.user_id == user.id))
        for code in normalized_roles:
            db.add(UserRole(user_id=user.id, role_id=roles_by_code[code].id))
        user.is_superuser = "ADMIN" in normalized_roles

        revoked_count = AuthService.revoke_all_user_sessions(db, user.id)
        AuditService.log_event(
            db,
            actor_user_id=actor_user_id,
            action="USER_ROLE_CHANGED",
            status="SUCCESS",
            target_type="user",
            target_id=str(user.id),
            ip_address=ip_address,
            details={"roles": normalized_roles, "revoked_sessions": revoked_count},
        )
        db.commit()
        return self._get_user_with_roles(db, user.id)

    @staticmethod
    def _count_other_active_admins(db: Session, *, exclude_user_id: int) -> int:
        count = db.scalar(
            select(func.count(User.id))
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, Role.id == UserRole.role_id)
            .where(
                Role.code == "ADMIN",
                User.is_active.is_(True),
                User.id != exclude_user_id,
            )
        )
        return int(count or 0)

    @staticmethod
    def _get_user_with_roles(db: Session, user_id: int) -> User | None:
        return db.scalar(
            select(User)
            .options(joinedload(User.role_links).joinedload(UserRole.role))
            .where(User.id == user_id)
        )
