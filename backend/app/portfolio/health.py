"""Portfolio health: how the open positions are spread over assets, markets and currencies.

Pure arithmetic over the positions that `PortfolioService` already priced, plus the published
allocation of the funds held. No model call. The texts describe the spread; they never tell the
reader what to buy or sell.
"""

import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import structlog

from app.analysis.facts import fnum, fpct
from app.core.disclaimer import get_disclaimer
from app.core.errors import AppError
from app.core.language import Localized, pick
from app.domain.fund_allocation import AssetKind
from app.domain.symbols import parse_symbol
from app.portfolio.service import PortfolioService
from app.schemas.common import Market
from app.schemas.portfolio import (
    Concentration,
    CurrencyExposure,
    FxRate,
    HealthShare,
    HealthWarning,
    Portfolio,
    PortfolioHealth,
    PortfolioPosition,
)
from app.services.fund_service import FundProfileService

log = structlog.get_logger(__name__)

SINGLE_ASSET = 0.35  # weight of one asset above which a warning is shown
SINGLE_MARKET = 0.85  # with at least MIN_POSITIONS positions
ONE_CURRENCY = 0.90
MIN_POSITIONS = 3
HIGH_EFFECTIVE, MODERATE_EFFECTIVE = 3.0, 6.0  # effective positions (1 / HHI)
FOREIGN_KINDS = frozenset({AssetKind.FOREIGN_EQUITY, AssetKind.FOREIGN_DEBT})
FUND_BUDGET_SECONDS = 8.0
WEIGHT_DECIMALS = 4

MarketKey = Literal["bist", "us", "tefas"]
Status = Literal["ready", "empty", "unavailable"]
_MARKET_OF: dict[Market, MarketKey] = {
    Market.BIST: "bist",
    Market.NASDAQ: "us",
    Market.NYSE: "us",
    Market.TEFAS: "tefas",
}
_MARKET_LABEL = {
    "bist": Localized("BIST", "BIST"),
    "us": Localized("ABD", "US"),
    "tefas": Localized("TEFAS", "TEFAS"),
}
_LEVEL: dict[str, Localized] = {
    "low": Localized("dengeli", "balanced"),
    "moderate": Localized("orta düzeyde yoğun", "moderately concentrated"),
    "high": Localized("yoğun", "concentrated"),
}


@dataclass(frozen=True, slots=True)
class _Common:
    positions: int
    priced: int
    unpriced: int
    fx: FxRate | None
    now: datetime

    def report(self, status: Status, **fields: object) -> PortfolioHealth:
        return PortfolioHealth.model_validate(
            {
                "status": status,
                "positions": self.positions,
                "priced": self.priced,
                "unpriced": self.unpriced,
                "fx": self.fx,
                "generated_at": self.now,
                "disclaimer": get_disclaimer(),
                **fields,
            }
        )


@dataclass(frozen=True, slots=True)
class _Held:
    position: PortfolioPosition
    value_try: float
    foreign_share: float  # of its own value


def _weight(x: float) -> float:
    return round(x, WEIGHT_DECIMALS)


