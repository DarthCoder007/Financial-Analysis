"""EODHD adapter (https://eodhd.com/financial-apis): prices; news uses the same client.

- Daily: `/eod` (end of day) plus today's bar from `/real-time` (15-20 minutes delayed). Weekly bars
  are aggregated from daily ones. Hourly: `/intraday`, published 2-3 hours after the close.
- `/eod` opens, highs and lows are raw, `/intraday` is raw: both are scaled with
  adjusted_close / close of their session.
- The documented exchange list has no Borsa Istanbul, so BIST is served only when
  EODHD_BIST_EXCHANGE names an exchange code.
- Errors: 401 bad key, 402 daily quota, 403 not in the plan, 404 unknown ticker, 429 per minute.
"""

from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

import httpx
import pandas as pd
import structlog

from app.core.errors import AppError, MarketNotSupportedError, SymbolNotFoundError
from app.domain.symbols import Symbol
from app.domain.us_names import US_NAMES
from app.providers.base import CURRENCY, OHLCV_COLUMNS, TIMEZONE, PriceFrame
from app.providers.frames import PRICE_COLUMNS, clip, ohlcv_frame, week_start, weekly_bars
from app.providers.licensed import LONG_PAUSE, MINUTE_QUOTA_PAUSE, Failure, LicensedClient
from app.schemas.common import Interval, Market

log = structlog.get_logger(__name__)

NAME = "eodhd"
BASE_URL = "https://eodhd.com/api"
QUOTE_DELAY_MINUTES = 20
# A larger gap between the quote's previous close and our last bar means a split happened today
# and the history is not adjusted for it yet.
MAX_CLOSE_MISMATCH = 0.2
US_MARKETS = frozenset({Market.NASDAQ, Market.NYSE})
_US_REGULAR = (time(9, 30), time(16, 0))


class EodhdClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        api_key: str,
        timeout_seconds: float,
        backoff_seconds: float = 0.5,
        bist_exchange: str = "",
    ) -> None:
        self._key = api_key
        self._bist_exchange = bist_exchange
        self.markets = US_MARKETS | {Market.BIST} if bist_exchange else US_MARKETS
        self.http = LicensedClient(
            http,
            name=NAME,
            base_url=BASE_URL,
            classify=self._classify,
            timeout_seconds=timeout_seconds,
            backoff_seconds=backoff_seconds,
        )

    def ticker(self, symbol: Symbol) -> str:
        if symbol.market not in self.markets:
            raise MarketNotSupportedError(f"eodhd does not serve market {symbol.market.value}")
        if symbol.market is Market.BIST:
            return f"{symbol.code}.{self._bist_exchange}"
        return f"{symbol.code.replace('.', '-')}.US"

    async def get(self, endpoint: str, path: str = "", **params: str | int) -> Any:
        return await self.http.get_json(
            f"/{endpoint}{path}",
            scope=f"{endpoint}{path}",  # what a 403 (not in the plan) pauses
            params={**params, "api_token": self._key, "fmt": "json"},
        )

    async def rows(
        self, endpoint: str, path: str = "", **params: str | int
    ) -> list[dict[str, Any]]:
        """A list response; free plans append rows that carry a warning instead of data."""
        body = await self.get(endpoint, path, **params)
        if not isinstance(body, list):
            raise self.http.unavailable("returned an unexpected payload")
        return [row for row in body if isinstance(row, dict)]

    def _classify(self, status: int, _body: Any) -> Failure | None:
        match status:
            case 200:
                return None
            case 404:
                return Failure(SymbolNotFoundError("eodhd: ticker not found"))
            case 402:
                return Failure(self.http.throttled("daily quota used up"), LONG_PAUSE)
            case 429:
                return Failure(self.http.throttled("rate limit reached"), MINUTE_QUOTA_PAUSE)
            case 401:
                return Failure(self.http.unavailable("rejected the API key"), LONG_PAUSE)
            case 403:
                error = self.http.unavailable("plan does not include this data")
                return Failure(error, LONG_PAUSE, scoped=True)
        return Failure(self.http.unavailable(f"returned HTTP {status}"))


