import datetime as dt
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.core.disclaimer import Lang
from app.schemas.common import Market, StrictModel


class ProviderStatus(StrictModel):
    name: str
    kind: Literal["price", "news", "fund", "llm"]
    markets: list[Market] = Field(default_factory=list)
    status: Literal["configured", "not_configured", "degraded"]


class NewsSourceStatus(StrictModel):
    source: str = Field(examples=["bloomberght", "kap", "kap:BIST:THYAO"])
    last_attempt_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    last_error_at: datetime | None
    items_seen: int = Field(description="Items returned by the last successful fetch.")
    items_new: int = Field(
        description="Items stored (not duplicates) by the last successful fetch."
    )


class LLMBudgetStatus(StrictModel):
    """Use of the daily LLM budget; when it is used up, texts come from templates."""

    date: dt.date = Field(description="Calendar day in Türkiye.")
    used_usd: float = Field(description="Estimated from the billed tokens and list prices.")
    limit_usd: float
    calls: int
    max_calls: int
    budget_exhausted: bool
    resets_at: datetime


class HealthResponse(StrictModel):
    status: Literal["ok", "degraded"]
    app: str
    version: str
    env: str
    time: datetime
    providers: list[ProviderStatus]
    scheduler_running: bool
    news_sources: list[NewsSourceStatus]
    llm_budget: LLMBudgetStatus | None = Field(
        default=None, description="null when the counter cannot be read."
    )


class Disclaimer(StrictModel):
    lang: Lang
    version: str
    text: str
