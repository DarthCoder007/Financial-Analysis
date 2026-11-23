"""Self-audit: compares past signals with the closes 5 and 10 sessions later.

The job is idempotent and only loads prices of symbols whose outcome can exist by now, so running it
again (a server that was off at night) costs nothing.
"""

import asyncio
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, timedelta

import pandas as pd
import structlog

from app.audit.repository import AuditRepository
from app.audit.rules import (
    HORIZONS,
    MIN_SAMPLES,
    Outcome,
    Sample,
    due_date,
    evaluate,
    regime_at,
    tally,
)
from app.core.disclaimer import get_disclaimer
from app.core.errors import AppError, RateLimitedError
from app.db.models import SignalOutcomeRow
from app.domain.indicators.engine import SNAPSHOT_WARMUP
from app.domain.market_hours import completed_bars, last_session
from app.domain.periods import fetch_start
from app.domain.symbols import Symbol, parse_symbol
from app.regime.rules import RegimeKind
from app.regime.service import BENCHMARKS
from app.schemas.audit import (
    AuditHorizon,
    AuditRegime,
    AuditStats,
    RadarPerformance,
    RegimeStats,
    ReportAudit,
    ScenarioStats,
    SetupStats,
)
from app.schemas.common import Interval, Market, Range
from app.schemas.radar import RadarSetup
from app.services.price_service import PriceService

log = structlog.get_logger(__name__)

LOOKBACK = timedelta(days=120)  # signals that never got a price are given up after this
SCAN_WINDOW = Range.M6  # what the radar scan loads: usually cached
LOAD_CONCURRENCY = 3
REGIMES: tuple[AuditRegime, ...] = ("bull", "sideways", "bear_volatile", "unknown")


