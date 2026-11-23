"""Twelve Data adapter (https://twelvedata.com/docs): US equities, real time.

- `/time_series` with adjust=all (splits and dividends). `end_date` is exclusive (checked against
  the live API), so one extra day is requested. At most 5000 rows per call.
- Weekly bars are aggregated from daily ones, so all providers agree on the week.
- Borsa Istanbul is end-of-day only (Grow plan), slower than yfinance: not served from here.
- Errors come as {"status": "error", "code", "message"}. Free plan: 8 credits/minute, 800/day.
"""

import re
from datetime import date, timedelta
from typing import Any, ClassVar

import httpx

from app.core.errors import AppError, MarketNotSupportedError, SymbolNotFoundError
from app.domain.symbols import Symbol
from app.domain.us_names import US_NAMES
from app.providers.base import CURRENCY, OHLCV_COLUMNS, TIMEZONE, PriceFrame
from app.providers.frames import clip, ohlcv_frame, week_start, weekly_bars
from app.providers.licensed import (
    LONG_PAUSE,
    MINUTE_QUOTA_PAUSE,
    NETWORK_PAUSE,
    Failure,
    LicensedClient,
)
from app.schemas.common import Interval, Market

NAME = "twelve_data"
BASE_URL = "https://api.twelvedata.com"
MAX_ROWS = 5000
_INTERVAL = {
    Interval.M5: "5min",
    Interval.M15: "15min",
    Interval.H1: "1h",
    Interval.D1: "1day",
    Interval.W1: "1day",
}
_DAILY_QUOTA = re.compile(r"\bfor the day\b|\bdaily\b", re.IGNORECASE)


class TwelveDataPriceProvider:
    name = NAME
    metered: ClassVar[bool] = True
    markets: ClassVar[frozenset[Market]] = frozenset({Market.NASDAQ, Market.NYSE})

    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        api_key: str,
        timeout_seconds: float,
        backoff_seconds: float = 0.5,
    ) -> None:
        self._headers = {"Authorization": f"apikey {api_key}"}
        self._names: dict[str, str | None] = {}
        self._http = LicensedClient(
            http,
            name=NAME,
            base_url=BASE_URL,
            classify=self._classify,
            timeout_seconds=timeout_seconds,
            backoff_seconds=backoff_seconds,
        )

    @property
    def available(self) -> bool:
        return self._http.available

    def supports(self, symbol: Symbol, interval: Interval) -> bool:
        return symbol.market in self.markets

    def provider_symbol(self, symbol: Symbol) -> str:
        if symbol.market not in self.markets:
            raise MarketNotSupportedError(
                f"twelve_data does not serve market {symbol.market.value}"
            )
        return symbol.code  # class shares keep the dot: BRK.B

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        ticker = self.provider_symbol(symbol)
        first = week_start(start) if interval is Interval.W1 else start
        body = await self._get(
            "/time_series",
            symbol,
            symbol=ticker,
            exchange=symbol.market.value,
            interval=_INTERVAL[interval],
            start_date=first.isoformat(),
            end_date=(end + timedelta(days=1)).isoformat(),
            outputsize=MAX_ROWS,
            timezone="UTC",  # intraday only; daily bars carry the session date
            order="ASC",
            adjust="all",
        )
        values = body.get("values")
        bars = ohlcv_frame(values if isinstance(values, list) else [], "datetime")
        if interval is Interval.W1:
            bars = weekly_bars(bars)
        bars = clip(bars, start, end)[list(OHLCV_COLUMNS)]
        if bars.empty:
            raise SymbolNotFoundError(f"{symbol} has no data for the requested period")
        meta = body.get("meta")
        meta = meta if isinstance(meta, dict) else {}
        return PriceFrame(
            symbol=symbol,
            provider_symbol=ticker,
            bars=bars,
            currency=meta.get("currency") or CURRENCY[symbol.market],
            exchange_timezone=meta.get("exchange_timezone") or TIMEZONE[symbol.market],
            source=self.name,
            delayed_minutes=0,
            adjusted=True,
            name=US_NAMES.get(symbol.canonical) or await self._name(symbol, ticker),
            realtime=True,
        )

    async def _get(self, path: str, scope: Symbol, **params: str | int) -> dict[str, Any]:
        body = await self._http.get_json(
            path, scope=f"{path}:{scope.canonical}", params=params, headers=self._headers
        )
        if not isinstance(body, dict):
            raise self._http.unavailable("returned an unexpected payload")
        return body

    async def _name(self, symbol: Symbol, ticker: str) -> str | None:
        """Company name, looked up once per symbol (time_series does not carry it)."""
        if symbol.canonical not in self._names:
            try:
                body = await self._get("/symbol_search", symbol, symbol=ticker, outputsize=30)
            except AppError:
                return None
            found = body.get("data")
            self._names[symbol.canonical] = next(
                (
                    str(r["instrument_name"])
                    for r in (found if isinstance(found, list) else [])
                    if isinstance(r, dict)
                    and r.get("symbol") == ticker
                    and r.get("exchange") == symbol.market.value
                    and r.get("instrument_name")
                ),
                None,
            )
        return self._names[symbol.canonical]

    def _classify(self, status: int, body: Any) -> Failure | None:
        error = body if isinstance(body, dict) and body.get("status") == "error" else None
        code = error.get("code") if error else status
        match code:
            case 200 if error is None:
                return None
            case 429:
                daily = error and _DAILY_QUOTA.search(str(error.get("message")))
                pause = LONG_PAUSE if daily else MINUTE_QUOTA_PAUSE
                return Failure(self._http.throttled("quota reached"), pause)
            case 400 | 404 | 414:
                return Failure(SymbolNotFoundError("twelve_data: no data for this symbol"))
            case 401:
                return Failure(self._http.unavailable("rejected the API key"), LONG_PAUSE)
            case 403:
                rejected = self._http.unavailable("plan does not include this symbol")
                return Failure(rejected, LONG_PAUSE, scoped=True)
        return Failure(self._http.unavailable(f"returned error {code}"), NETWORK_PAUSE)
