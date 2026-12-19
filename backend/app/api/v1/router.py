"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1.audit import router as audit_router
from app.api.v1.auth import router as auth_router
from app.api.v1.fx import router as fx_router
from app.api.v1.health import router as health_router
from app.api.v1.listings import router as listings_router
from app.api.v1.monitoring import router as monitoring_router
from app.api.v1.opportunities import router as opportunities_router
from app.api.v1.pricing import router as pricing_router
from app.api.v1.telegram_monitoring import router as telegram_monitoring_router
from app.api.v1.ton_wallets import router as ton_wallets_router
from app.api.v1.users import router as users_router

api_v1_router = APIRouter()
api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(audit_router)
api_v1_router.include_router(health_router)
api_v1_router.include_router(listings_router)
api_v1_router.include_router(pricing_router)
api_v1_router.include_router(monitoring_router)
api_v1_router.include_router(telegram_monitoring_router)
api_v1_router.include_router(opportunities_router)
api_v1_router.include_router(ton_wallets_router)
api_v1_router.include_router(fx_router)
