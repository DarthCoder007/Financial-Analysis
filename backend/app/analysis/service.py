"""Builds AnalysisReport: prices -> indicators -> technical score; news -> sentiment -> aggregate;
composite -> scenario probabilities (code), then narrative (LLM, guarded) or templates (fallback).
"""

import asyncio
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

import structlog
from sqlalchemy.exc import SQLAlchemyError

from app.analysis.chart import ChartView
from app.analysis.context import MarketContext, MarketContextLoader
from app.analysis.factors import (
    VALUATION_MEDIUM,
    VALUATION_SHORT,
    AdjustedTechnical,
    adjust_technical,
    bullish_factor,
    valuation_score,
)
from app.analysis.facts import (
    FactInputs,
    Narrative,
    all_fact_lines,
    build_facts,
    fdate,
    sentiment_label,
    session_note,
    structure_line,
    template_narrative,
    with_market_risk,
    with_note,
)
from app.analysis.invalidation import invalidation
from app.analysis.narrative import (
    CatalystNote,
    GuardRejectedError,
    Headline,
    render_context,
    write_narrative,
)
from app.analysis.repository import AnalysisRepository
from app.analysis.scoring import (
    SCENARIO_MEDIUM,
    SCENARIO_SHORT,
    SCENARIOS,
    SCORING_VERSION,
    ScenarioKind,
    ScenarioParams,
    aggregate_sentiment,
    composite,
    confidence_label,
    key_levels,
    scenario_probabilities,
    story_items,
    technical_score,
    uncertainty,
)
from app.core.config import Settings
from app.core.disclaimer import DISCLAIMER_VERSION, get_disclaimer
from app.core.errors import ProviderUnavailableError
from app.core.language import Localized, current_lang
from app.db.models import NewsItemRow
from app.domain.indicators.engine import SNAPSHOT_WARMUP, snapshot
from app.domain.periods import fetch_start, validate_interval_range
from app.domain.symbols import Symbol
from app.llm.budget import quota_blocked, quota_scope
from app.llm.client import LLMError, StructuredLLM
from app.macro.service import MacroService
from app.news.flow import NewsFlowService, flow_info, flow_line, story_item
from app.news.kap_detail import KapCatalyst, KapDetailService
from app.news.repository import NewsRepository
from app.news.service import NewsService
from app.news.stories import cluster
from app.schemas.analysis import (
    AnalysisReport,
    ChartStructureInfo,
    Horizon,
    KeyLevels,
    MarketRegime,
    ModelInfo,
    RelativeStrengthInfo,
    ReportCatalyst,
    Scenario,
    Scores,
    ScoringFactors,
    SectorStrengthInfo,
    SentimentDriver,
    SentimentSummary,
    SessionNoteInfo,
    TechnicalComponents,
    TechnicalSummary,
    TimeframeAlignmentInfo,
    ValuationInfo,
    VolumeInfo,
    WeeklyTrendInfo,
)
from app.schemas.common import Interval, Market, Range
from app.schemas.indicators import IndicatorSnapshot
from app.schemas.macro import MacroInfo
from app.sentiment.service import SentimentService
from app.services.indicator_service import INDICATOR_DECIMALS
from app.services.price_service import PriceService, price_decimals, provenance

log = structlog.get_logger(__name__)

FallbackReason = str  # Literal values documented on AnalysisReport.fallback_reason
_FALLBACK = {"refusal": "refusal", "budget": "budget_exhausted"}  # by LLMError.reason
_TRANSIENT = ("llm_error", "refusal", "guard_rejected", "budget_exhausted")
MAX_HEADLINES = 10
MAX_CATALYSTS = 3
CATALYST_TEXT = {
    "yeni_is_iliskisi": Localized("yeni iş ilişkisi", "new business relationship"),
    "temettu": Localized("temettü", "dividend"),
    "bedelsiz_sermaye": Localized("sermaye artırımı/azaltımı", "capital increase/decrease"),
    "bilanco": Localized("bilanço", "financial report"),
    "geri_alim": Localized("pay geri alımı", "share buyback"),
    "ortaklik_pay": Localized("ortaklık/pay işlemi", "partnership/share transaction"),
    "dava_ceza": Localized("dava/ceza", "lawsuit/penalty"),
    "diger": Localized("diğer", "other"),
}


