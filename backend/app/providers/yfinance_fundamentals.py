"""Ratios of BIST companies from Yahoo Finance (fallback, personal/research use only).

Yahoo divides the TRY price by book value and earnings in the *reporting* currency. For companies
that report in USD or EUR (THYAO, PGSUS) its ratios are therefore wrong by the exchange rate
(THYAO P/B 19.1 instead of 0.4, seen 2026-11-23): they are only used for companies that report in
TRY. The market value is always in TRY.
"""

import asyncio
import math
from typing import Any

import structlog
import yfinance as yf
from yfinance import exceptions as yf_exc

from app.core.errors import ProviderUnavailableError, RateLimitedError, SymbolNotFoundError
from app.domain.symbols import Symbol
from app.providers.isyatirim import CompanyRatios

log = structlog.get_logger(__name__)

# The same limit as İş Yatırım's "A/D", so that the source does not change what is shown.
MAX_RATIO = 40.0


def _positive(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) and value > 0 else None


def ratios_from_info(info: dict[str, Any]) -> CompanyRatios | None:
    """None when Yahoo knows no figures of the company."""
    if info.get("currency") != "TRY":
        return None
    same_currency = info.get("financialCurrency") == "TRY"
    cap = _positive(info.get("marketCap"))
    raw = {
        "pe": _positive(info.get("trailingPE")) if same_currency else None,
        "pb": _positive(info.get("priceToBook")) if same_currency else None,
    }
    if cap is None and not any(raw.values()):
        return None
    shown = {k: round(v, 1) for k, v in raw.items() if v is not None and v <= MAX_RATIO}
    return CompanyRatios(
        close=_positive(info.get("previousClose")),
        market_cap=cap,
        pe=shown.get("pe"),
        pb=shown.get("pb"),
        not_meaningful=frozenset(k for k, v in raw.items() if v is not None and v > MAX_RATIO),
        period=None,
    )


class YFinanceFundamentals:
    def __init__(self, *, timeout_seconds: float = 20.0) -> None:
        self._timeout = timeout_seconds

    async def company(self, symbol: Symbol) -> CompanyRatios:
        details = {"provider": "yfinance"}
        try:
            info = await asyncio.wait_for(
                asyncio.to_thread(self._load, f"{symbol.code}.IS"), timeout=self._timeout
            )
        except yf_exc.YFRateLimitError:
            raise RateLimitedError("yfinance rate limit reached", details=details) from None
        except Exception as exc:
            log.warning("yfinance_info_failed", symbol=symbol.canonical, error=repr(exc))
            raise ProviderUnavailableError("yfinance request failed", details=details) from None
        ratios = ratios_from_info(info)
        if ratios is None:
            raise SymbolNotFoundError(f"No key figures known for {symbol}")
        return ratios

    @staticmethod
    def _load(ticker: str) -> dict[str, Any]:
        return dict(yf.Ticker(ticker).info or {})
