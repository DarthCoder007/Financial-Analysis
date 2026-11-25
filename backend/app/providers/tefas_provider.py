"""TEFAS (Türkiye Elektronik Fon Alım Satım Platformu) fund price adapter.

Endpoint (undocumented, verified 2026-11-22):
    POST https://www.tefas.gov.tr/api/funds/fonFiyatBilgiGetir
    body {"fonKodu": "AFT", "dil": "TR", "periyod": <months>}
    -> {"errorCode", "errorMessage", "resultList": [{"tarih": "YYYY-MM-DD", "fiyat": float,
        "fonKodu", "fonUnvan", ...}]}

`periyod` only accepts 1, 3, 6, 12, 36 or 60 months (anything else -> "Sistem Hatası!!"), so the
lookback is snapped up to the next allowed value and filtered client-side. History is capped at
5 years. Funds publish one unit price per business day; see PriceFrame(price_kind="nav").

Profile (`TefasFundPages`, verified 2026-11-23): the public page of a fund,
    GET https://www.tefas.gov.tr/tr/fon-detayli-analiz/AFT      (404: unknown fund)
carries its data as JSON inside the Next.js stream (`self.__next_f.push([1, "..."])`):
    "profilData":{"fonKodu","riskDegeri":"6",...}
    "bilgiData":{"fonKodu","fonUnvan","portBuyukluk","fonKategori","yatirimciSayi",...}
    "varlikData":[{"fonKodu","kiymetTip":"Ters-Repo","portfoyOrani":0.03}, ...]
robots.txt allows the page (unlike the JSON services below /api/, which are not used for it).
`bilgiData` also has the last unit price ("sonFiyat") and its daily change in percent
("gunlukGetiri").

All funds (`TefasFundList`, verified 2026-11-25), one public page:
    GET https://www.tefas.gov.tr/tr/fon-getirileri
    "initialFundListingData":[{"fonKodu","fonUnvan","fonTurAciklama","tefasDurum":true,
        "getiri1a":-4.8488,"getiri3a","getiri1y",...,"riskDegeri":"6"}, ...]   (percent)
"""

import json
import math
import re
from dataclasses import dataclass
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
from app.domain.periods import INTRADAY_INTERVALS
from app.domain.symbols import Symbol
from app.providers.base import PriceFrame
from app.providers.http import fetch_document, request_with_retry
from app.schemas.common import Interval, Market

log = structlog.get_logger(__name__)

PRICE_URL = "https://www.tefas.gov.tr/api/funds/fonFiyatBilgiGetir"
FUND_PAGE_URL = "https://www.tefas.gov.tr/tr/fon-detayli-analiz/"
FUND_LIST_URL = "https://www.tefas.gov.tr/tr/fon-getirileri"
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
        if interval in INTRADAY_INTERVALS:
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


# ── Profile page ────────────────────────────────────────────────────────

_CHUNK = re.compile(r"<script>self\.__next_f\.push\((\[.*?\])\)</script>", re.DOTALL)
_FUND_CODE = re.compile(r"[A-Z0-9]{3}")
MIN_FUNDS = 300  # about a thousand in 2026
_SPLIT_PERCENT = -70.0
_FOUNDER = re.compile(r".{2,60}?(?:\bPORTFÖY(?=\s)(?: YÖNETİMİ(?=\s))?|\bA\.Ş\.)")
_decoder = json.JSONDecoder()


@dataclass(frozen=True, slots=True)
class FundPage:
    """Every field is None when the page does not carry a usable value."""

    name: str | None
    founder: str | None
    category: str | None
    risk: int | None
    investors: int | None
    size: float | None  # TRY
    allocation: list[tuple[str, float]] | None  # published type, share of the fund
    price: float | None = None  # TRY for one unit
    change_1d: float | None = None  # since the price before it


def parse_fund_page(html: str, code: str) -> FundPage:
    """Raises ValueError when the page does not hold the fund's data."""
    stream = "".join(_texts(html))
    profile = _of_fund(_value(stream, "profilData", "{"), code)
    info = _of_fund(_value(stream, "bilgiData", "{"), code)
    if not profile and not info:
        raise ValueError("no data of the fund")
    name = _text(info.get("fonUnvan")) or _text(profile.get("fonUnvan"))
    risk = _number(profile.get("riskDegeri"))
    investors = _number(info.get("yatirimciSayi"))
    size = _number(info.get("portBuyukluk"))
    price = _number(info.get("sonFiyat"))
    change = _number(info.get("gunlukGetiri"))
    return FundPage(
        name=name,
        founder=founder_of(name) if name else None,
        category=_text(info.get("fonKategori")),
        risk=int(risk) if risk is not None and risk in range(1, 8) else None,
        investors=int(investors) if investors is not None and investors >= 0 else None,
        size=size if size is not None and size > 0 else None,
        allocation=_allocation(_value(stream, "varlikData", "["), code),
        price=price if price is not None and price > 0 else None,
        change_1d=change / 100 if change is not None and change > -100 else None,
    )


