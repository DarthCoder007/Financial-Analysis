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


class HealthResponse(StrictModel):
    status: Literal["ok", "degraded"]
    app: str
    version: str
    env: str
    time: datetime
    providers: list[ProviderStatus]


class Disclaimer(StrictModel):
    lang: Lang
    version: str
    text: str
