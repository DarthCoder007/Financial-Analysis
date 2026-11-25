"""Which assets the directory lists, in their default order."""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from app.directory.leveraged import LEVERAGED
from app.domain.symbols import Symbol, parse_symbol
from app.domain.us_names import US_NAMES
from app.news.directory import BistDirectory
from app.news.tagger import US_ALIASES
from app.providers.tefas_provider import FundListing
from app.radar.universe import BIST30
from app.schemas.common import AssetType

US_STOCKS = Path(__file__).parents[1] / "data" / "us_stocks.json"


@dataclass(frozen=True, slots=True)
class Listing:
    symbol: Symbol
    name: str
    asset_type: AssetType
    aliases: tuple[str, ...] = ()
    fund: FundListing | None = None

    @property
    def code(self) -> str:
        return self.symbol.code


@cache
def us_stocks() -> tuple[Listing, ...]:
    """Largest market value first. A stock the rest of the app knows keeps its symbol and name."""
    known = {symbol.partition(":")[2]: symbol for symbol in US_NAMES}
    rows = json.loads(US_STOCKS.read_text(encoding="utf-8"))["stocks"]
    found: dict[str, Listing] = {}
    for row in rows:
        code = row["symbol"].partition(":")[2]
        symbol = known.get(code, row["symbol"])
        name = US_NAMES.get(symbol, row["name"])
        found.setdefault(
            code,
            Listing(parse_symbol(symbol), name, AssetType.STOCK, US_ALIASES.get(symbol, ())),
        )
    return tuple(found.values())


def bist_stocks(directory: BistDirectory) -> tuple[Listing, ...]:
    """BIST 30 first, then by code: every code of a company, because several can be traded."""
    aliases: dict[str, list[str]] = {}
    for phrase, tickers in directory.aliases.items():
        for ticker in tickers:
            aliases.setdefault(ticker, []).append(" ".join(phrase))
    rank = {code: i for i, code in enumerate(BIST30)}
    codes = sorted(directory.companies, key=lambda c: (rank.get(c, len(rank)), c))
    return tuple(
        Listing(
            parse_symbol(f"BIST:{code}"),
            directory.companies[code].title,
            AssetType.STOCK,
            tuple(aliases.get(code, ())),
        )
        for code in codes
    )


@cache
def leveraged_etfs() -> tuple[Listing, ...]:
    return tuple(
        Listing(parse_symbol(etf.symbol), etf.name, AssetType.ETF) for etf in LEVERAGED.values()
    )


def funds(rows: Iterable[FundListing]) -> tuple[Listing, ...]:
    return tuple(
        Listing(parse_symbol(f"TEFAS:{row.code}"), row.name, AssetType.FUND, fund=row)
        for row in rows
    )
