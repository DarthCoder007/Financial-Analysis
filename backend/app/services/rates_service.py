"""Exchange rates and precious metals: Yahoo Finance, with the central bank as a fallback.

Gram prices are computed: ounce price x USD/TRY / 31.1034768. The ounce is the nearest COMEX
futures contract, so jewellers' and banks' prices differ from it. The central bank has no metals,
and one rate per working day.
"""

import asyncio
from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import structlog

from app.core.cache import LastGood
from app.core.disclaimer import get_disclaimer
from app.core.errors import AppError, ProviderUnavailableError
from app.core.language import Lang, Localized, current_lang, use_lang
from app.directory import text
from app.domain.trend import from_closes
from app.providers.base import SOURCE_LABEL
from app.providers.bulk import BulkQuotes, BulkSeries
from app.providers.tcmb import TcmbClient
from app.schemas.fx import FxRateItem, FxRates, RateCode
from app.services.price_service import Clock

log = structlog.get_logger(__name__)

GRAMS_PER_OUNCE = 31.1034768
MAX_AGE = timedelta(hours=24)
BUDGET_SECONDS = 8.0
PRIMARY_BUDGET_SECONDS = 5.0
NOTE = Localized(
    "Altın ve gümüş COMEX vadeli fiyatından ve USD/TRY kurundan hesaplanır; kuyumcu ve banka "
    "fiyatları farklıdır. Kurlar gösterge niteliğindedir.",
    "Gold and silver are calculated from the COMEX futures price and the USD/TRY rate; jewellers' "
    "and banks' prices differ. Rates are indicative.",
)
_TCMB_TIME = time(15, 30, tzinfo=ZoneInfo("Europe/Istanbul"))


@dataclass(frozen=True, slots=True)
class _Spec:
    code: RateCode
    label: Localized
    name: Localized
    kind: Literal["currency", "metal"]
    unit: str
    currency: Literal["TRY", "USD"]
    decimals: int
    base: str  # code of the source series
    gram: bool = False


_L = Localized
SPECS: tuple[_Spec, ...] = (
    _Spec(
        "USDTRY",
        _L("USD/TRY", "USD/TRY"),
        _L("ABD Doları", "US Dollar"),
        "currency",
        "1 USD",
        "TRY",
        4,
        "USD",
    ),
    _Spec(
        "EURTRY", _L("EUR/TRY", "EUR/TRY"), _L("Euro", "Euro"), "currency", "1 EUR", "TRY", 4, "EUR"
    ),
    _Spec(
        "GBPTRY",
        _L("GBP/TRY", "GBP/TRY"),
        _L("İngiliz Sterlini", "British Pound"),
        "currency",
        "1 GBP",
        "TRY",
        4,
        "GBP",
    ),
    _Spec(
        "CHFTRY",
        _L("CHF/TRY", "CHF/TRY"),
        _L("İsviçre Frangı", "Swiss Franc"),
        "currency",
        "1 CHF",
        "TRY",
        4,
        "CHF",
    ),
    _Spec(
        "XAUUSD",
        _L("ONS ALTIN", "GOLD OZ"),
        _L("Altın (ons)", "Gold (ounce)"),
        "metal",
        "1 ons",
        "USD",
        2,
        "XAU",
    ),
    _Spec(
        "GRAMTRY",
        _L("GRAM ALTIN", "GOLD GRAM"),
        _L("Altın (gram)", "Gold (gram)"),
        "metal",
        "1 gram",
        "TRY",
        2,
        "XAU",
        gram=True,
    ),
    _Spec(
        "SILVERTRY",
        _L("GÜMÜŞ", "SILVER"),
        _L("Gümüş (gram)", "Silver (gram)"),
        "metal",
        "1 gram",
        "TRY",
        2,
        "XAG",
        gram=True,
    ),
)
CURRENCIES = tuple(s.base for s in SPECS if s.kind == "currency")


