"""Scheduler job: evaluates the radar rules for the whole universe and stores the result.

Every run looks at the news of the last 24 hours. Prices are only reloaded while their market
trades (once after the close, then rarely); in between the last technical view is reused.
"""

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from datetime import datetime, timedelta

import structlog

from app.analysis.chart import chart_view
from app.analysis.context import layers
from app.core.config import Settings
from app.core.errors import AppError, RateLimitedError
from app.domain.indicators.engine import SNAPSHOT_WARMUP
from app.domain.market_hours import price_refresh_due
from app.domain.periods import fetch_start
from app.domain.symbols import Symbol
from app.llm.client import LLMError, StructuredLLM
from app.news.flow import NewsFlowService, about_one
from app.news.kap_detail import KapDetailService
from app.news.repository import NewsRepository
from app.news.stories import NewsFlow
from app.radar.repository import Evaluation, RadarRepository, ReconcileStats
from app.radar.rules import NEWS_WINDOW, Catalyst, TechnicalView, evaluate, technical_view
from app.radar.summaries import BATCH_SIZE, write_summaries
from app.regime.service import Benchmark, RegimeService
from app.schemas.common import Interval, Market, Range
from app.schemas.radar import RadarDirection
from app.services.price_service import PriceService

log = structlog.get_logger(__name__)

SCAN_CONCURRENCY = 3
_DIRECTION: dict[str, RadarDirection] = {"bullish": "bullish", "bearish": "bearish"}
VIEW_MAX_AGE = timedelta(hours=24)  # older technical views count as unknown


