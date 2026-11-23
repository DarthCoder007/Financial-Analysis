"""Builds AnalysisReport: prices -> indicators -> technical score; news -> sentiment -> aggregate;
composite -> scenario probabilities (code), then narrative (LLM, guarded) or templates (fallback).
"""

import asyncio
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

import structlog
from sqlalchemy.exc import SQLAlchemyError

from app.analysis.facts import (
    FactInputs,
    Narrative,
    all_fact_lines,
    build_facts,
    sentiment_label,
    template_narrative,
)
from app.analysis.narrative import GuardRejectedError, Headline, render_context, write_narrative
from app.analysis.repository import AnalysisRepository
from app.analysis.scoring import (
    SCENARIO_MEDIUM,
    SCENARIO_SHORT,
    SCENARIOS,
    SCORING_VERSION,
    ScenarioKind,
    ScenarioParams,
    ScoredItem,
    aggregate_sentiment,
    composite,
    confidence_label,
    key_levels,
    scenario_probabilities,
    technical_score,
    uncertainty,
)
from app.core.config import Settings
from app.core.disclaimer import DISCLAIMER_VERSION, Lang, get_disclaimer
from app.core.errors import ProviderUnavailableError
from app.db.models import NewsItemRow
from app.domain.indicators.engine import SNAPSHOT_WARMUP, snapshot
from app.domain.periods import fetch_start, validate_interval_range
from app.domain.symbols import Symbol
from app.llm.client import LLMError, StructuredLLM
from app.news.repository import NewsRepository
from app.news.service import NewsService
from app.schemas.analysis import (
    AnalysisReport,
    Horizon,
    KeyLevels,
    ModelInfo,
    Scenario,
    Scores,
    SentimentDriver,
    SentimentSummary,
    TechnicalComponents,
    TechnicalSummary,
)
from app.schemas.common import Interval, Market, Range
from app.schemas.indicators import IndicatorSnapshot
from app.sentiment.service import SentimentService
from app.services.indicator_service import INDICATOR_DECIMALS
from app.services.price_service import PriceService, price_decimals, provenance

log = structlog.get_logger(__name__)

FallbackReason = str  # Literal values documented on AnalysisReport.fallback_reason
MAX_HEADLINES = 10


@dataclass(frozen=True, slots=True)
class HorizonConfig:
    interval: Interval
    range: Range
    window_days: int
    half_life_days: float
    change_bars: int
    text: str
    interval_label: str
    scenario: ScenarioParams


HORIZONS: dict[Horizon, HorizonConfig] = {
    Horizon.SHORT: HorizonConfig(
        Interval.D1,
        Range.M6,
        window_days=14,
        half_life_days=4.0,
        change_bars=20,
        text="kısa vade (yaklaşık 1–2 hafta)",
        interval_label="günlük",
        scenario=SCENARIO_SHORT,
    ),
    Horizon.MEDIUM: HorizonConfig(
        Interval.W1,
        Range.Y1,
        window_days=45,
        half_life_days=12.0,
        change_bars=12,
        text="orta vade (yaklaşık 1–3 ay)",
        interval_label="haftalık",
        scenario=SCENARIO_MEDIUM,
    ),
}


def display_decimals(price_kind: str, close: float | None, data_decimals: int) -> int:
    """Readable precision for levels and fact text: 2 for normal stock prices, 4 below 1.00,
    full NAV precision for funds (TEFAS publishes 6 decimals)."""
    if price_kind == "nav":
        return data_decimals
    return 4 if close is not None and abs(close) < 1 else 2


