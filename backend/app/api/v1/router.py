from fastapi import APIRouter

from app.api.v1 import health, indicators, meta, news, prices

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(meta.router)
api_router.include_router(prices.router)
api_router.include_router(indicators.router)
api_router.include_router(news.router)