@dataclass(frozen=True, slots=True)
class HorizonConfig:
    interval: Interval
    range: Range
    window_days: int
    half_life_days: float
    change_bars: int
    text: Localized
    interval_label: Localized
    scenario: ScenarioParams
    valuation_weight: float


HORIZONS: dict[Horizon, HorizonConfig] = {
    Horizon.SHORT: HorizonConfig(
        Interval.D1,
        Range.M6,
        window_days=14,
        half_life_days=4.0,
        change_bars=20,
        text=Localized("kısa vade (yaklaşık 1–2 hafta)", "short term (about 1–2 weeks)"),
        interval_label=Localized("günlük", "daily"),
        scenario=SCENARIO_SHORT,
        valuation_weight=VALUATION_SHORT,
    ),
    Horizon.MEDIUM: HorizonConfig(
        Interval.W1,
        Range.Y1,
        window_days=45,
        half_life_days=12.0,
        change_bars=12,
        text=Localized("orta vade (yaklaşık 1–3 ay)", "medium term (about 1–3 months)"),
        interval_label=Localized("haftalık", "weekly"),
        scenario=SCENARIO_MEDIUM,
        valuation_weight=VALUATION_MEDIUM,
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
        context: MarketContextLoader,
        kap_details: KapDetailService,
        news_flow: NewsFlowService,
        macro: MacroService,
        llm: StructuredLLM | None,
        settings: Settings,
        clock: Callable[[], datetime],
    ) -> None:
        self._prices = prices
        self._news = news
        self._repo = news_repo
        self._reports = reports
        self._sentiment = sentiment
        self._context = context
        self._kap_details = kap_details
        self._news_flow = news_flow
        self._macro = macro
        self._llm = llm
        self._settings = settings
        self._clock = clock
        self._locks: dict[tuple[str, str, str], asyncio.Lock] = {}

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
                lang=current_lang(),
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

    async def get_report(
        self, symbol: Symbol, horizon: Horizon, *, owner: str | None = None
    ) -> AnalysisReport:
        """`owner`: account or device asking; a new report counts against its daily AI limit
        (a stored one never does)."""
        key = (symbol.canonical, horizon.value, current_lang().value)
        if (hit := await self._stored(symbol, horizon)) is not None:
            return hit
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            if (hit := await self._stored(symbol, horizon)) is not None:
                return hit
            with quota_scope(owner):
                report = await self._build(symbol, horizon)
            if report.fallback_reason != "user_quota":  # the next reader may still have AI
                await self._store(report)
            return report

    async def prune(self) -> int:
        days = self._settings.analysis_retention_days
        return await self._reports.prune(self._clock() - timedelta(days=days))

    async def _stored(self, symbol: Symbol, horizon: Horizon) -> AnalysisReport | None:
        return (await self.current_reports([symbol.canonical], horizon)).get(symbol.canonical)

    async def _store(self, report: AnalysisReport) -> None:
        transient = report.fallback_reason in _TRANSIENT
        ttl = (
            self._settings.analysis_fallback_cache_ttl_seconds
            if transient
            else self._settings.analysis_cache_ttl_seconds
        )
        try:
            await self._reports.add(
                report, lang=current_lang(), expires_at=self._clock() + timedelta(seconds=ttl)
            )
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
        market, rows = await asyncio.gather(
            self._context.load(symbol, bars if cfg.interval is Interval.D1 else None),
            self._news_rows(symbol, since),
        )
        macro = await self._macro.context(symbol.market)  # on the index prices just loaded
        catalysts = await self._catalysts(rows)
        scored = [r for r in rows if r.sentiment_scored_at and r.sentiment_score is not None]
        material = [r for r in scored if r.sentiment_material]
        names = (symbol.code, frame.name or "")
        stories = await asyncio.to_thread(cluster, [story_item(r) for r in material], names=names)
        agg = replace(
            aggregate_sentiment(story_items(stories), now=now, half_life_days=cfg.half_life_days),
            material_count=len(material),
        )
        # all stored news, also beyond the number of rows read above: as on the radar
        flow = (await self._news_flow.flows([symbol.canonical])).get(symbol.canonical)

        adjusted = adjust_technical(
            tech, strength=market.strength, volume=market.volume, regime=market.regime
        )
        key_figures = market.fundamentals
        value = None
        if key_figures is not None:
            value = valuation_score(key_figures.pe, key_figures.pb, key_figures.not_meaningful)
        valuation = round(cfg.valuation_weight * (value or 0.0), 4)
        alignment = market.chart.alignment.kind if market.chart.alignment else None

        def combined(factor: float) -> float:
            return composite(adjusted.score, agg.score, valuation=valuation, bullish_factor=factor)

        comp = combined(bullish_factor(adjusted, market.regime, alignment))
        by_regime = combined(bullish_factor(adjusted, market.regime))
        alignment_effect = round(comp - by_regime, 4)
        unc = uncertainty(
            tech,
            agg.score,
            expects_news=not is_fund,
            bear_market=market.regime == "bear_volatile",
        )
        probs = scenario_probabilities(comp, unc, cfg.scenario)
        dominant: ScenarioKind = max(SCENARIOS, key=lambda k: probs[k])

        close = bars["close"]
        n = cfg.change_bars
        change = float(close.iloc[-1] / close.iloc[-1 - n] - 1) if len(close) > n else None
        last_t = bars.index[-1].to_pydatetime()
        display_name = frame.name or symbol.canonical
        stop = invalidation(
            close=snap.get("close"),
            atr=snap.get("atr14"),
            support=support,
            resistance=resistance,
            bullish=probs["bullish"],
            bearish=probs["bearish"],
            decimals=shown,
            currency=frame.currency or "",
            weekly=cfg.interval is Interval.W1,
            nav=frame.price_kind == "nav",
        )
        inputs = FactInputs(
            display_name=display_name,
            currency=frame.currency or "",
            is_fund=is_fund,
            interval_label=cfg.interval_label.get(),
            horizon_text=cfg.text.get(),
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
            adjusted=adjusted,
            benchmark_name=market.benchmark.name if market.benchmark else "",
            regime=market.benchmark.regime if market.benchmark else None,
            strength=market.strength,
            sector_name=market.sector.index.name.get() if market.sector else "",
            sector_strength=market.sector.strength if market.sector else None,
            volume=market.volume,
            fundamentals=key_figures if value is not None else None,
            valuation_effect=valuation,
            invalidation_condition=stop.condition if stop else None,
            chart=market.chart,
            alignment_effect=alignment_effect,
            regime_protection=round(by_regime - combined(1.0), 4),
            flow_line=flow_line(flow),
            catalyst_lines=tuple(
                f"KAP ({fdate(r.published_at)}): {c.impact_summary}"
                for r, c in catalysts
                if c.impact_summary
            ),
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
            sent_score=agg.score,
            market=market,
            invalidation_level=stop.level if stop else None,
            catalysts=catalysts,
            macro=macro,
        )

        note = session_note(
            market.strength,
            market.benchmark.name if market.benchmark else "",
            macro.index_session if macro else None,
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
                technical=adjusted.score, sentiment=agg.score, composite=comp, uncertainty=unc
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
            market_regime=_regime(market),
            factors=_factors(market, adjusted, value, valuation),
            timeframe_alignment=_alignment(market.chart, alignment_effect),
            chart_structures=_structures(market.chart, shown),
            catalysts=[
                ReportCatalyst(
                    id=r.id,
                    title=r.title,
                    url=r.url,
                    published_at=r.published_at,
                    importance=r.importance,
                    catalyst_type=c.catalyst_type,
                    impact_summary=c.impact_summary,
                )
                for r, c in catalysts
            ],
            news_flow=flow_info(flow),
            macro=macro,
            invalidation_level=stop.level if stop else None,
            invalidation_condition=stop.condition if stop else None,
            summary=narrative.summary,
            rationale=with_note(narrative.rationale, note),
            risks=with_market_risk(narrative.risks, inputs),
            mode="fallback" if reason else "llm",
            fallback_reason=reason,
            model=ModelInfo(
                llm=llm_model,
                prompt_version=prompt_version,
                sentiment_models=sorted({r.sentiment_model for r in scored if r.sentiment_model}),
                scoring_version=SCORING_VERSION,
            ),
            provenance=provenance(frame, bars, fetched_at),
            disclaimer=get_disclaimer(),
            disclaimer_version=DISCLAIMER_VERSION,
        )

    async def _news_rows(self, symbol: Symbol, since: datetime) -> list[NewsItemRow]:
        """Refresh the symbol's news and score what is new, within a time budget."""
        if symbol.market is Market.TEFAS:
            return []

        async def prepare() -> None:
            await self._news.ensure_fresh(symbol)
            await self._sentiment.score_symbol(symbol.canonical, since=since)
            await self._kap_details.ensure(symbol, since=since)

        try:
            await asyncio.wait_for(
                prepare(), timeout=self._settings.analysis_on_demand_timeout_seconds
            )
        except TimeoutError:
            log.info("analysis_news_prep_timeout", symbol=symbol.canonical)
        except Exception:
            log.exception("analysis_news_prep_failed", symbol=symbol.canonical)
        return await self._repo.items_for_symbol(symbol.canonical, since=since)

    async def _catalysts(
        self, rows: Sequence[NewsItemRow]
    ) -> list[tuple[NewsItemRow, KapCatalyst]]:
        """The most important disclosures of the window, newest first within an importance."""
        candidates = [r for r in rows if r.sentiment_material is not False]
        try:
            found = await self._kap_details.catalysts(candidates)
        except SQLAlchemyError:
            log.exception("analysis_catalysts_failed")
            return []
        ranked = sorted(
            (r for r in candidates if r.id in found), key=lambda r: r.published_at, reverse=True
        )
        ranked.sort(key=lambda r: (r.importance != "high", found[r.id].impact_summary is None))
        return [(r, found[r.id]) for r in ranked[:MAX_CATALYSTS]]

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
        sent_score: float | None,
        market: MarketContext,
        invalidation_level: float | None,
        catalysts: Sequence[tuple[NewsItemRow, KapCatalyst]],
        macro: MacroInfo | None,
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
                    "technical": inputs.technical,
                    "sentiment": sent_score,
                    "composite": inputs.composite,
                    "uncertainty": unc,
                },
                "trend": inputs.tech.trend_label,
                "momentum": inputs.tech.momentum_label,
                "volatility": inputs.tech.volatility_label,
                "support_levels": inputs.support,
                "resistance_levels": inputs.resistance,
                "market_regime": market.regime,
                "sector_index": f"BIST:{market.sector.index.code}" if market.sector else None,
                **_chart_computed(market.chart, inputs.price_decimals),
                "invalidation_level": invalidation_level,
            },
            facts=facts,
            news=[
                Headline(
                    id=r.id,
                    date=fdate(r.published_at),  # as the text would quote it
                    source=r.source_name,
                    title=r.title,
                    label=r.sentiment_label,
                )
                for r in headlines
            ],
            catalysts=[
                CatalystNote(
                    id=r.id,
                    date=fdate(r.published_at),
                    type=CATALYST_TEXT[c.catalyst_type].get(),
                    impact=c.impact_summary,
                )
                for r, c in catalysts
                if c.impact_summary
            ],
            macro=[*macro.facts, *(b.text for b in macro.bullets)] if macro else [],
        )
        try:
            result = await write_narrative(self._llm, self._settings, context)
        except LLMError as exc:
            log.warning("analysis_llm_failed", symbol=symbol.canonical, error=exc.message)
            if quota_blocked():
                return template(), None, None, "user_quota"
            return template(), None, None, _FALLBACK.get(exc.reason, "llm_error")
        except GuardRejectedError as exc:
            log.warning(
                "analysis_guard_rejected", symbol=symbol.canonical, problems=exc.problems[:10]
            )
            return template(), None, None, "guard_rejected"
        return result.narrative, result.model, result.prompt_version, None


