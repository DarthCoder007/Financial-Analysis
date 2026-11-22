"""TEFAS (Türkiye Elektronik Fon Alım Satım Platformu) fund price adapter.

Endpoint (undocumented, verified 2026-11-22):
    POST https://www.tefas.gov.tr/api/funds/fonFiyatBilgiGetir
    body {"fonKodu": "AFT", "dil": "TR", "periyod": <months>}
    -> {"errorCode", "errorMessage", "resultList": [{"tarih": "YYYY-MM-DD", "fiyat": float,
        "fonKodu", "fonUnvan", ...}]}

`periyod` only accepts 1, 3, 6, 12, 36 or 60 months (anything else -> "Sistem Hatası!!"), so the
lookback is snapped up to the next allowed value and filtered client-side. History is capped at
5 years. Funds publish one unit price per business day; see PriceFrame(price_kind="nav").
"""

import math
from datetime import date, datetime
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

import httpx
import pandas as pd
import structlog

from app.core.errors import (
    MarketNotSupportedError,
    ProviderUnavailableError,
    SymbolNotFoundError,
    ValidationAppError,
)
from app.domain.symbols import Symbol
from app.providers.base import PriceFrame
from app.providers.http import request_with_retry
from app.schemas.common import Interval, Market

log = structlog.get_logger(__name__)

PRICE_URL = "https://www.tefas.gov.tr/api/funds/fonFiyatBilgiGetir"
VALID_PERIODS_MONTHS = (1, 3, 6, 12, 36, 60)
MAX_LOOKBACK_MONTHS = VALID_PERIODS_MONTHS[-1]
_TZ = ZoneInfo("Europe/Istanbul")


def snap_period_months(start: date, today: date) -> int:
    """Smallest allowed TEFAS period that covers `start` (capped at 60 months).

    A month is counted as 28 days so the chosen window always reaches back to `start`.
    """
    days = max(0, (today - start).days)
    needed = max(1, math.ceil(days / 28))
    for months in VALID_PERIODS_MONTHS:
        if months >= needed:
            return months
    return MAX_LOOKBACK_MONTHS


def nav_rows_to_bars(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """[{tarih, fiyat}] -> OHLCV frame with o=h=l=c=price and volume=NaN (UTC midnight index)."""
    records: dict[pd.Timestamp, float] = {}
    for row in rows:
        raw_date, raw_price = row.get("tarih"), row.get("fiyat")
        if not raw_date or raw_price is None:
            continue
        try:
            price = float(raw_price)
            ts = pd.Timestamp(date.fromisoformat(str(raw_date)[:10]), tz="UTC")
        except (TypeError, ValueError):
            log.warning("tefas_bad_row", row=row)
            continue
        if price > 0 and math.isfinite(price):
            records[ts] = price  # later duplicates win
    if not records:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"], dtype="float64")
    close = pd.Series(records, dtype="float64").sort_index()
    df = pd.DataFrame(
        {"open": close, "high": close, "low": close, "close": close, "volume": float("nan")}
    )
    df.index = pd.DatetimeIndex(df.index, name="t")
    return df


def resample_weekly(daily: pd.DataFrame) -> pd.DataFrame:
    """Aggregate daily NAV bars into weekly bars stamped on the week's first trading day."""
    if daily.empty:
        return daily
    week = pd.DatetimeIndex(daily.index).tz_localize(None).to_period("W-FRI")
    grouped = daily.groupby(week)
    weekly = pd.DataFrame(
        {
            "open": grouped["open"].first().to_numpy(),
            "high": grouped["high"].max().to_numpy(),
            "low": grouped["low"].min().to_numpy(),
            "close": grouped["close"].last().to_numpy(),
            "volume": float("nan"),
        },
        index=pd.DatetimeIndex([g.index[0] for _, g in grouped], name="t"),
    )
    return weekly


class TefasFundProvider:
    name = "tefas"

    def __init__(
        self, client: httpx.AsyncClient, *, attempts: int = 3, backoff_seconds: float = 0.5
    ) -> None:
        self._client = client
        self._attempts = attempts
        self._backoff = backoff_seconds

    _MARKETS: ClassVar[frozenset[Market]] = frozenset({Market.TEFAS})

    @property
    def markets(self) -> frozenset[Market]:
        return self._MARKETS

    def supports(self, symbol: Symbol, interval: Interval) -> bool:
        # Claim hourly too, so the caller gets an explicit "daily only" error instead of
        # a generic "no provider" one.
        return symbol.market is Market.TEFAS

    def provider_symbol(self, symbol: Symbol) -> str:
        if symbol.market is not Market.TEFAS:
            raise MarketNotSupportedError(f"tefas does not serve market {symbol.market.value}")
        return symbol.code

    async def get_bars(
        self, symbol: Symbol, interval: Interval, start: date, end: date
    ) -> PriceFrame:
        if interval is Interval.H1:
            raise ValidationAppError(
                "Funds publish one price per day; use interval=1d or 1wk",
                details={"symbol": symbol.canonical, "interval": interval.value},
            )
        code = self.provider_symbol(symbol)
        today = datetime.now(_TZ).date()
        months = snap_period_months(start, today)
        response = await request_with_retry(
            self._client,
            "POST",
            PRICE_URL,
            provider=self.name,
            attempts=self._attempts,
            backoff_seconds=self._backoff,
            json={"fonKodu": code, "dil": "TR", "periyod": months},
            headers={"Accept": "application/json, text/plain, */*"},
        )
        payload = _json(response)
        if payload.get("errorMessage"):
            log.warning("tefas_error", code=code, error=payload.get("errorMessage"))
            raise ProviderUnavailableError(
                "TEFAS returned an error", details={"provider": self.name}
            )
        rows: list[dict[str, Any]] = payload.get("resultList") or []
        if not rows:
            raise SymbolNotFoundError(f"{symbol} not found on TEFAS")

        daily = nav_rows_to_bars(rows)
        lo, hi = pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC")
        daily = daily.loc[(daily.index >= lo) & (daily.index <= hi)]
        if daily.empty:
            raise SymbolNotFoundError(f"{symbol} has no prices for the requested period")
        bars = resample_weekly(daily) if interval is Interval.W1 else daily

        return PriceFrame(
            symbol=symbol,
            provider_symbol=code,
            bars=bars,
            currency="TRY",
            exchange_timezone="Europe/Istanbul",
            source=self.name,
            delayed_minutes=None,  # end-of-day publication
            adjusted=False,
            name=_first_str(rows, "fonUnvan"),
            price_kind="nav",
        )


def _json(response: httpx.Response) -> dict[str, Any]:
    if response.status_code != 200:
        raise ProviderUnavailableError(
            f"TEFAS returned HTTP {response.status_code}", details={"provider": "tefas"}
        )
    try:
        data = response.json()
    except ValueError:
        raise ProviderUnavailableError(
            "TEFAS returned a non-JSON response", details={"provider": "tefas"}
        ) from None
    if not isinstance(data, dict):
        raise ProviderUnavailableError("Unexpected TEFAS payload", details={"provider": "tefas"})
    return data


def _first_str(rows: list[dict[str, Any]], key: str) -> str | None:
    for row in reversed(rows):
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None
