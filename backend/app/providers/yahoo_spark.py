"""Yahoo Finance "spark": daily closes of up to 20 symbols per request (personal/research use only).

    GET https://query1.finance.yahoo.com/v7/finance/spark?symbols=THYAO.IS,AAPL&range=6mo&interval=1d
    (verified 2026-11-25; 21 symbols: 400; unknown symbols are missing in the answer)
    {"spark":{"result":[{"symbol":"THYAO.IS","response":[{"meta":{"currency":"TRY",
        "exchangeTimezoneName":"Europe/Istanbul","regularMarketPrice":...,"regularMarketTime":...,
        "regularMarketVolume":...},"timestamp":[...],
        "indicators":{"quote":[{"close":[...,null]}]}}]}]}}

During a session the last close can be null: the market price of the meta data replaces it. Closes
are adjusted for splits, not for dividends. Metals are the nearest COMEX futures contract.
"""

import asyncio
import math
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import structlog
from yfinance import exceptions as yf_exc
from yfinance.data import YfData

from app.core.errors import ProviderUnavailableError, RateLimitedError
from app.domain.symbols import Symbol
from app.providers.bulk import BulkSeries
from app.providers.yfinance_provider import YFinancePriceProvider

log = structlog.get_logger(__name__)

URL = "https://query1.finance.yahoo.com/v7/finance/spark"
MAX_SYMBOLS = 20
RATE_TICKERS = {
    "USD": "USDTRY=X",
    "EUR": "EURTRY=X",
    "GBP": "GBPTRY=X",
    "CHF": "CHFTRY=X",
    "XAU": "GC=F",
    "XAG": "SI=F",
}
_NAME = "yfinance"
_DETAILS = {"provider": _NAME}


def parse_spark(payload: Any) -> dict[str, BulkSeries]:
    """Raises ValueError when the answer is not a spark document."""
    spark = payload.get("spark") if isinstance(payload, dict) else None
    if not isinstance(spark, dict):
        raise ValueError("no spark document")
    found = {}
    for row in spark.get("result") or []:
        try:
            series = _series(row["response"][0])
        except (AttributeError, IndexError, KeyError, OverflowError, TypeError, ValueError):
            continue
        if series is not None:
            found[str(row["symbol"])] = series
    return found


def _series(response: dict[str, Any]) -> BulkSeries | None:
    meta = response["meta"]
    zone = ZoneInfo(str(meta.get("exchangeTimezoneName") or "UTC"))

    def day(timestamp: float) -> date:
        return datetime.fromtimestamp(timestamp, zone).date()

    stamps = response.get("timestamp") or []
    values = response["indicators"]["quote"][0].get("close") or []
    closes = {
        day(t): float(c)
        for t, c in zip(stamps, values, strict=False)
        if c is not None and math.isfinite(c) and c > 0
    }
    price, at = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
    if at is None:
        return None
    usable = price is not None and math.isfinite(price) and price > 0
    # A settled close of a later day is never replaced by an older market price.
    if usable and (not closes or day(at) >= max(closes)):
        closes[day(at)] = float(price)
    if not closes:
        return None
    volume = meta.get("regularMarketVolume")
    return BulkSeries(
        closes=tuple(sorted(closes.items())),
        at=datetime.fromtimestamp(at, UTC),
        currency=meta.get("currency"),
        volume=int(volume) if volume else None,
        source=_NAME,
    )


class YahooSpark:
    batch_size = MAX_SYMBOLS

    def __init__(self, *, timeout_seconds: float = 20.0) -> None:
        self._timeout = timeout_seconds
        self._ticker = YFinancePriceProvider().provider_symbol

    async def stocks(self, symbols: Sequence[Symbol]) -> dict[Symbol, BulkSeries]:
        by_ticker = {self._ticker(s): s for s in symbols}
        found = await self._load(list(by_ticker))
        return {by_ticker[t]: s for t, s in found.items() if t in by_ticker}

    async def rates(self) -> dict[str, BulkSeries]:
        found = await self._load(list(RATE_TICKERS.values()))
        return {code: found[t] for code, t in RATE_TICKERS.items() if t in found}

    async def _load(self, tickers: list[str]) -> dict[str, BulkSeries]:
        if not tickers:
            return {}
        try:
            payload = await asyncio.wait_for(
                asyncio.to_thread(self._fetch, tickers), timeout=self._timeout
            )
            return parse_spark(payload)
        except TimeoutError:
            raise ProviderUnavailableError("yfinance request timed out", details=_DETAILS) from None
        except yf_exc.YFRateLimitError:
            raise RateLimitedError("yfinance rate limit reached", details=_DETAILS) from None
        except Exception as exc:
            log.warning("yahoo_spark_error", tickers=len(tickers), error=repr(exc))
            raise ProviderUnavailableError("yfinance request failed", details=_DETAILS) from exc

    def _fetch(self, tickers: list[str]) -> Any:
        params = {"symbols": ",".join(tickers), "range": "6mo", "interval": "1d"}
        response = YfData().get(URL, params=params, timeout=self._timeout)
        if response.status_code != 200:
            raise ProviderUnavailableError(f"yfinance returned HTTP {response.status_code}")
        return response.json()
