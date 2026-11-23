"""Background jobs (APScheduler, in-process). Disabled in tests via SCHEDULER_ENABLED=false.

Note: with several API worker processes each would run its own scheduler; in production run the
scheduler in exactly one process (or a dedicated worker).
"""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.analysis.service import AnalysisService
from app.core.config import Settings
from app.news.service import NewsService
from app.radar.scanner import RadarScanner
from app.sentiment.service import SentimentService
from app.watchlist_refresh import WatchlistRefresher

log = structlog.get_logger(__name__)


def _safe(name: str, fn: Callable[[], Awaitable[Any]]) -> Callable[[], Awaitable[None]]:
    async def run() -> None:
        try:
            await fn()
        except Exception:
            log.exception("job_failed", job=name)

    return run


def build_scheduler(
    service: NewsService,
    settings: Settings,
    sentiment: SentimentService | None = None,
    analysis: AnalysisService | None = None,
    watchlist: WatchlistRefresher | None = None,
    radar: RadarScanner | None = None,
) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(
        timezone=UTC,
        job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 120},
    )
    now = datetime.now(UTC)
    scheduler.add_job(
        _safe("kap_directory", service.refresh_directory),
        "interval",
        hours=24,
        next_run_time=now,
        id="kap_directory",
    )
    scheduler.add_job(
        _safe("news_general", service.collect_general),
        "interval",
        minutes=settings.news_poll_minutes,
        next_run_time=now + timedelta(seconds=5),
        id="news_general",
    )
    scheduler.add_job(
        _safe("news_symbols", service.refresh_tracked),
        "interval",
        minutes=settings.news_symbol_refresh_minutes,
        next_run_time=now + timedelta(seconds=30),
        id="news_symbols",
    )
    scheduler.add_job(
        _safe("news_prune", service.prune),
        "interval",
        hours=24,
        next_run_time=now + timedelta(minutes=2),
        id="news_prune",
    )
    if sentiment is not None:
        scheduler.add_job(
            _safe("news_sentiment", sentiment.score_pending),
            "interval",
            minutes=settings.sentiment_poll_minutes,
            next_run_time=now + timedelta(seconds=60),
            id="news_sentiment",
        )
    if watchlist is not None:
        scheduler.add_job(
            _safe("watchlist_refresh", watchlist.run),
            "interval",
            minutes=settings.price_refresh_minutes,
            next_run_time=now + timedelta(seconds=15),
            id="watchlist_refresh",
        )
    if analysis is not None:
        scheduler.add_job(
            _safe("analysis_prune", analysis.prune),
            "interval",
            hours=24,
            next_run_time=now + timedelta(minutes=3),
            id="analysis_prune",
        )
    if radar is not None and settings.radar_enabled:
        scheduler.add_job(
            _safe("radar_scan", radar.run),
            "interval",
            minutes=settings.radar_scan_minutes,
            next_run_time=now + timedelta(seconds=90),  # after the first news and price jobs
            id="radar_scan",
        )
        scheduler.add_job(
            _safe("radar_prune", radar.prune),
            "interval",
            hours=24,
            next_run_time=now + timedelta(minutes=4),
            id="radar_prune",
        )
    return scheduler