def assess(
    portfolio: Portfolio, fund_foreign: Mapping[str, float | None], now: datetime
) -> PortfolioHealth:
    """`fund_foreign`: share of foreign holdings per fund symbol, None when it is not known."""
    positions = portfolio.positions
    priced = [p for p in positions if p.value is not None and p.currency in ("TRY", "USD")]
    base = _Common(len(positions), len(priced), len(positions) - len(priced), portfolio.fx, now)
    if not priced:
        message = (
            pick("Portföyde varlık yok.", "The portfolio is empty.")
            if not positions
            else pick(
                "Varlıkların fiyatı şu anda alınamıyor.", "Prices of the assets cannot be loaded."
            )
        )
        return _empty("empty" if not positions else "unavailable", message, base)
    rate = portfolio.fx.rate if portfolio.fx else None
    if rate is None and any(p.currency == "USD" for p in priced):
        message = pick(
            "USD/TRY kuru alınamadığı için TL ve USD varlıklar birlikte değerlendirilemiyor.",
            "Without the USD/TRY rate, TRY and USD assets cannot be weighed together.",
        )
        return _empty("unavailable", message, base)
    held = [_held(p, rate or 1.0, fund_foreign) for p in priced]
    total = sum(h.value_try for h in held)
    if total <= 0:
        return _empty("unavailable", pick("Portföy değeri sıfır.", "The value is zero."), base)

    weights = sorted(((h.value_try / total, h) for h in held), key=lambda x: -x[0])
    hhi = sum(w * w for w, _ in weights)
    effective = 1 / hhi
    largest_weight, largest = weights[0]
    level: Literal["low", "moderate", "high"] = (
        "high"
        if effective < HIGH_EFFECTIVE or largest_weight > SINGLE_ASSET
        else "moderate"
        if effective < MODERATE_EFFECTIVE
        else "low"
    )
    concentration = Concentration(
        largest_symbol=largest.position.symbol,
        largest_name=largest.position.name,
        largest_weight=_weight(largest_weight),
        top3_weight=_weight(sum(w for w, _ in weights[:3])),
        hhi=_weight(hhi),
        effective_positions=round(effective, 2),
        level=level,
    )
    by_market: dict[MarketKey, float] = {}
    for h in held:
        key = _MARKET_OF[h.position.market]
        by_market[key] = by_market.get(key, 0.0) + h.value_try
    markets = [
        HealthShare(
            key=k, label=_MARKET_LABEL[k].get(), value=round(v, 2), weight=_weight(v / total)
        )
        for k, v in sorted(by_market.items(), key=lambda kv: -kv[1])
    ]
    foreign = sum(h.value_try * h.foreign_share for h in held)
    from_funds = sum(
        h.value_try * h.foreign_share for h in held if h.position.market is Market.TEFAS
    )
    currency = CurrencyExposure(
        try_weight=_weight(1 - foreign / total),
        foreign_weight=_weight(foreign / total),
        fund_foreign_weight=_weight(from_funds / total),
        funds_unknown=sum(
            1
            for h in held
            if h.position.market is Market.TEFAS and fund_foreign.get(h.position.symbol) is None
        ),
    )
    warnings = _warnings(held, weights, markets, currency)
    return base.report(
        "ready",
        total_value=round(total, 2),
        markets=markets,
        currency=currency,
        concentration=concentration,
        warnings=warnings,
        summary=_summary(len(held), total, markets, currency, concentration),
        message=None,
    )


def _empty(status: Status, message: str, base: _Common) -> PortfolioHealth:
    return base.report(
        status,
        total_value=None,
        markets=[],
        currency=None,
        concentration=None,
        warnings=[],
        summary=[],
        message=message,
    )


def _held(p: PortfolioPosition, rate: float, fund_foreign: Mapping[str, float | None]) -> _Held:
    value = p.value or 0.0
    value_try = value * rate if p.currency == "USD" else value
    if p.currency == "USD":
        share = 1.0
    elif p.market is Market.TEFAS:
        share = fund_foreign.get(p.symbol) or 0.0
    else:
        share = 0.0
    return _Held(p, value_try, share)


def _name(p: PortfolioPosition) -> str:
    return p.symbol.split(":", 1)[-1]


