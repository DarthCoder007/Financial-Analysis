from fastapi import APIRouter

from app.api.v1 import (
    alerts,
    analysis,
    fundamentals,
    health,
    indicators,
    meta,
    news,
    portfolio,
    prices,
    radar,
    search,
    watchlist,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(meta.router)
api_router.include_router(search.router)  # before the /assets/{symbol}/... routes
api_router.include_router(prices.router)
api_router.include_router(indicators.router)
api_router.include_router(fundamentals.router)
api_router.include_router(news.router)
api_router.include_router(analysis.router)
api_router.include_router(watchlist.router)
api_router.include_router(portfolio.router)
api_router.include_router(radar.router)
api_router.include_router(alerts.router)