def gram_series(ounce: BulkSeries, usd: BulkSeries) -> BulkSeries | None:
    """Ounce closes in TRY per gram, with the last known USD/TRY of each day."""
    days = [d for d, _ in usd.closes]
    closes: list[tuple[date, float]] = []
    for day, price in ounce.closes:
        i = bisect_right(days, day)
        if i:
            closes.append((day, price * usd.closes[i - 1][1] / GRAMS_PER_OUNCE))
    if not closes:
        return None
    # The current gram price uses the current rate, also when the metal last traded on Friday.
    closes[-1] = (closes[-1][0], ounce.price * usd.price / GRAMS_PER_OUNCE)
    return BulkSeries(
        closes=tuple(closes),
        at=min(ounce.at, usd.at),
        currency="TRY",
        volume=None,
        source=ounce.source,
    )


class RatesService:
    def __init__(
        self, bulk: BulkQuotes, tcmb: TcmbClient, *, ttl_seconds: int, clock: Clock
    ) -> None:
        self._bulk = bulk
        self._tcmb = tcmb
        self._clock = clock
        # One load serves both languages: the texts are written for each, the numbers once.
        self._rates: LastGood[dict[Lang, FxRates]] = LastGood(
            self._load,
            ttl=timedelta(seconds=ttl_seconds),
            max_age=MAX_AGE,
            clock=clock,
            retry_after=timedelta(seconds=60),
        )

    async def get(self) -> FxRates:
        rates, _ = await self._rates.get(BUDGET_SECONDS)
        return rates[current_lang()]

    async def _load(self) -> dict[Lang, FxRates]:
        series = await self._series()
        found = [(spec, s) for spec in SPECS if (s := self._of(spec, series)) is not None]
        if not found:
            raise ProviderUnavailableError("No exchange rates are available")
        now = self._clock()
        have = {spec.code for spec, _ in found}
        out: dict[Lang, FxRates] = {}
        for lang in Lang:
            with use_lang(lang):
                out[lang] = FxRates(
                    items=[_item(spec, s, now) for spec, s in found],
                    unavailable=[s.code for s in SPECS if s.code not in have],
                    fetched_at=now,
                    note=NOTE.get(),
                    disclaimer=get_disclaimer(),
                )
        return out

    @staticmethod
    def _of(spec: _Spec, series: dict[str, BulkSeries]) -> BulkSeries | None:
        base = series.get(spec.base)
        if base is None or not spec.gram:
            return base
        usd = series.get("USD")
        return gram_series(base, usd) if usd else None

    async def _series(self) -> dict[str, BulkSeries]:
        series: dict[str, BulkSeries] = {}
        try:
            async with asyncio.timeout(PRIMARY_BUDGET_SECONDS):
                series = await self._bulk.rates()
        except (AppError, TimeoutError) as exc:
            log.warning("rates_primary_failed", error=repr(exc))
        missing = [c for c in CURRENCIES if c not in series]
        if missing:
            try:
                series |= await self._from_tcmb(missing)
            except AppError as exc:
                log.warning("rates_fallback_failed", error=exc.code.value)
        return series

    async def _from_tcmb(self, codes: list[str]) -> dict[str, BulkSeries]:
        """Two closes: the last bulletin and the one before it."""
        sheet = await self._tcmb.rates(codes)
        before: dict[str, float] = {}
        day = sheet.date - timedelta(days=1)
        try:
            earlier = await self._tcmb.rates_on(day, codes)
            before, day = earlier.rates, earlier.date
        except AppError as exc:
            log.info("rates_previous_missing", error=exc.code.value)
        found = {}
        for code, rate in sheet.rates.items():
            closes = [(sheet.date, rate)]
            if code in before:
                closes.insert(0, (day, before[code]))
            found[code] = BulkSeries(
                closes=tuple(closes),
                at=datetime.combine(sheet.date, _TCMB_TIME).astimezone(UTC),
                currency="TRY",
                volume=None,
                source="tcmb",
            )
        return found


def _item(spec: _Spec, series: BulkSeries, now: datetime) -> FxRateItem:
    facts = from_closes([c for _, c in series.closes])
    change = series.change_1d
    return FxRateItem(
        code=spec.code,
        label=spec.label.get(),
        name=spec.name.get(),
        kind=spec.kind,
        unit=spec.unit,
        value=round(series.price, spec.decimals),
        currency=spec.currency,
        decimals=spec.decimals,
        change_1d=None if change is None else round(change, 6),
        trend=facts.trend if facts else None,
        summary=text.for_prices(facts) if facts else text.NO_DATA.get(),
        as_of=min(series.at, now),
        source=SOURCE_LABEL.get(series.source, series.source),
    )