class RadarScanner:
    def __init__(
        self,
        repo: RadarRepository,
        *,
        universe: Iterable[Symbol],
        followed: Callable[[], Awaitable[list[Symbol]]],
        prices: PriceService,
        news_repo: NewsRepository,
        regimes: RegimeService,
        kap_details: KapDetailService,
        flow: NewsFlowService,
        llm: StructuredLLM | None,
        settings: Settings,
        name_for: Callable[[str], str | None],
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._universe = tuple(universe)
        self._followed = followed
        self._prices = prices
        self._news = news_repo
        self._regimes = regimes
        self._kap_details = kap_details
        self._flow = flow
        self._llm = llm if settings.radar_llm_enabled else None
        self._settings = settings
        self._name_for = name_for
        self._clock = clock
        self._views: dict[str, tuple[TechnicalView, datetime]] = {}  # symbol -> view, loaded at
        self._names: dict[str, str] = {}
        self._lock = asyncio.Lock()
        self.scanned_at: datetime | None = None
        self.universe_size = 0

    async def run(self) -> ReconcileStats:
        async with self._lock:
            symbols = {s.canonical: s for s in (*self._universe, *await self._followed())}
            self._views = {k: v for k, v in self._views.items() if k in symbols}
            loaded, failed = await self._load_views(list(symbols.values()))
            now = self._clock()
            flows = await self._flow.flows(symbols)
            catalysts = await self._catalysts(list(symbols), now, flows)
            evaluations = []
            for key, symbol in symbols.items():
                view = self._view(key, now)
                found = evaluate(view, catalysts.get(key, []))
                evaluations.append(Evaluation(symbol, self._name(key), view, found, flows.get(key)))
            stats = await self._repo.reconcile(evaluations, now)
            self.scanned_at, self.universe_size = now, len(symbols)
            written = await self._summaries()
        log.info(
            "radar_scanned",
            universe=len(symbols),
            loaded=loaded,
            failed=failed,
            created=stats.created,
            updated=stats.updated,
            ended=stats.ended,
            open=stats.open,
            summaries=written,
        )
        return stats

    async def prune(self) -> int:
        days = self._settings.radar_retention_days
        return await self._repo.prune(self._clock() - timedelta(days=days))

    # ── inputs ───────────────────────────────────────────
    def _view(self, key: str, now: datetime) -> TechnicalView | None:
        entry = self._views.get(key)
        return entry[0] if entry and now - entry[1] <= VIEW_MAX_AGE else None

    def _name(self, key: str) -> str | None:
        return self._name_for(key) or self._names.get(key)

    async def _load_views(self, symbols: list[Symbol]) -> tuple[int, int]:
        now = self._clock()
        due = []
        for s in symbols:
            entry = self._views.get(s.canonical)
            if price_refresh_due(s.market, now, entry[1] if entry else None):
                due.append(s)
        markets = {s.market for s in due}
        benchmarks = {m: await self._regimes.get(m) for m in markets}
        sem = asyncio.Semaphore(SCAN_CONCURRENCY)
        throttled: set[str] = set()  # providers that asked us to slow down

        async def load(symbol: Symbol) -> bool:
            async with sem:
                try:
                    provider = self._prices.provider_name(symbol, Interval.D1, bulk=True)
                    if provider in throttled:
                        return False
                    await self._load_view(symbol, benchmarks[symbol.market])
                except RateLimitedError:
                    throttled.add(provider)
                    return False
                except AppError as exc:
                    log.info("radar_price_failed", symbol=symbol.canonical, code=exc.code)
                    return False
                except Exception:  # one broken series must not end the scan
                    log.exception("radar_view_failed", symbol=symbol.canonical)
                    return False
            return True

        done = sum(await asyncio.gather(*(load(s) for s in due)))
        return done, len(due) - done

    async def _load_view(self, symbol: Symbol, benchmark: Benchmark | None) -> None:
        today = self._prices.today()
        # The window of the short-horizon analysis report, so both show the same technical score.
        frame, _ = await self._prices.get_frame(
            symbol,
            Interval.D1,
            fetch_start(today, Interval.D1, Range.M6, SNAPSHOT_WARMUP),
            today,
            refresh=True,
            bulk=True,
        )
        now = self._clock()
        strength = volume = None
        if symbol.market is not Market.TEFAS:
            strength, volume = layers(symbol, frame.bars, benchmark, now=now)
        regime = benchmark.regime if benchmark else None
        chart = await asyncio.to_thread(chart_view, frame.bars, symbol.market, now)
        view = await asyncio.to_thread(
            technical_view,
            frame.bars,
            now=now,
            strength=strength,
            volume=volume,
            regime=regime.kind if regime else None,
            benchmark_name=benchmark.name if benchmark else "",
            chart=chart,
        )
        self._views[symbol.canonical] = view, now
        if frame.name:
            self._names[symbol.canonical] = frame.name

    async def _catalysts(
        self, symbols: list[str], now: datetime, flows: dict[str, NewsFlow]
    ) -> dict[str, list[Catalyst]]:
        found: dict[str, list[Catalyst]] = {}
        stories = {
            (symbol, item.id): story.lead.id
            for symbol, flow in flows.items()
            for story in flow.stories
            for item in story.items
        }
        rows = await self._news.material_items(symbols, since=now - NEWS_WINDOW, until=now)
        mentions = await self._news.mention_counts([r.id for _, r in rows])
        details = await self._kap_details.extracted([r for _, r in rows])
        for symbol, r in rows:
            if not about_one(r.kind, mentions[r.id]):
                continue
            found.setdefault(symbol, []).append(
                Catalyst(
                    id=r.id,
                    kind=r.kind,
                    title=r.title,
                    url=r.url,
                    source_name=r.source_name,
                    published_at=r.published_at,
                    label=_DIRECTION.get(r.sentiment_label or "", "neutral"),
                    score=r.sentiment_score or 0.0,
                    importance=r.importance,
                    catalyst_type=details[r.id].catalyst_type if r.id in details else None,
                    impact=details[r.id].impact_summary if r.id in details else None,
                    story=stories.get((symbol, r.id)),
                )
            )
        return found

    # ── summaries ────────────────────────────────────────
    async def _summaries(self) -> int:
        if self._llm is None or not await self._llm.available():
            return 0  # the template texts stay
        pending = await self._repo.pending_summaries(self._settings.radar_llm_max_per_run)
        written = 0
        for i in range(0, len(pending), BATCH_SIZE):
            batch = pending[i : i + BATCH_SIZE]
            try:
                result = await write_summaries(self._llm, self._settings, batch)
            except LLMError as exc:
                log.warning("radar_summary_failed", error=exc.message, reason=exc.reason)
                if exc.outage:
                    break  # retry on the next scan
                await self._repo.save_summaries(batch, {}, "")
                continue
            await self._repo.save_summaries(batch, result.accepted, result.model)
            written += len(result.accepted)
        return written