def _warnings(
    held: Sequence[_Held],
    weights: Sequence[tuple[float, _Held]],
    markets: Sequence[HealthShare],
    currency: CurrencyExposure,
) -> list[HealthWarning]:
    out: list[HealthWarning] = []
    for w, h in weights:
        if w <= SINGLE_ASSET:
            break
        code = _name(h.position)
        out.append(
            HealthWarning(
                code="single_asset",
                symbol=h.position.symbol,
                weight=_weight(w),
                text=pick(
                    f"{code} portföy değerinin {fpct(w)} kadarını oluşturuyor; bu varlıktaki bir "
                    "hareket toplam değeri belirgin biçimde etkiler.",
                    f"{code} makes up {fpct(w)} of the portfolio value; a move in this asset "
                    "noticeably affects the total.",
                ),
            )
        )
    top = markets[0]
    if len(held) >= MIN_POSITIONS and top.weight >= SINGLE_MARKET:
        out.append(
            HealthWarning(
                code="single_market",
                weight=top.weight,
                text=pick(
                    f"Değerin {fpct(top.weight)} kadarı {top.label} varlıklarında; portföy büyük "
                    "ölçüde tek bir piyasanın seyrine bağlı.",
                    f"{fpct(top.weight)} of the value is in {top.label} assets; the portfolio "
                    "largely follows a single market.",
                ),
            )
        )
    if currency.try_weight >= ONE_CURRENCY:
        out.append(
            HealthWarning(
                code="one_currency",
                weight=currency.try_weight,
                text=pick(
                    f"Değerin {fpct(currency.try_weight)} kadarı TL cinsinden; döviz kurundaki "
                    "değişimler toplamı az etkiler, TL'nin değer kaybı ise doğrudan yansır.",
                    f"{fpct(currency.try_weight)} of the value is in TRY; exchange rate moves "
                    "affect the total little, while a weaker lira shows in full.",
                ),
            )
        )
    elif currency.foreign_weight >= ONE_CURRENCY:
        out.append(
            HealthWarning(
                code="one_currency",
                weight=currency.foreign_weight,
                text=pick(
                    f"Değerin {fpct(currency.foreign_weight)} kadarı döviz cinsinden varlıklarda; "
                    "USD/TRY kurundaki değişimler TL değerini doğrudan etkiler.",
                    f"{fpct(currency.foreign_weight)} of the value is in foreign-currency "
                    "assets; USD/TRY moves directly change the value in TRY.",
                ),
            )
        )
    if len(held) < MIN_POSITIONS:
        out.append(
            HealthWarning(
                code="few_positions",
                text=pick(
                    f"Portföyde fiyatı bilinen {len(held)} varlık var; az varlıklı portföylerde "
                    "tek bir hareketin etkisi büyüktür.",
                    f"The portfolio holds {len(held)} priced assets; with few assets a single "
                    "move weighs heavily.",
                ),
            )
        )
    return out


def _summary(
    count: int,
    total: float,
    markets: Sequence[HealthShare],
    currency: CurrencyExposure,
    c: Concentration,
) -> list[str]:
    value = pick(f"{fnum(total)} ₺", f"₺{fnum(total)}")
    largest = c.largest_symbol.split(":", 1)[-1]
    spread = ", ".join(f"{m.label} {fpct(m.weight)}" for m in markets)
    lines = [
        pick(
            f"Fiyatı bilinen {count} varlık, toplam {value}. Dağılım: {spread}.",
            f"{count} priced assets, {value} in total. Spread: {spread}.",
        ),
        pick(
            f"TL payı {fpct(currency.try_weight)}, döviz payı {fpct(currency.foreign_weight)}.",
            f"TRY share {fpct(currency.try_weight)}, foreign currency share "
            f"{fpct(currency.foreign_weight)}.",
        ),
        pick(
            f"En büyük varlık {largest} ({fpct(c.largest_weight)}); "
            f"ilk üç varlık {fpct(c.top3_weight)}. Dağılım {fnum(c.effective_positions, 1)} eşit "
            f"varlığa denk, yani {_LEVEL[c.level].tr}.",
            f"The largest asset is {largest} ({fpct(c.largest_weight)}); "
            f"the top three are {fpct(c.top3_weight)}. The spread equals "
            f"{fnum(c.effective_positions, 1)} equal assets, so it is {_LEVEL[c.level].en}.",
        ),
    ]
    return lines


class PortfolioHealthService:
    def __init__(
        self,
        portfolio: PortfolioService,
        funds: FundProfileService,
        *,
        clock: Callable[[], datetime],
    ) -> None:
        self._portfolio = portfolio
        self._funds = funds
        self._clock = clock

    async def get(self, owner: str) -> PortfolioHealth:
        portfolio = await self._portfolio.get(owner)
        funds = [p.symbol for p in portfolio.positions if p.market is Market.TEFAS]
        return assess(portfolio, await self._fund_foreign(funds), self._clock())

    async def _fund_foreign(self, symbols: Sequence[str]) -> dict[str, float | None]:
        async def one(symbol: str) -> float | None:
            try:
                profile = await self._funds.get(parse_symbol(symbol))
            except AppError as exc:
                log.info("health_fund_unavailable", symbol=symbol, error=exc.message)
                return None
            if profile.allocation is None:
                return None
            return sum(s.weight for s in profile.allocation if s.kind in FOREIGN_KINDS)

        if not symbols:
            return {}
        try:
            async with asyncio.timeout(FUND_BUDGET_SECONDS):
                found = await asyncio.gather(*(one(s) for s in symbols))
        except TimeoutError:
            log.info("health_funds_slow", funds=len(symbols))
            return dict.fromkeys(symbols)
        return dict(zip(symbols, found, strict=True))