class AnalysisService:
    def __init__(
        self,
        *,
        prices: PriceService,
        news: NewsService,
        news_repo: NewsRepository,
        reports: AnalysisRepository,
        sentiment: SentimentService,
        llm: StructuredLLM | None,
        settings: Settings,
        clock: Callable[[], datetime],
    ) -> None:
        self._prices = prices
        self._news = news
        self._repo = news_repo
        self._reports = reports
        self._sentiment = sentiment
        self._llm = llm
        self._settings = settings
        self._clock = clock
        self._locks: dict[tuple[str, str], asyncio.Lock] = {}

    # ── stored reports ───────────────────────────────────
    async def current_reports(
        self, symbols: Sequence[str], horizon: Horizon = Horizon.SHORT
    ) -> dict[str, AnalysisReport]:
        """Still-valid stored reports by canonical symbol; never computes one."""
        try:
            reports = await self._reports.current(
                symbols,
                horizon,
                now=self._clock(),
                scoring_version=SCORING_VERSION,
                disclaimer_version=DISCLAIMER_VERSION,
            )
        except SQLAlchemyError:
            log.exception("analysis_load_failed")
            return {}
        if self._llm is not None and self._settings.analysis_llm_enabled:
            # The LLM has been configured since: do not keep serving template text.
            return {
                s: r
                for s, r in reports.items()
                if r.fallback_reason not in ("no_api_key", "llm_disabled")
            }
        return reports

    async def get_report(self, symbol: Symbol, horizon: Horizon) -> AnalysisReport:
        key = (symbol.canonical, horizon.value)
        if (hit := await self._stored(symbol, horizon)) is not None:
            return hit
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            if (hit := await self._stored(symbol, horizon)) is not None:
                return hit
            report = await self._build(symbol, horizon)
            await self._store(report)
            return report

    async def prune(self) -> int:
        days = self._settings.analysis_retention_days
        return await self._reports.prune(self._clock() - timedelta(days=days))

    async def _stored(self, symbol: Symbol, horizon: Horizon) -> AnalysisReport | None:
        return (await self.current_reports([symbol.canonical], horizon)).get(symbol.canonical)

    async def _store(self, report: AnalysisReport) -> None:
        transient = report.fallback_reason in ("llm_error", "refusal", "guard_rejected")
        ttl = (
            self._settings.analysis_fallback_cache_ttl_seconds
            if transient
            else self._settings.analysis_cache_ttl_seconds
        )
        try:
            await self._reports.add(report, expires_at=self._clock() + timedelta(seconds=ttl))
        except SQLAlchemyError:  # the caller still gets the report
            log.exception("analysis_store_failed", symbol=report.symbol)

    # ── build ────────────────────────────────────────────
    async def _build(self, symbol: Symbol, horizon: Horizon) -> AnalysisReport:
        cfg = HORIZONS[horizon]
        validate_interval_range(cfg.interval, cfg.range)
        now = self._clock()
        today = self._prices.today()
        frame, fetched_at = await self._prices.get_frame(
            symbol,
            cfg.interval,
            fetch_start(today, cfg.interval, cfg.range, SNAPSHOT_WARMUP),
            today,
        )
        bars = frame.bars
        if bars.empty:
            raise ProviderUnavailableError(f"No price data for {symbol.canonical}")
        decimals = price_decimals(frame)  # data precision (last_price, indicators)
        snap = snapshot(bars)
        tech = technical_score(snap, bars)
        shown = display_decimals(frame.price_kind, snap.get("close"), decimals)
        support, resistance = key_levels(bars, snap, decimals=shown)

        is_fund = symbol.market is Market.TEFAS
        since = now - timedelta(days=cfg.window_days)
        rows = [] if is_fund else await self._news_rows(symbol, since)
        scored = [r for r in rows if r.sentiment_scored_at and r.sentiment_score is not None]
        agg = aggregate_sentiment(
            [
                ScoredItem(
                    id=r.id,
                    published_at=r.published_at,
                    score=r.sentiment_score or 0.0,
                    confidence=r.sentiment_confidence or 0.0,
                    importance=r.importance,
                    material=bool(r.sentiment_material),
                )
                for r in scored
            ],
            now=now,
            half_life_days=cfg.half_life_days,
        )

        comp = composite(tech.score, agg.score)
        unc = uncertainty(tech, agg.score, expects_news=not is_fund)
        probs = scenario_probabilities(comp, unc, cfg.scenario)
        dominant: ScenarioKind = max(SCENARIOS, key=lambda k: probs[k])

        close = bars["close"]
        n = cfg.change_bars
        change = float(close.iloc[-1] / close.iloc[-1 - n] - 1) if len(close) > n else None
        last_t = bars.index[-1].to_pydatetime()
        display_name = frame.name or symbol.canonical
        inputs = FactInputs(
            display_name=display_name,
            currency=frame.currency or "",
            is_fund=is_fund,
            interval_label=cfg.interval_label,
            horizon_text=cfg.text,
            snap=snap,
            last_t=last_t,
            change_n=n,
            change_ratio=None if change is None or not math.isfinite(change) else change,
            price_decimals=shown,
            tech=tech,
            sentiment=agg,
            news_count=len(rows),
            window_days=cfg.window_days,
            support=support,
            resistance=resistance,
            composite=comp,
            probabilities=probs,
        )
        facts = build_facts(inputs)
        by_id = {r.id: r for r in rows}
        drivers = [by_id[i] for i in agg.drivers if i in by_id]

        narrative, llm_model, prompt_version, reason = await self._narrative(
            symbol,
            inputs,
            facts=all_fact_lines(facts),
            rows=rows,
            drivers=drivers,
            template=lambda: template_narrative(inputs, facts, dominant),
            dominant=dominant,
            unc=unc,
            tech_score=tech.score,
            sent_score=agg.score,
            support=support,
            resistance=resistance,
        )

        snap_out = {
            k: (None if v is None else round(v, INDICATOR_DECIMALS)) for k, v in snap.items()
        }
        if snap_out["close"] is not None:
            snap_out["close"] = round(snap_out["close"], decimals)
        return AnalysisReport(
            symbol=symbol.canonical,
            market=symbol.market,
            name=frame.name,
            currency=frame.currency,
            horizon=horizon,
            generated_at=now,
            data_as_of=last_t,
            last_price=snap_out["close"],
            dominant_scenario=dominant,
            scenarios=[
                Scenario(kind=k, probability=probs[k], thesis=narrative.theses[k])
                for k in SCENARIOS
            ],
            confidence=confidence_label(probs),
            scores=Scores(
                technical=tech.score, sentiment=agg.score, composite=comp, uncertainty=unc
            ),
            technical_summary=TechnicalSummary(
                interval=cfg.interval.value,
                trend=tech.trend_label,
                momentum=tech.momentum_label,
                volatility=tech.volatility_label,
                components=TechnicalComponents(
                    trend=tech.trend, momentum=tech.momentum, mean_reversion=tech.mean_reversion
                ),
                key_levels=KeyLevels(support=support, resistance=resistance),
                indicators=IndicatorSnapshot(t=last_t, **snap_out),
            ),
            sentiment_summary=SentimentSummary(
                window_days=cfg.window_days,
                half_life_days=cfg.half_life_days,
                news_count=len(rows),
                scored_count=len(scored),
                material_count=agg.material_count,
                avg_score=agg.score,
                label=sentiment_label(agg.score),
                top_drivers=[
                    SentimentDriver(
                        id=r.id,
                        title=r.title,
                        source_name=r.source_name,
                        published_at=r.published_at,
                        label=r.sentiment_label,
                        score=r.sentiment_score or 0.0,
                    )
                    for r in drivers
                ],
            ),
            summary=narrative.summary,
            rationale=narrative.rationale,
            risks=narrative.risks,
            mode="fallback" if reason else "llm",
            fallback_reason=reason,
            model=ModelInfo(
                llm=llm_model,
                prompt_version=prompt_version,
                sentiment_models=sorted({r.sentiment_model for r in scored if r.sentiment_model}),
                scoring_version=SCORING_VERSION,
            ),
            provenance=provenance(frame, bars, fetched_at),
            disclaimer=get_disclaimer(Lang.TR),
            disclaimer_version=DISCLAIMER_VERSION,
        )

    async def _news_rows(self, symbol: Symbol, since: datetime) -> list[NewsItemRow]:
        """Refresh the symbol's news and score what is new, within a time budget."""

        async def prepare() -> None:
            await self._news.ensure_fresh(symbol)
            await self._sentiment.score_symbol(symbol.canonical, since=since)

        try:
            await asyncio.wait_for(
                prepare(), timeout=self._settings.analysis_on_demand_timeout_seconds
            )
        except TimeoutError:
            log.info("analysis_news_prep_timeout", symbol=symbol.canonical)
        except Exception:
            log.exception("analysis_news_prep_failed", symbol=symbol.canonical)
        return await self._repo.items_for_symbol(symbol.canonical, since=since)

    async def _narrative(
        self,
        symbol: Symbol,
        inputs: FactInputs,
        *,
        facts: list[str],
        rows: list[NewsItemRow],
        drivers: list[NewsItemRow],
        template: Callable[[], Narrative],
        dominant: ScenarioKind,
        unc: float,
        tech_score: float | None,
        sent_score: float | None,
        support: list[float],
        resistance: list[float],
    ) -> tuple[Narrative, str | None, str | None, FallbackReason | None]:
        if not self._settings.analysis_llm_enabled:
            return template(), None, None, "llm_disabled"
        if self._llm is None:
            return template(), None, None, "no_api_key"

        headlines: list[NewsItemRow] = list(drivers)
        for r in rows:  # newest first; material items before noise
            if len(headlines) >= MAX_HEADLINES:
                break
            if r not in headlines and r.sentiment_material is not False:
                headlines.append(r)
        context = render_context(
            asset={
                "symbol": symbol.canonical,
                "name": inputs.display_name,
                "currency": inputs.currency,
                "horizon": inputs.horizon_text,
                "asset_type": "fund" if inputs.is_fund else "stock",
            },
            computed={
                "scenario_probabilities": inputs.probabilities,
                "dominant_scenario": dominant,
                "scores": {
                    "technical": tech_score,
                    "sentiment": sent_score,
                    "composite": inputs.composite,
                    "uncertainty": unc,
                },
                "trend": inputs.tech.trend_label,
                "momentum": inputs.tech.momentum_label,
                "volatility": inputs.tech.volatility_label,
                "support_levels": support,
                "resistance_levels": resistance,
            },
            facts=facts,
            news=[
                Headline(
                    id=r.id,
                    date=r.published_at.date().isoformat(),
                    source=r.source_name,
                    title=r.title,
                    label=r.sentiment_label,
                )
                for r in headlines
            ],
        )
        try:
            result = await write_narrative(self._llm, self._settings, context)
        except LLMError as exc:
            log.warning("analysis_llm_failed", symbol=symbol.canonical, error=exc.message)
            return template(), None, None, ("refusal" if exc.reason == "refusal" else "llm_error")
        except GuardRejectedError as exc:
            log.warning(
                "analysis_guard_rejected", symbol=symbol.canonical, problems=exc.problems[:10]
            )
            return template(), None, None, "guard_rejected"
        return result.narrative, result.model, result.prompt_version, None
