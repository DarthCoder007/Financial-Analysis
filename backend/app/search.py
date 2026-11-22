"""Asset search: BIST (KAP company directory), TEFAS funds and the curated US universe.

- Matching is Turkish/diacritic-insensitive (`fold`): "turk hava" finds "TÜRK HAVA YOLLARI A.O.",
  "thy" finds THYAO through its brand alias.
- TEFAS has no public fund-list endpoint (probed 2026-11-22), so a verified seed list
  (`app/data/tefas_funds.json`, names straight from TEFAS) is searched, and an exact 3-character
  fund code that is not in the seed is looked up live through the price provider.
- Ranking: exact code > code prefix > alias > name prefix > word prefix > substring.
"""

import json
import math
import re
import time
from dataclasses import dataclass
from datetime import timedelta
from functools import cache
from pathlib import Path

import structlog

from app.core.errors import AppError
from app.domain.symbols import Symbol
from app.news.normalize import fold
from app.news.service import NewsService
from app.news.tagger import US_ALIASES
from app.schemas.common import AssetType, Interval, Market
from app.schemas.search import AssetSearchItem, AssetSearchResponse, MatchKind, SearchMarket
from app.services.price_service import PriceService

log = structlog.get_logger(__name__)

TEFAS_SEED = Path(__file__).parent / "data" / "tefas_funds.json"
_FUND_CODE = re.compile(r"^[A-Z0-9]{3}$")
DIRECTORY_RETRY_SECONDS = 300.0

# Display names for the curated US universe (same symbols the news tagger knows).
US_NAMES: dict[str, str] = {
    "NASDAQ:AAPL": "Apple Inc.",
    "NASDAQ:MSFT": "Microsoft Corporation",
    "NASDAQ:NVDA": "NVIDIA Corporation",
    "NASDAQ:GOOGL": "Alphabet Inc. (Class A)",
    "NASDAQ:AMZN": "Amazon.com Inc.",
    "NASDAQ:META": "Meta Platforms Inc.",
    "NASDAQ:TSLA": "Tesla Inc.",
    "NASDAQ:AVGO": "Broadcom Inc.",
    "NASDAQ:AMD": "Advanced Micro Devices Inc.",
    "NASDAQ:NFLX": "Netflix Inc.",
    "NASDAQ:INTC": "Intel Corporation",
    "NASDAQ:COST": "Costco Wholesale Corporation",
    "NASDAQ:ADBE": "Adobe Inc.",
    "NASDAQ:PEP": "PepsiCo Inc.",
    "NASDAQ:PLTR": "Palantir Technologies Inc.",
    "NYSE:BRK.B": "Berkshire Hathaway Inc. (Class B)",
    "NYSE:JPM": "JPMorgan Chase & Co.",
    "NYSE:KO": "The Coca-Cola Company",
    "NYSE:WMT": "Walmart Inc.",
    "NYSE:XOM": "Exxon Mobil Corporation",
    "NYSE:DIS": "The Walt Disney Company",
    "NYSE:BA": "The Boeing Company",
    "NYSE:ORCL": "Oracle Corporation",
    "NYSE:CRM": "Salesforce Inc.",
    "NYSE:NKE": "Nike Inc.",
    "NYSE:GS": "The Goldman Sachs Group Inc.",
    "NYSE:MS": "Morgan Stanley",
}

_MARKET_ORDER = {Market.BIST: 0, Market.TEFAS: 1, Market.NASDAQ: 2, Market.NYSE: 3}


@dataclass(frozen=True, slots=True)
class _Entry:
    symbol: str
    market: Market
    code: str
    name: str
    asset_type: AssetType
    aliases: tuple[str, ...] = ()


@cache
def tefas_seed() -> tuple[tuple[str, str], ...]:
    data = json.loads(TEFAS_SEED.read_text(encoding="utf-8"))
    return tuple((f["code"], f["name"]) for f in data["funds"])


def _market_ok(market: Market, wanted: SearchMarket) -> bool:
    if wanted == "ALL":
        return True
    if wanted == "GLOBAL":
        return market in (Market.NASDAQ, Market.NYSE)
    return market.value == wanted