class AuditService:
    def __init__(
        self,
        repo: AuditRepository,
        *,
        prices: PriceService,
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._prices = prices
        self._clock = clock
        self._lock = asyncio.Lock()
        self._ran_at: datetime | None = None

    # ── job ──────────────────────────────────────────────
    async def run(self) -> int:
        """Stores the outcomes that exist by now; returns how many are new."""
        async with self._lock:
            now = self._clock()
            due = await self._due(now)
            by_symbol: dict[str, list[tuple[Sample, int]]] = {}
            for sample, horizon in due:
                by_symbol.setdefault(sample.symbol, []).append((sample, horizon))
            symbols = {key: parse_symbol(key) for key in by_symbol}
            bars = await self._load(symbols.values(), now, SCAN_WINDOW)
            benchmarks = await self._benchmarks({symbols[k].market for k in bars}, now)
            outcomes = await asyncio.to_thread(_evaluate_all, by_symbol, bars, benchmarks)
            await self._repo.add(outcomes, now)
            self._ran_at = now
        log.info("signals_audited", due=len(due), symbols=len(symbols), stored=len(outcomes))
        return len(outcomes)

    async def _due(self, now: datetime) -> list[tuple[Sample, int]]:
        done = await self._repo.evaluated()
        return [
            (s, h)
            for s in await self._repo.samples(now - LOOKBACK)
            for h in HORIZONS
            if (s.source, s.source_id, s.at, h) not in done
            and due_date(s, h) <= last_session(s.market, now)
        ]

    async def _load(
        self, symbols: Iterable[Symbol], now: datetime, window: Range
    ) -> dict[str, pd.DataFrame]:
        """Daily bars of completed sessions; symbols without prices are missing (tried again)."""
        sem = asyncio.Semaphore(LOAD_CONCURRENCY)
        throttled: set[str] = set()

        async def load(symbol: Symbol) -> tuple[str, pd.DataFrame] | None:
            provider = self._prices.provider_name(symbol, Interval.D1, bulk=True)
            async with sem:
                if provider in throttled:
                    return None
                try:
                    return symbol.canonical, await self._daily(symbol, now, window)
                except RateLimitedError:
                    throttled.add(provider)
                except AppError as exc:
                    log.info("audit_prices_unavailable", symbol=symbol.canonical, code=exc.code)
            return None

        found = await asyncio.gather(*(load(s) for s in symbols))
        return dict(f for f in found if f is not None)

    async def _daily(self, symbol: Symbol, now: datetime, window: Range) -> pd.DataFrame:
        today = self._prices.today()
        start = fetch_start(today, Interval.D1, window, SNAPSHOT_WARMUP)
        frame, _ = await self._prices.get_frame(symbol, Interval.D1, start, today, bulk=True)
        return completed_bars(frame.bars.dropna(subset=["close"]), symbol.market, now)

    async def _benchmarks(
        self, markets: Iterable[Market], now: datetime
    ) -> dict[Market, pd.DataFrame]:
        wanted = {m: BENCHMARKS[m][0] for m in markets if m in BENCHMARKS}
        bars = await self._load(set(wanted.values()), now, Range.Y1)
        return {m: bars[s.canonical] for m, s in wanted.items() if s.canonical in bars}

    # ── read side ────────────────────────────────────────
    async def performance(self) -> RadarPerformance:
        now = self._clock()
        rows = await self._repo.outcomes()
        done = {(r.source, r.source_id, r.signal_at) for r in rows if r.horizon == HORIZONS[0]}
        waiting = [
            s
            for s in await self._repo.samples(now - LOOKBACK)
            if (s.source, s.source_id, s.at) not in done
        ]
        due = sorted(due_date(s, HORIZONS[0]) for s in waiting if s.source == "radar")
        radar = [r for r in rows if r.source == "radar"]
        reports = [r for r in rows if r.source == "report"]
        return RadarPerformance(
            horizons=[_radar_horizon(radar, h) for h in HORIZONS],
            reports=[_report_horizon(reports, h) for h in HORIZONS],
            pending_signals=len(due),
            pending_reports=len(waiting) - len(due),
            next_result_on=_next_result(due, now),
            since=min((r.signal_at for r in radar), default=None),
            evaluated_at=self._ran_at or await self._repo.last_evaluated_at(),
            min_samples=MIN_SAMPLES,
            disclaimer=get_disclaimer(),
        )


def _next_result(due: list[date], now: datetime) -> date | None:
    """Never in the past: a signal may wait for a price or a holiday."""
    return max(due[0], now.date()) if due else None


def _evaluate_all(
    by_symbol: Mapping[str, list[tuple[Sample, int]]],
    bars: Mapping[str, pd.DataFrame],
    benchmarks: Mapping[Market, pd.DataFrame],
) -> list[Outcome]:
    regimes: dict[tuple[Market, date], RegimeKind | None] = {}

    def regime(sample: Sample) -> RegimeKind | None:
        if sample.regime is not None or sample.source == "report":
            return sample.regime
        key = (sample.market, last_session(sample.market, sample.at))
        if key not in regimes:
            regimes[key] = regime_at(benchmarks.get(sample.market), sample.market, sample.at)
        return regimes[key]

    found = [
        evaluate(sample, bars[symbol]["close"], horizon, regime(sample))
        for symbol, samples in by_symbol.items()
        if symbol in bars
        for sample, horizon in samples
    ]
    return [o for o in found if o is not None]


def _directed(row: SignalOutcomeRow) -> tuple[bool, float]:
    """Hit and return in the direction of the signal."""
    return row.hit, -row.return_ratio if row.claim == "bearish" else row.return_ratio


def _stats(rows: Iterable[tuple[bool, float]]) -> AuditStats:
    t = tally(rows)
    return AuditStats(
        samples=t.samples,
        hits=t.hits,
        hit_rate=t.hit_rate,
        average_return=t.average_return,
        sufficient=t.sufficient,
    )


def _by_regime(
    rows: list[SignalOutcomeRow], value: Callable[[SignalOutcomeRow], tuple[bool, float]]
) -> list[RegimeStats]:
    return [
        RegimeStats(
            regime=kind, stats=_stats(value(r) for r in rows if (r.regime or "unknown") == kind)
        )
        for kind in REGIMES
    ]


def _radar_horizon(rows: list[SignalOutcomeRow], horizon: int) -> AuditHorizon:
    rows = [r for r in rows if r.horizon == horizon]
    return AuditHorizon(
        sessions=horizon,
        overall=_stats(_directed(r) for r in rows),
        by_setup=[
            SetupStats(setup=s, stats=_stats(_directed(r) for r in rows if s.value in r.setups))
            for s in RadarSetup
        ],
        by_regime=_by_regime(rows, _directed),
    )


def _plain(row: SignalOutcomeRow) -> tuple[bool, float]:
    return row.hit, row.return_ratio


def _report_horizon(rows: list[SignalOutcomeRow], horizon: int) -> ReportAudit:
    rows = [r for r in rows if r.horizon == horizon]
    return ReportAudit(
        sessions=horizon,
        overall=_stats(_plain(r) for r in rows),
        by_scenario=[
            ScenarioStats(scenario=c, stats=_stats(_plain(r) for r in rows if r.claim == c))
            for c in ("bullish", "base", "bearish")
        ],
        by_regime=_by_regime(rows, _plain),
    )