class EodhdPriceProvider:
    name = NAME
    metered: ClassVar[bool] = True

    def __init__(
        self, client: EodhdClient, *, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._client = client
        self._clock = clock
        self._names: dict[str, str | None] = {}

    @property
    def markets(self) -> frozenset[Market]:
        return self._client.markets

    @property
    def available(self) -> bool:
        return self._client.http.available

    def supports(self, symbol: Symbol, interval: Interval) -> bool:
        # Intraday bars appear hours after the close: useless for a chart of the current day.
        fits = interval not in (Interval.M5, Interval.M15)
        return fits and symbol.market in self._client.markets

    def provider_symbol(self, symbol: Symbol) -> str:
        return self._client.ticker(symbol)

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        ticker = self.provider_symbol(symbol)
        if interval is Interval.H1:
            bars = await self._hourly(symbol, ticker, start, end)
        else:
            first = week_start(start) if interval is Interval.W1 else start
            bars = await self._daily(symbol, ticker, first, end)
            if interval is Interval.W1:
                bars = weekly_bars(bars)
        bars = clip(bars, start, end)[list(OHLCV_COLUMNS)]
        if bars.empty:
            raise SymbolNotFoundError(f"{symbol} has no data for the requested period")
        return PriceFrame(
            symbol=symbol,
            provider_symbol=ticker,
            bars=bars,
            currency=CURRENCY[symbol.market],
            exchange_timezone=TIMEZONE[symbol.market],
            source=self.name,
            delayed_minutes=None if interval is Interval.H1 else QUOTE_DELAY_MINUTES,
            adjusted=True,
            name=US_NAMES.get(symbol.canonical) or await self._name(ticker),
        )

    async def _eod(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        """Adjusted daily bars plus the factor `k` that was applied to them."""
        rows = await self._client.rows(
            "eod", f"/{ticker}", **{"from": start.isoformat(), "to": end.isoformat()}, period="d"
        )
        bars = ohlcv_frame(rows, "date", extra=["adjusted_close"])
        bars = bars[bars["volume"] != 0]  # flat filler days without trades
        k = (bars["adjusted_close"] / bars["close"]).where(bars["adjusted_close"] > 0, 1.0)
        return bars[PRICE_COLUMNS].mul(k, axis=0).assign(volume=bars["volume"], k=k)

    async def _daily(self, symbol: Symbol, ticker: str, start: date, end: date) -> pd.DataFrame:
        bars = await self._eod(ticker, start, end)
        zone = ZoneInfo(TIMEZONE[symbol.market])
        today = self._clock().astimezone(zone).date()
        if bars.empty or not bars.index[-1].date() < today <= end or today.weekday() >= 5:
            return bars
        try:
            quote = await self._client.get("real-time", f"/{ticker}")
        except AppError as exc:
            log.info("eodhd_quote_failed", ticker=ticker, error=exc.message)
            return bars
        return _with_quote(bars, quote, today, zone)

    async def _hourly(self, symbol: Symbol, ticker: str, start: date, end: date) -> pd.DataFrame:
        begin = datetime.combine(start, time(), UTC)
        stop = datetime.combine(end + timedelta(days=1), time(), UTC)
        rows = await self._client.rows(
            "intraday",
            f"/{ticker}",
            **{"from": int(begin.timestamp()), "to": int(stop.timestamp())},
            interval="1h",
        )
        bars = ohlcv_frame(rows, "timestamp")
        bars = bars[bars["volume"] > 0]
        local = pd.DatetimeIndex(bars.index).tz_convert(TIMEZONE[symbol.market])
        if symbol.market in US_MARKETS:
            opens, closes = _US_REGULAR
            regular = [opens <= t.time() < closes for t in local]
            bars, local = bars[regular], local[regular]
        if bars.empty:
            return bars
        # Adjusted like the daily bars; a session without an official close yet is already current.
        daily = await self._eod(ticker, start, end)
        sessions = local.tz_localize(None).normalize().tz_localize("UTC").as_unit("ns")
        k = daily["k"].reindex(sessions).fillna(1.0).to_numpy()
        return bars[PRICE_COLUMNS].mul(k, axis=0).assign(volume=bars["volume"])

    async def _name(self, ticker: str) -> str | None:
        """Company name, looked up once per ticker (price endpoints do not carry it)."""
        if ticker not in self._names:
            code, _, exchange = ticker.rpartition(".")
            try:
                found = await self._client.rows("search", f"/{code}", limit=10)
            except AppError:
                return None
            self._names[ticker] = next(
                (
                    str(r["Name"])
                    for r in found
                    if r.get("Code") == code and r.get("Exchange") == exchange and r.get("Name")
                ),
                None,
            )
        return self._names[ticker]


def _with_quote(bars: pd.DataFrame, quote: Any, today: date, zone: ZoneInfo) -> pd.DataFrame:
    """Appends today's bar from a live quote; unusable quotes ("NA" fields, old) are ignored."""
    if not isinstance(quote, dict):
        return bars
    live = ohlcv_frame([quote], "timestamp")
    try:
        previous = float(quote["previousClose"])
    except (KeyError, TypeError, ValueError):
        return bars
    if live.empty or pd.Timestamp(live.index[0]).tz_convert(zone).date() != today:
        return bars
    if abs(previous / float(bars["close"].iloc[-1]) - 1) > MAX_CLOSE_MISMATCH:
        return bars
    live.index = pd.DatetimeIndex([pd.Timestamp(today, tz="UTC")], name="t").as_unit("ns")
    return pd.concat([bars, live.assign(k=1.0)])
