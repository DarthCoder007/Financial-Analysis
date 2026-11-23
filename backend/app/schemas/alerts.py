from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import Market, StrictModel
from app.schemas.digest import MorningDigest
from app.schemas.price_alerts import PriceAlert
from app.schemas.radar import RadarDirection, RadarTrigger

AlertKind = Literal["radar", "negative_kap", "price_alert"]


class Alert(StrictModel):
    """Something worth a notification about a followed or held asset."""

    id: str = Field(description="Stable: the same alert keeps its id, a new one never reuses it.")
    kind: AlertKind
    symbol: str
    market: Market
    direction: RadarDirection
    triggers: list[RadarTrigger] = Field(description="Radar alerts only, otherwise empty.")
    title: str | None = Field(description="Title of the disclosure, otherwise null.")
    url: str | None = Field(description="Source of the disclosure, otherwise null.")
    at: datetime = Field(
        description="Radar: detection or priority rise. KAP: when it was scored. Price: when met."
    )
    in_watchlist: bool
    in_portfolio: bool
    price_alert: PriceAlert | None = Field(
        default=None, description="The user's own alert; only for kind 'price_alert'."
    )


class AlertPage(StrictModel):
    items: list[Alert] = Field(description="Newest first; last 24 hours.")
    digest: MorningDigest | None = Field(
        default=None, description="This morning's digest, while it is worth a notification."
    )
    disclaimer: str = Field(min_length=1)
