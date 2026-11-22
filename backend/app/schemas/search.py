from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import AssetType, Market

SearchMarket = Literal["ALL", "BIST", "TEFAS", "GLOBAL"]
MatchKind = Literal["code", "name", "alias"]


class AssetSearchItem(BaseModel):
    symbol: str = Field(examples=["BIST:THYAO"])
    market: Market
    code: str = Field(examples=["THYAO"])
    name: str = Field(examples=["TÜRK HAVA YOLLARI A.O."])
    asset_type: AssetType
    match: MatchKind = Field(description="What matched the query: the code, the name or an alias.")


class AssetSearchResponse(BaseModel):
    query: str
    market: SearchMarket
    items: list[AssetSearchItem]
