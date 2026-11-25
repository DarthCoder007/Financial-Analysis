from datetime import date, datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import StrictModel


class MacroBullet(StrictModel):
    section: Literal["tr", "us"] = Field(description="Türkiye or the USA.")
    text: str = Field(min_length=1, description="One or two Turkish sentences.")


class MacroHeadlineInfo(StrictModel):
    """Headline of a trusted economy feed about a rate decision or an inflation release."""

    id: str = Field(description="NewsItem.id")
    category: Literal["tcmb_faiz", "tuik_enflasyon", "fed_faiz"]
    title: str
    source_name: str
    url: str
    published_at: datetime


class MacroInfo(StrictModel):
    """State of the markets as a whole when the report was written; not a forecast."""

    as_of: datetime = Field(description="When the inputs were last checked.")
    bullets: list[MacroBullet] = Field(max_length=2)
    facts: list[str] = Field(description="Index moves and USD/TRY, computed by code.")
    headlines: list[MacroHeadlineInfo]
    index_session: date | None = Field(
        default=None, description="Session the moves of the market's own index end on."
    )
    mode: Literal["llm", "template"]
