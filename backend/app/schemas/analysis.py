"""AnalysisReport — the combined technical + news analysis contract (see CLAUDE.md §4.2)."""

import datetime as dt
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.common import DataProvenance, Market, StrictModel
from app.schemas.fundamentals import Ratio
from app.schemas.indicators import IndicatorSnapshot
from app.schemas.macro import MacroInfo
from app.schemas.news import CatalystType, NewsFlowInfo

ScenarioKind = Literal["bullish", "base", "bearish"]


class Horizon(StrEnum):
    SHORT = "short"  # ~1-2 weeks: daily bars, 14-day news window
    MEDIUM = "medium"  # ~1-3 months: weekly bars, 45-day news window


class Scenario(StrictModel):
    kind: ScenarioKind
    probability: float = Field(ge=0, le=1)
    thesis: str = Field(min_length=1)


class Scores(StrictModel):
    technical: float | None = Field(ge=-1, le=1)
    sentiment: float | None = Field(
        ge=-1, le=1, description="Null when there is no financially material news in the window."
    )
    composite: float = Field(ge=-1, le=1)
    uncertainty: float = Field(
        ge=0,
        le=1,
        description="Higher = less reliable inputs (missing data, high volatility, conflict).",
    )


class TechnicalComponents(StrictModel):
    trend: float | None
    momentum: float | None
    mean_reversion: float | None


class KeyLevels(StrictModel):
    support: list[float] = Field(description="Nearest first.")
    resistance: list[float] = Field(description="Nearest first.")


class TechnicalSummary(StrictModel):
    interval: Literal["1d", "1wk"]
    trend: Literal["up", "down", "sideways"]
    momentum: Literal["positive", "negative", "neutral"]
    volatility: Literal["low", "normal", "high"]
    components: TechnicalComponents
    key_levels: KeyLevels
    indicators: IndicatorSnapshot


class SentimentDriver(StrictModel):
    id: str = Field(description="NewsItem.id")
    title: str
    source_name: str
    published_at: datetime
    label: Literal["bullish", "neutral", "bearish"]
    score: float


class SentimentSummary(StrictModel):
    window_days: int
    half_life_days: float
    news_count: int = Field(description="Items tagged with the symbol in the window.")
    scored_count: int
    material_count: int = Field(description="Items judged financially material (used in S).")
    avg_score: float | None = Field(description="Shrunk, time-decayed weighted mean (= S).")
    label: Literal["bullish", "neutral", "bearish"] | None
    top_drivers: list[SentimentDriver]


class MarketRegime(StrictModel):
    """State of the benchmark index on its last completed session; not a forecast."""

    kind: Literal["bull", "sideways", "bear_volatile"]
    benchmark: str = Field(examples=["BIST:XU100", "NYSE:SPY"])
    benchmark_name: str = Field(examples=["BIST 100", "S&P 500"])
    as_of: datetime
    return_20d: float = Field(description="Ratio, last 20 sessions.")
    volatility_percentile: float = Field(
        ge=0, le=1, description="Rank of the index's ATR% within its last year."
    )


class RelativeStrengthInfo(StrictModel):
    """Returns of completed sessions against the benchmark index (ratios)."""

    benchmark_name: str
    as_of: datetime
    return_5d: float
    return_20d: float
    benchmark_5d: float
    benchmark_20d: float
    alpha_5d: float
    alpha_20d: float
    effect: float = Field(description="Change of the technical score.")


class SectorStrengthInfo(StrictModel):
    """Returns of completed sessions against the BIST sector index (ratios). Context only: it does
    not change the score."""

    benchmark: str = Field(examples=["BIST:XBANK"])
    benchmark_name: str = Field(examples=["BIST Banka", "BIST Banks"])
    sector: str = Field(description="Sector as İş Yatırım publishes it.", examples=["Bankacılık"])
    as_of: datetime
    return_5d: float
    return_20d: float
    benchmark_5d: float
    benchmark_20d: float
    alpha_5d: float
    alpha_20d: float


class VolumeInfo(StrictModel):
    as_of: datetime
    last: float
    average_20d: float
    ratio: float = Field(description="Volume of the last completed session / SMA20(volume).")
    confirmation: Literal["confirmed", "neutral", "weak"] = Field(
        description="'confirmed': at least 1.5 times the average in the direction of the score; "
        "'weak': thin session."
    )
    effect: float = Field(description="Change of the technical score.")


class ValuationInfo(StrictModel):
    """Published key figures of a BIST company."""

    pe: float | None
    pb: float | None
    not_meaningful: list[Ratio] = Field(description="Loss or above 40 (pe), negative equity (pb).")
    period: str | None
    source: str
    score: float = Field(ge=-1, le=1)
    effect: float = Field(description="Term of the composite score.")


class ScoringFactors(StrictModel):
    """Layers of the score on top of the chart; null when they do not apply or have no data."""

    technical_base: float | None = Field(
        ge=-1, le=1, description="Technical score before relative strength, volume and regime."
    )
    regime_effect: float = Field(description="Change of the technical score in a weak market.")
    relative_strength: RelativeStrengthInfo | None
    sector_relative_strength: SectorStrengthInfo | None = Field(
        default=None,
        description="BIST stocks against their sector index; null without a sector index with "
        "prices. Not part of the score.",
    )
    volume: VolumeInfo | None
    valuation: ValuationInfo | None


class WeeklyTrendInfo(StrictModel):
    """Finished weeks (Friday), built from the daily bars. Ratios."""

    as_of: datetime = Field(description="Friday of the last finished week.")
    direction: Literal["up", "down", "sideways"]
    price_vs_ema20: float
    price_vs_sma50: float | None = Field(description="Null before 50 finished weeks.")
    ema20_slope_8w: float = Field(description="Change of the weekly EMA20 over eight weeks.")


