"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1.health import router as health_router
from app.api.v1.listings import router as listings_router
from app.api.v1.monitoring import router as monitoring_router
from app.api.v1.opportunities import router as opportunities_router
from app.api.v1.pricing import router as pricing_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(listings_router)
api_v1_router.include_router(pricing_router)
api_v1_router.include_router(monitoring_router)
api_v1_router.include_router(opportunities_router)
