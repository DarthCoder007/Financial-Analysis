"""AnalysisReport — the combined technical + news analysis contract (see CLAUDE.md §4.2)."""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.common import DataProvenance, Market, StrictModel
from app.schemas.indicators import IndicatorSnapshot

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
    summary: str = Field(min_length=1)
    rationale: list[str] = Field(min_length=2, max_length=6)
    risks: list[str] = Field(min_length=1, max_length=5)
    mode: Literal["llm", "fallback"]
    fallback_reason: (
        Literal["no_api_key", "llm_disabled", "llm_error", "refusal", "guard_rejected"] | None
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
        driver_ids = {d.id for d in self.sentiment_summary.top_drivers}
        if len(driver_ids) != len(self.sentiment_summary.top_drivers):
            raise ValueError("duplicate top_drivers")
        return self