def _regime(market: MarketContext) -> MarketRegime | None:
    benchmark = market.benchmark
    if benchmark is None or benchmark.regime is None:
        return None
    regime = benchmark.regime
    return MarketRegime(
        kind=regime.kind,
        benchmark=benchmark.symbol.canonical,
        benchmark_name=benchmark.name,
        as_of=regime.as_of,
        return_20d=regime.return_20d,
        volatility_percentile=regime.volatility_percentile,
    )


def _alignment(chart: ChartView, effect: float) -> TimeframeAlignmentInfo | None:
    a, n = chart.alignment, chart.session
    if a is None:
        return None
    w = a.weekly
    return TimeframeAlignmentInfo(
        kind=a.kind,
        as_of=a.as_of,
        weekly=WeeklyTrendInfo(
            as_of=w.as_of,
            direction=w.direction,
            price_vs_ema20=round(w.price_vs_ema20, 6),
            price_vs_sma50=None if w.price_vs_sma50 is None else round(w.price_vs_sma50, 6),
            ema20_slope_8w=round(w.slope, 6),
        ),
        daily=a.daily,
        effect=effect,
        session=None
        if n is None
        else SessionNoteInfo(as_of=n.as_of, vwap_distance=n.vwap_distance, momentum=n.momentum),
    )


