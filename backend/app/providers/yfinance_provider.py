"""Yahoo Finance adapter (development data source; personal/research use only).

Symbol mapping: BIST:THYAO -> THYAO.IS, NASDAQ:AAPL -> AAPL, NYSE:BRK.B -> BRK-B.
"""

import asyncio
from datetime import date, timedelta
from typing import Any, ClassVar

import pandas as pd
import structlog
import yfinance as yf
from tenacity import (
    AsyncRetrying,
    retry_if_not_exception_type,
    stop_after_attempt,
    wait_exponential,
)
from yfinance import exceptions as yf_exc

from app.core.errors import (
    MarketNotSupportedError,
    ProviderUnavailableError,
    RateLimitedError,
    SymbolNotFoundError,
)
from app.domain.symbols import Symbol
from app.providers.base import OHLCV_COLUMNS, PriceFrame
from app.schemas.common import Interval, Market

log = structlog.get_logger(__name__)

_YF_INTERVAL: dict[Interval, str] = {Interval.H1: "1h", Interval.D1: "1d", Interval.W1: "1wk"}
_DEFAULT_CURRENCY: dict[Market, str] = {
    Market.BIST: "TRY",
    Market.NASDAQ: "USD",
    Market.NYSE: "USD",
}
_DEFAULT_TZ: dict[Market, str] = {
    Market.BIST: "Europe/Istanbul",
    Market.NASDAQ: "America/New_York",
    Market.NYSE: "America/New_York",
}
# Yahoo serves BIST with a 15-minute delay; US quotes are near real time.
_DELAY_MINUTES: dict[Market, int] = {Market.BIST: 15, Market.NASDAQ: 0, Market.NYSE: 0}
_FINAL_ERRORS = (
    yf_exc.YFRateLimitError,
    yf_exc.YFPricesMissingError,
    yf_exc.YFTzMissingError,
    yf_exc.YFTickerMissingError,
)


class YFinancePriceProvider:
    name = "yfinance"
    markets: ClassVar[frozenset[Market]] = frozenset({Market.BIST, Market.NASDAQ, Market.NYSE})

    def __init__(self, *, timeout_seconds: float = 20.0, attempts: int = 3) -> None:
        self._timeout = timeout_seconds
        self._attempts = attempts

    def supports(self, symbol: Symbol, interval: Interval) -> bool:
        return symbol.market in self.markets and interval in _YF_INTERVAL

    def provider_symbol(self, symbol: Symbol) -> str:
        match symbol.market:
            case Market.BIST:
                return f"{symbol.code}.IS"
            case Market.NASDAQ | Market.NYSE:
                return symbol.code.replace(".", "-")
        raise MarketNotSupportedError(f"yfinance does not serve market {symbol.market.value}")

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        ticker = self.provider_symbol(symbol)
        try:
            raw, meta = await self._download_with_retry(ticker, interval, start, end)
        except TimeoutError:
            raise ProviderUnavailableError(
                "yfinance request timed out", details={"provider": self.name}
            ) from None
        except yf_exc.YFRateLimitError:
            raise RateLimitedError(
                "Upstream data provider rate limit reached, retry later",
                details={"provider": self.name},
            ) from None
        except (yf_exc.YFPricesMissingError, yf_exc.YFTzMissingError, yf_exc.YFTickerMissingError):
            raise SymbolNotFoundError(f"{symbol} not found") from None
        except Exception as exc:
            log.warning("yfinance_error", ticker=ticker, error=repr(exc))
            raise ProviderUnavailableError(
                "yfinance request failed", details={"provider": self.name}
            ) from exc

        if raw.empty:
            raise SymbolNotFoundError(
                f"{symbol} not found or has no data for the requested period",
                details={"provider_symbol": ticker},
            )

        return PriceFrame(
            symbol=symbol,
            provider_symbol=ticker,
            bars=_normalize(raw, interval),
            currency=meta.get("currency") or _DEFAULT_CURRENCY.get(symbol.market),
            exchange_timezone=meta.get("exchangeTimezoneName") or _DEFAULT_TZ.get(symbol.market),
            source=self.name,
            delayed_minutes=_DELAY_MINUTES.get(symbol.market),
            adjusted=True,
            name=meta.get("longName") or meta.get("shortName"),
            price_kind="ohlcv",
        )

    async def _download_with_retry(
        self, ticker: str, interval: Interval, start: date, end: date
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        """Retries transient failures (network timeouts, 5xx). 'Not found' and rate-limit
        errors are final and are re-raised immediately."""
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(self._attempts),
            wait=wait_exponential(multiplier=0.5, max=4),
            retry=retry_if_not_exception_type(_FINAL_ERRORS),
            reraise=True,
        ):
            with attempt:
                n = attempt.retry_state.attempt_number
                if n > 1:
                    log.info("yfinance_retry", ticker=ticker, attempt=n)
                return await asyncio.wait_for(
                    asyncio.to_thread(self._download, ticker, interval, start, end),
                    timeout=self._timeout,
                )
        raise AssertionError("unreachable")  # pragma: no cover

    @staticmethod
    def _download(
        ticker: str, interval: Interval, start: date, end: date
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        t = yf.Ticker(ticker)
        df = t.history(
            start=start.isoformat(),
            end=(end + timedelta(days=1)).isoformat(),  # yfinance `end` is exclusive
            interval=_YF_INTERVAL[interval],
            auto_adjust=True,
            actions=False,
            raise_errors=True,
        )
        try:
            meta: dict[str, Any] = dict(t.history_metadata or {})
        except Exception:
            meta = {}
        return df, meta


def _normalize(raw: pd.DataFrame, interval: Interval) -> pd.DataFrame:
    df = raw.rename(columns=str.lower)
    df = df[[c for c in OHLCV_COLUMNS if c in df.columns]].astype("float64")
    df = df.dropna(subset=["open", "high", "low", "close"])

    idx = pd.DatetimeIndex(df.index)
    if interval is Interval.H1:
        idx = idx.tz_convert("UTC") if idx.tz is not None else idx.tz_localize("UTC")
    else:
        # Session date in exchange-local time, stamped at 00:00 UTC (stable across timezones).
        local = idx.tz_localize(None) if idx.tz is not None else idx
        idx = local.normalize().tz_localize("UTC")
    df.index = idx
    df.index.name = "t"
    df = df[~df.index.duplicated(keep="last")].sort_index()
    if "volume" not in df.columns:
        df["volume"] = float("nan")
    return df
