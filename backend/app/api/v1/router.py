from fastapi import APIRouter

from app.api.v1 import (
    alerts,
    analysis,
    auth,
    backup,
    digest,
    directory,
    fundamentals,
    funds,
    health,
    indicators,
    meta,
    news,
    portfolio,
    price_alerts,
    prices,
    radar,
    search,
    watchlist,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(meta.router)
api_router.include_router(auth.router)
api_router.include_router(search.router)  # before the /assets/{symbol}/... routes
api_router.include_router(directory.router)  # likewise
api_router.include_router(prices.router)
api_router.include_router(indicators.router)
api_router.include_router(fundamentals.router)
api_router.include_router(funds.router)
api_router.include_router(news.router)
api_router.include_router(analysis.router)
api_router.include_router(watchlist.router)
api_router.include_router(portfolio.router)
api_router.include_router(radar.router)
api_router.include_router(alerts.router)
api_router.include_router(price_alerts.router)
api_router.include_router(digest.router)
api_router.include_router(backup.router)