def founder_of(title: str) -> str | None:
    """ "AK PORTFÖY YENİ TEKNOLOJİLER ... FONU" -> "AK PORTFÖY"."""
    found = _FOUNDER.match(title)
    return found.group(0) if found else None


def _texts(html: str) -> list[str]:
    found = []
    for raw in _CHUNK.findall(html):
        try:
            chunk = json.loads(raw)
        except ValueError:
            continue
        if isinstance(chunk, list) and len(chunk) > 1 and isinstance(chunk[1], str):
            found.append(chunk[1])
    return found


def _value(stream: str, key: str, opening: str) -> Any:
    """First JSON value of `key`; elsewhere the stream only refers to it by a string."""
    marker = f'"{key}":{opening}'
    at = stream.find(marker)
    if at < 0:
        return None
    try:
        return _decoder.raw_decode(stream, at + len(marker) - 1)[0]
    except (ValueError, RecursionError):
        return None


def _of_fund(value: Any, code: str) -> dict[str, Any]:
    return value if isinstance(value, dict) and value.get("fonKodu") == code else {}


def _allocation(rows: Any, code: str) -> list[tuple[str, float]] | None:
    if not isinstance(rows, list):
        return None
    found = []
    for row in rows:
        row = _of_fund(row, code)
        kind, percent = _text(row.get("kiymetTip")), _number(row.get("portfoyOrani"))
        if kind is None or percent is None:
            return None  # a missing part would make the others look larger
        found.append((kind, percent / 100))
    return found


def _text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) and value[:1] != "$" else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


@dataclass(frozen=True, slots=True)
class FundListing:
    code: str
    name: str
    kind: str | None
    return_1m: float | None  # ratios
    return_3m: float | None
    return_1y: float | None


def parse_fund_list(html: str) -> list[FundListing]:
    """The funds that can be bought on TEFAS, by code. Raises ValueError without a plausible list.

    Returns are published unadjusted: a fund that split its units shows -95 % in a few months.
    Such values are dropped.
    """
    rows = _value("".join(_texts(html)), "initialFundListingData", "[")
    found: dict[str, FundListing] = {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or row.get("tefasDurum") is not True:
            continue
        code, name = _text(row.get("fonKodu")), _text(row.get("fonUnvan"))
        if code is None or name is None or not _FUND_CODE.fullmatch(code):
            continue
        found[code] = FundListing(
            code=code,
            name=name,
            kind=_text(row.get("fonTurAciklama")),
            return_1m=_return(row.get("getiri1a")),
            return_3m=_return(row.get("getiri3a")),
            return_1y=_return(row.get("getiri1y")),
        )
    if len(found) < MIN_FUNDS:
        raise ValueError(f"only {len(found)} funds")
    return [found[code] for code in sorted(found)]


def _return(value: Any) -> float | None:
    percent = _number(value)
    return percent / 100 if percent is not None and percent > _SPLIT_PERCENT else None


class TefasFundList:
    def __init__(
        self, client: httpx.AsyncClient, *, attempts: int = 3, backoff_seconds: float = 0.5
    ) -> None:
        self._client = client
        self._attempts = attempts
        self._backoff = backoff_seconds

    async def fetch(self) -> list[FundListing]:
        response = await fetch_document(
            self._client,
            FUND_LIST_URL,
            provider="tefas",
            attempts=self._attempts,
            backoff_seconds=self._backoff,
        )
        try:
            return parse_fund_list(response.content.decode("utf-8", "replace"))
        except ValueError as exc:
            log.warning("tefas_list_unreadable", error=str(exc))
            raise ProviderUnavailableError(
                "TEFAS sent an unreadable page", details={"provider": "tefas"}
            ) from None


class TefasFundPages:
    def __init__(
        self, client: httpx.AsyncClient, *, attempts: int = 3, backoff_seconds: float = 0.5
    ) -> None:
        self._client = client
        self._attempts = attempts
        self._backoff = backoff_seconds

    async def fetch(self, symbol: Symbol) -> FundPage:
        details = {"provider": "tefas"}
        try:
            response = await request_with_retry(
                self._client,
                "GET",
                FUND_PAGE_URL + symbol.code,
                provider="tefas",
                attempts=self._attempts,
                backoff_seconds=self._backoff,
            )
        except httpx.HTTPError as exc:  # undecodable body, redirect loop
            log.warning("http_failed", provider="tefas", error=repr(exc))
            raise ProviderUnavailableError("TEFAS request failed", details=details) from None
        if response.status_code == 404:
            raise SymbolNotFoundError(f"{symbol} not found on TEFAS")
        if response.status_code != 200:
            raise ProviderUnavailableError(
                f"TEFAS returned HTTP {response.status_code}", details=details
            )
        try:
            return parse_fund_page(response.content.decode("utf-8", "replace"), symbol.code)
        except ValueError as exc:
            log.warning("tefas_page_unreadable", code=symbol.code, error=str(exc))
            raise ProviderUnavailableError(
                "TEFAS sent an unreadable page", details=details
            ) from None
