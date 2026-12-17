"""Role seeding and Bootstrap Admin creation helpers (Phase 07 Step 2)."""

from dataclasses import dataclass

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.modules.auth.models import SecurityAuditLog
from app.modules.auth.security import hash_password
from app.modules.rules.models import BuyRule, DryRunOpportunity
from app.modules.users.models import Role, User, UserRole
from app.modules.wallets.models import SimulatedWallet

DEFAULT_ROLE_DEFINITIONS: tuple[tuple[str, str, str], ...] = (
    ("ADMIN", "Administrator", "Full system administration, user/role management, and audit logs."),
    ("OPERATOR", "Operator", "Manage own simulated wallets, buy rules, and dry-run evaluations."),
    ("ANALYST", "Analyst", "Read market data, monitoring details, and own opportunity views."),
    ("VIEWER", "Viewer", "Read market data and high-level monitoring overview only."),
)


@dataclass(frozen=True, slots=True)
class BootstrapAdminResult:
    """Result of creating or linking the bootstrap admin account."""

    user: User
    reassigned_wallets: int
    reassigned_rules: int
    reassigned_opportunities: int


def ensure_default_roles(db: Session) -> dict[str, Role]:
    """Ensure all four RBAC roles exist in the database."""
    roles: dict[str, Role] = {}
    for code, name, desc in DEFAULT_ROLE_DEFINITIONS:
        role = db.scalar(select(Role).where(Role.code == code))
        if role is None:
            role = Role(code=code, name=name, description=desc)
            db.add(role)
            db.flush()
        roles[code] = role
    return roles


def reassign_orphan_records_to_admin(
    db: Session, admin_user_id: int
) -> tuple[int, int, int]:
    """Assign any ownerless records (if present) to the bootstrap admin."""
    w_res = db.execute(
        update(SimulatedWallet)
        .where(SimulatedWallet.owner_user_id.is_(None))
        .values(owner_user_id=admin_user_id)
    )
    r_res = db.execute(
        update(BuyRule)
        .where(BuyRule.owner_user_id.is_(None))
        .values(owner_user_id=admin_user_id)
    )
    o_res = db.execute(
        update(DryRunOpportunity)
        .where(DryRunOpportunity.owner_user_id.is_(None))
        .values(owner_user_id=admin_user_id)
    )
    return int(w_res.rowcount or 0), int(r_res.rowcount or 0), int(o_res.rowcount or 0)


def create_bootstrap_admin(
    db: Session,
    *,
    email: str,
    username: str,
    plain_password: str,
    commit: bool = True,
) -> BootstrapAdminResult:
    """Create the initial ADMIN account using Argon2id hashing and bind any orphan rows."""
    normalized_email = email.strip().lower()
    normalized_username = username.strip()
    if not normalized_email or "@" not in normalized_email:
        raise ValueError("Valid email address is required.")
    if not normalized_username:
        raise ValueError("Username is required.")

    roles = ensure_default_roles(db)
    admin_role = roles["ADMIN"]

    existing_admin = db.scalar(
        select(User)
        .join(UserRole, UserRole.user_id == User.id)
        .where(UserRole.role_id == admin_role.id)
    )
    if existing_admin is not None:
        raise ValueError("An ADMIN user already exists; bootstrap is allowed once.")

    password_hash = hash_password(plain_password)
    user = User(
        email=normalized_email,
        username=normalized_username,
        password_hash=password_hash,
        is_active=True,
        is_superuser=True,
    )
    db.add(user)
    db.flush()

    db.add(UserRole(user_id=user.id, role_id=admin_role.id))
    db.add(
        SecurityAuditLog(
            actor_user_id=user.id,
            action="BOOTSTRAP_ADMIN_CREATED",
            target_type="user",
            target_id=str(user.id),
            status="SUCCESS",
            details_json='{"source":"cli_bootstrap"}',
        )
    )
    w_count, r_count, o_count = reassign_orphan_records_to_admin(db, user.id)
    db.flush()

    if commit:
        db.commit()
        db.refresh(user)

    return BootstrapAdminResult(
        user=user,
        reassigned_wallets=w_count,
        reassigned_rules=r_count,
        reassigned_opportunities=o_count,
    )
