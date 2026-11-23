import datetime as dt
from datetime import datetime

from pydantic import Field

from app.schemas.common import StrictModel


class DigestClose(StrictModel):
    """Close of the last US session."""

    symbol: str
    name: str
    close: float
    change_1d: float = Field(description="0.012 = +1.2%")
    session: dt.date
    followed: bool = Field(description="False: general market (index fund).")


class DigestDisclosure(StrictModel):
    symbol: str
    title: str
    url: str
    published_at: datetime


class MorningDigest(StrictModel):
    """What happened overnight around the assets one device follows or holds."""

    id: str = Field(description="Stable per day.", examples=["digest-2026-11-23"])
    date: dt.date
    bullets: list[str] = Field(min_length=1, max_length=3)
    closes: list[DigestClose]
    disclosures: list[DigestDisclosure] = Field(description="New KAP disclosures.")
    ai_generated: bool = Field(description="False: fixed wording, the LLM was not used.")
    generated_at: datetime


class DigestPage(StrictModel):
    digest: MorningDigest | None = Field(description="Newest digest (last 7 days) or null.")
    disclaimer: str = Field(min_length=1)