def score(entry: _Entry, q: str, q_code: str) -> tuple[int, MatchKind] | None:
    """Higher is better; None = no match. `q` is folded, `q_code` is upper-case."""
    code = entry.code.upper()
    if code == q_code:
        return 100, "code"
    if code.startswith(q_code):
        return 80, "code"
    alias_hit = any(a == q or a.startswith(q) for a in entry.aliases)
    if alias_hit:
        return 70, "alias"
    name = fold(entry.name)
    if name.startswith(q):
        return 60, "name"
    if any(word.startswith(q) for word in name.split()):
        return 50, "name"
    if len(q) >= 3 and q in name:
        return 40, "name"
    return None


class AssetSearchService:
    def __init__(self, news: NewsService, prices: PriceService) -> None:
        self._news = news
        self._prices = prices
        self._live_funds: dict[str, str] = {}  # code -> name, from live lookups
        self._dir_attempt = -math.inf

    async def search(
        self, query: str, *, market: SearchMarket = "ALL", limit: int = 20
    ) -> AssetSearchResponse:
        q = " ".join(fold(query).split())
        q_code = query.strip().upper().removeprefix("BIST:").removeprefix("TEFAS:")
        if not q:
            return AssetSearchResponse(query=query, market=market, items=[])

        entries = [e for e in await self._entries() if _market_ok(e.market, market)]
        ranked: list[tuple[int, _Entry, MatchKind]] = []
        for entry in entries:
            hit = score(entry, q, q_code)
            if hit:
                ranked.append((hit[0], entry, hit[1]))

        # Live TEFAS check only when nothing already matches strongly ("THY" is THYAO's alias,
        # not a fund to look up) — it costs an outbound request.
        strong = any(points >= 70 for points, _, _ in ranked)
        if not strong and _market_ok(Market.TEFAS, market) and _FUND_CODE.match(q_code):
            known = {e.code for e in entries if e.market is Market.TEFAS}
            if q_code not in known:
                fund = await self._lookup_fund(q_code)
                if fund:
                    ranked.append((100, fund, "code"))

        ranked.sort(key=lambda r: (-r[0], _MARKET_ORDER[r[1].market], r[1].code))
        items = [
            AssetSearchItem(
                symbol=e.symbol,
                market=e.market,
                code=e.code,
                name=e.name,
                asset_type=e.asset_type,
                match=kind,
            )
            for _, e, kind in ranked[:limit]
        ]
        return AssetSearchResponse(query=query, market=market, items=items)

    async def _entries(self) -> list[_Entry]:
        directory = self._news.directory
        now = time.monotonic()
        if not directory.companies and now - self._dir_attempt > DIRECTORY_RETRY_SECONDS:
            self._dir_attempt = now
            await self._news.refresh_directory()  # best effort; a KAP outage leaves it empty
            directory = self._news.directory
        aliases: dict[str, list[str]] = {}
        for phrase, tickers in directory.aliases.items():
            for ticker in tickers:
                aliases.setdefault(ticker, []).append(" ".join(phrase))

        out: list[_Entry] = []
        for ticker, company in directory.companies.items():
            if ticker != company.tickers[0]:
                continue  # one row per company; secondary codes ("AKM") are not traded tickers
            out.append(
                _Entry(
                    symbol=f"BIST:{ticker}",
                    market=Market.BIST,
                    code=ticker,
                    name=company.title,
                    asset_type=AssetType.STOCK,
                    aliases=tuple(aliases.get(ticker, ())),
                )
            )
        funds = dict(tefas_seed()) | self._live_funds
        for code, name in funds.items():
            out.append(_Entry(f"TEFAS:{code}", Market.TEFAS, code, name, AssetType.FUND))
        for symbol, name in US_NAMES.items():
            mk, _, code = symbol.partition(":")
            out.append(
                _Entry(
                    symbol,
                    Market(mk),
                    code,
                    name,
                    AssetType.STOCK,
                    aliases=US_ALIASES.get(symbol, ()),
                )
            )
        return out

    async def _lookup_fund(self, code: str) -> _Entry | None:
        today = self._prices.today()
        try:
            frame, _ = await self._prices.get_frame(
                Symbol(Market.TEFAS, code), Interval.D1, today - timedelta(days=14), today
            )
        except AppError as exc:
            log.info("fund_lookup_miss", code=code, error=exc.code.value)
            return None
        name = frame.name or code
        self._live_funds[code] = name
        return _Entry(f"TEFAS:{code}", Market.TEFAS, code, name, AssetType.FUND)
