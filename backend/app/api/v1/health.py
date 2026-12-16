"""Health check endpoint."""

from datetime import datetime, timezone

from fastapi import APIRouter

from app.core.config import get_settings
from app.core.database import check_database_health
from app.core.redis import check_redis_health

router = APIRouter(tags=["health"])


@router.get("/health")
def health_check() -> dict:
    """Return service and dependency health status."""
    settings = get_settings()
    db_status = check_database_health()
    redis_status = check_redis_health()
    overall = "ok" if db_status == "ok" and redis_status == "ok" else "degraded"

    return {
        "status": overall,
        "service": settings.app_name,
        "environment": settings.app_env,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "checks": {
            "database": db_status,
            "redis": redis_status,
        },
    }
