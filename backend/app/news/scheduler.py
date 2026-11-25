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
from app.audit.service import AuditService
from app.auth.service import AuthService
from app.core.config import Settings
from app.digest.facts import TZ_TR
from app.digest.service import DigestService
from app.directory.service import DirectoryService
from app.macro.service import MacroService
from app.news.kap_detail import KapDetailService
from app.news.service import NewsService
from app.price_alerts import PriceAlertService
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
    price_alerts: PriceAlertService | None = None,
    digest: DigestService | None = None,
    kap_details: KapDetailService | None = None,
    audit: AuditService | None = None,
    macro: MacroService | None = None,
    auth: AuthService | None = None,
    directory: DirectoryService | None = None,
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
    if kap_details is not None and settings.kap_detail_enabled:
        scheduler.add_job(
            _safe("kap_details", kap_details.run),
            "interval",
            minutes=settings.kap_detail_poll_minutes,
            next_run_time=now + timedelta(seconds=75),  # after the first KAP refresh
            id="kap_details",
        )
    if watchlist is not None:
        refresh = watchlist.run

        async def refresh_then_check() -> None:
            try:
                await refresh()
            finally:
                if price_alerts is not None:
                    await price_alerts.check()  # on the prices just loaded

        scheduler.add_job(
            _safe("watchlist_refresh", refresh_then_check),
            "interval",
            minutes=settings.price_refresh_minutes,
            next_run_time=now + timedelta(seconds=15),
            id="watchlist_refresh",
        )
    if directory is not None and settings.directory_refresh_minutes > 0:
        scheduler.add_job(
            _safe("directory_refresh", directory.warm),
            "interval",
            minutes=settings.directory_refresh_minutes,
            next_run_time=now + timedelta(seconds=20),  # after the company directory
            id="directory_refresh",
        )
    if analysis is not None:
        scheduler.add_job(
            _safe("analysis_prune", analysis.prune),
            "interval",
            hours=24,
            next_run_time=now + timedelta(minutes=3),
            id="analysis_prune",
        )
    if price_alerts is not None:
        scheduler.add_job(
            _safe("price_alerts_prune", price_alerts.prune),
            "interval",
            hours=24,
            next_run_time=now + timedelta(minutes=5),
            id="price_alerts_prune",
        )
    if auth is not None:
        scheduler.add_job(
            _safe("auth_prune", auth.prune),
            "interval",
            hours=24,
            next_run_time=now + timedelta(minutes=7),
            id="auth_prune",
        )
    if digest is not None and settings.digest_enabled:
        # 09:30 is the first run that writes; the later ones catch up (see DigestService).
        scheduler.add_job(
            _safe("morning_digest", digest.run),
            "cron",
            day_of_week="mon-fri",
            hour="9-11",
            minute="*/10",
            timezone=TZ_TR,
            id="morning_digest",
        )
        scheduler.add_job(
            _safe("digest_prune", digest.prune),
            "interval",
            hours=24,
            next_run_time=now + timedelta(minutes=6),
            id="digest_prune",
        )
    if macro is not None and settings.macro_enabled:
        scheduler.add_job(
            _safe("macro_refresh", macro.refresh),
            "interval",
            minutes=settings.macro_refresh_minutes,
            next_run_time=now + timedelta(seconds=45),  # after the first general news
            id="macro_refresh",
        )
    if audit is not None:
        # After the last close (New York: 00:00-00:25 in Istanbul).
        scheduler.add_job(
            _safe("signal_audit", audit.run),
            "cron",
            hour=1,
            minute=15,
            timezone=TZ_TR,
            id="signal_audit",
        )
        # A server that was off at night: loads nothing when every outcome is already stored.
        scheduler.add_job(
            _safe("signal_audit_catch_up", audit.run),
            "date",
            run_date=now + timedelta(seconds=150),
            id="signal_audit_catch_up",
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
