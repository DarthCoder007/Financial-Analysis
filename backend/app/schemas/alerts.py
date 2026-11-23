from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import Market, StrictModel
from app.schemas.radar import RadarDirection, RadarTrigger

AlertKind = Literal["radar", "negative_kap"]


class Alert(StrictModel):
    """Something worth a notification about a followed or held asset."""

    id: str = Field(description="Stable: the same alert keeps its id, a new one never reuses it.")
    kind: AlertKind
    symbol: str
    market: Market
    direction: RadarDirection
    triggers: list[RadarTrigger] = Field(description="Radar alerts only, otherwise empty.")
    title: str | None = Field(description="Title of the disclosure; null for radar alerts.")
    url: str | None = Field(description="Source of the disclosure; null for radar alerts.")
    at: datetime = Field(description="Radar: detection or priority rise. KAP: when it was scored.")
    in_watchlist: bool
    in_portfolio: bool


class AlertPage(StrictModel):
    items: list[Alert] = Field(description="Newest first; last 24 hours.")
    disclaimer: str = Field(min_length=1)