def _structures(chart: ChartView, decimals: int) -> list[ChartStructureInfo]:
    return [
        ChartStructureInfo(
            kind=s.kind,
            direction=s.direction,
            day=s.day,
            since=s.since,
            basis=list(s.basis),
            level=None if s.level is None else round(s.level, decimals),
            level_name=s.level_name,
            volume_ratio=s.volume_ratio,
            volume_confirmed=s.volume_confirmed,
            text=structure_line(s, decimals),
        )
        for s in chart.structures
    ]


def _chart_computed(chart: ChartView, decimals: int) -> dict[str, object]:
    """The structured part of the chart for the narrative; its sentences are in the facts."""
    a = chart.alignment
    return {
        "timeframe_alignment": a.kind if a else None,
        "weekly_trend": a.weekly.direction if a else None,
        "daily_trend": a.daily if a else None,
        "chart_structures": [
            {
                "kind": s.kind,
                "direction": s.direction,
                "volume_confirmed": s.volume_confirmed,
                **({} if s.level is None else {"level": round(s.level, decimals)}),
            }
            for s in chart.structures
        ],
    }


def _factors(
    market: MarketContext, adjusted: AdjustedTechnical, value: float | None, valuation: float
) -> ScoringFactors:
    s, v, f = market.strength, market.volume, market.fundamentals
    strength = volume = key_figures = None
    if s is not None and market.benchmark is not None:
        strength = RelativeStrengthInfo(
            benchmark_name=market.benchmark.name,
            as_of=s.as_of,
            return_5d=round(s.return_5d, 6),
            return_20d=round(s.return_20d, 6),
            benchmark_5d=round(s.benchmark_5d, 6),
            benchmark_20d=round(s.benchmark_20d, 6),
            alpha_5d=round(s.alpha_5d, 6),
            alpha_20d=round(s.alpha_20d, 6),
            effect=adjusted.relative_strength,
        )
    if v is not None:
        confirmed = adjusted.score is not None and v.confirms(adjusted.score)
        volume = VolumeInfo(
            as_of=v.as_of,
            last=v.last,
            average_20d=round(v.average, 2),
            ratio=v.ratio,
            confirmation="weak" if v.level == "low" else "confirmed" if confirmed else "neutral",
            effect=adjusted.volume,
        )
    if f is not None and value is not None:
        key_figures = ValuationInfo(
            pe=f.pe,
            pb=f.pb,
            not_meaningful=f.not_meaningful,
            period=f.period,
            source=f.source,
            score=value,
            effect=valuation,
        )
    return ScoringFactors(
        technical_base=adjusted.base,
        regime_effect=adjusted.regime,
        relative_strength=strength,
        sector_relative_strength=_sector(market),
        volume=volume,
        valuation=key_figures,
    )


def _sector(market: MarketContext) -> SectorStrengthInfo | None:
    if market.sector is None:
        return None
    s = market.sector.strength
    return SectorStrengthInfo(
        benchmark=f"BIST:{market.sector.index.code}",
        benchmark_name=market.sector.index.name.get(),
        sector=market.sector.sector,
        as_of=s.as_of,
        return_5d=round(s.return_5d, 6),
        return_20d=round(s.return_20d, 6),
        benchmark_5d=round(s.benchmark_5d, 6),
        benchmark_20d=round(s.benchmark_20d, 6),
        alpha_5d=round(s.alpha_5d, 6),
        alpha_20d=round(s.alpha_20d, 6),
    )
