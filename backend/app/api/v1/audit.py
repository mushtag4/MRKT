"""Security Audit Logs REST API endpoint (ADMIN only)."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.dependencies import require_roles
from app.modules.auth.models import SecurityAuditLog
from app.modules.users.models import User

router = APIRouter(prefix="/audit-logs", tags=["audit-logs"])


class SecurityAuditLogSchema(BaseModel):
    id: int
    actor_user_id: int | None
    action: str
    target_type: str | None
    target_id: str | None
    status: str
    ip_address: str | None
    details_json: str
    created_at: datetime


@router.get("", response_model=list[SecurityAuditLogSchema])
def list_audit_logs(
    action: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _: User = Depends(require_roles("ADMIN")),
    db: Session = Depends(get_db),
) -> list[SecurityAuditLogSchema]:
    """Return recent security audit log entries (ADMIN only)."""
    conditions = []
    if action:
        conditions.append(SecurityAuditLog.action == action.strip().upper())

    stmt = select(SecurityAuditLog)
    if conditions:
        stmt = stmt.where(and_(*conditions))
    rows = list(
        db.scalars(stmt.order_by(SecurityAuditLog.id.desc()).limit(limit)).all()
    )
    return [
        SecurityAuditLogSchema(
            id=r.id,
            actor_user_id=r.actor_user_id,
            action=r.action,
            target_type=r.target_type,
            target_id=r.target_id,
            status=r.status,
            ip_address=r.ip_address,
            details_json=r.details_json,
            created_at=r.created_at,
        )
        for r in rows
    ]