class SessionNoteInfo(StrictModel):
    """The session in progress when the report was made. Context only, never part of a score."""

    as_of: datetime
    vwap_distance: float | None = Field(description="last price / VWAP - 1")
    momentum: Literal["positive", "negative", "neutral"]


class TimeframeAlignmentInfo(StrictModel):
    """Weekly main trend against the daily chart (completed sessions)."""

    kind: Literal[
        "aligned_bullish",
        "aligned_bearish",
        "counter_trend_bounce",
        "pullback_in_uptrend",
        "mixed",
    ]
    as_of: datetime
    weekly: WeeklyTrendInfo
    daily: Literal["up", "down", "sideways"]
    effect: float = Field(
        le=0, description="Change of the composite score; a protective layer never raises it."
    )
    session: SessionNoteInfo | None = Field(
        description="Null while the market is closed, for funds and without loaded minute bars."
    )


class ChartStructureInfo(StrictModel):
    """A verifiable structure of the daily chart; not a forecast and not part of a score."""

    kind: Literal[
        "bullish_divergence",
        "bearish_divergence",
        "bollinger_squeeze",
        "squeeze_breakout_up",
        "squeeze_breakout_down",
        "support_retest",
        "support_breakdown",
        "resistance_breakout",
        "resistance_rejection",
    ]
    direction: Literal["bullish", "bearish", "neutral"]
    day: dt.date = Field(description="Session that completed it.")
    since: dt.date | None = Field(description="Older pivot of a divergence.")
    basis: list[Literal["rsi", "macd"]] = Field(description="Indicators that diverge.")
    level: float | None
    level_name: Literal["support", "resistance", "sma50", "ema200"] | None
    volume_ratio: float | None = Field(description="Volume of `day` / SMA20(volume).")
    volume_confirmed: bool
    text: str = Field(min_length=1, description="Turkish sentence written by code.")


class ReportCatalyst(StrictModel):
    """Important KAP disclosure in the news window."""

    id: str = Field(description="NewsItem.id")
    title: str
    url: str
    published_at: datetime
    importance: Literal["low", "medium", "high"]
    catalyst_type: CatalystType
    impact_summary: str | None = Field(
        description="One Turkish sentence from the disclosure's text; null when only its title is "
        "known."
    )


class ModelInfo(StrictModel):
    llm: str | None = Field(description="Model that wrote the narrative; null in fallback mode.")
    prompt_version: str | None
    sentiment_models: list[str] = Field(description="Models/rules that scored the news used.")
    scoring_version: str


class AnalysisReport(StrictModel):
    symbol: str
    market: Market
    name: str | None
    currency: str | None
    horizon: Horizon
    generated_at: datetime
    data_as_of: datetime | None = Field(description="Time of the last price bar used.")
    last_price: float | None
    dominant_scenario: ScenarioKind
    scenarios: list[Scenario] = Field(min_length=3, max_length=3)
    confidence: Literal["low", "medium", "high"] = Field(
        description="How clearly the dominant scenario stands out (its probability)."
    )
    scores: Scores
    technical_summary: TechnicalSummary
    sentiment_summary: SentimentSummary
    market_regime: MarketRegime | None = Field(description="Null for funds or without index data.")
    factors: ScoringFactors
    timeframe_alignment: TimeframeAlignmentInfo | None = Field(
        default=None, description="Null when the price history is too short."
    )
    chart_structures: list[ChartStructureInfo] = Field(
        default_factory=list, max_length=5, description="Most telling first."
    )
    catalysts: list[ReportCatalyst] = Field(max_length=3)
    news_flow: NewsFlowInfo | None = Field(
        default=None, description="Null without financially material news in the last 72 hours."
    )
    macro: MacroInfo | None = Field(
        default=None, description="Market-wide context; null when it is not available."
    )
    invalidation_level: float | None = Field(
        description="Price whose close invalidates the directional scenario (ATR and key levels)."
    )
    invalidation_condition: str | None = Field(
        examples=["318,50 ₺ altında günlük kapanış yükseliş senaryosunu geçersiz kılar"]
    )
    summary: str = Field(min_length=1)
    rationale: list[str] = Field(min_length=2, max_length=6)
    risks: list[str] = Field(min_length=1, max_length=5)
    mode: Literal["llm", "fallback"]
    fallback_reason: (
        Literal[
            "no_api_key",
            "llm_disabled",
            "llm_error",
            "refusal",
            "guard_rejected",
            "budget_exhausted",
            "user_quota",
        ]
        | None
    )
    model: ModelInfo
    provenance: DataProvenance
    disclaimer: str = Field(min_length=1)
    disclaimer_version: str

    @model_validator(mode="after")
    def _check_scenarios(self) -> "AnalysisReport":
        kinds = [s.kind for s in self.scenarios]
        if sorted(kinds) != sorted(["bullish", "base", "bearish"]):
            raise ValueError("scenarios must contain bullish, base and bearish exactly once")
        total = sum(s.probability for s in self.scenarios)
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"scenario probabilities must sum to 1.0 (got {total})")
        best = max(self.scenarios, key=lambda s: s.probability)
        if best.kind != self.dominant_scenario:
            raise ValueError("dominant_scenario must be the most probable scenario")
        if (self.mode == "fallback") != (self.fallback_reason is not None):
            raise ValueError("fallback_reason is set exactly when mode == 'fallback'")
        if (self.invalidation_level is None) != (self.invalidation_condition is None):
            raise ValueError("invalidation level and condition belong together")
        driver_ids = {d.id for d in self.sentiment_summary.top_drivers}
        if len(driver_ids) != len(self.sentiment_summary.top_drivers):
            raise ValueError("duplicate top_drivers")
        return self
