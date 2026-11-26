"""One plain sentence per asset, filled in by code: never by a language model.

Sentences follow the language of the request (``app.core.language``). Fixed texts are
``Localized`` pairs, so a cached row can carry both and answer either reader.
"""

from app.core.language import Lang, Localized, current_lang, pick
from app.domain.trend import RSI_HIGH, RSI_LOW, TrendFacts
from app.schemas.common import Trend

NO_DATA = Localized(
    "Eğilim için yeterli fiyat geçmişi yok.", "Not enough price history for a trend."
)
PENDING = Localized("Fiyat yükleniyor.", "Loading the price.")
UNAVAILABLE = Localized("Fiyat şu anda alınamıyor.", "The price cannot be loaded right now.")
BROKEN = Localized(
    "Fiyat geçmişinde bölünme benzeri bir kopma var; eğilim hesaplanmadı.",
    "The price history has a split-like break; no trend was calculated.",
)
STALE = Localized(
    "Son günlerde yeni fiyat yok; eğilim hesaplanmadı.",
    "No new price in recent days; no trend was calculated.",
)
_FLAT = 0.0005


def percent(ratio: float) -> str:
    """0.0842 -> "%8,4" / "8.4%" (always positive: the verb carries the direction)."""
    value = f"{abs(ratio) * 100:.1f}"
    return f"{value}%" if current_lang() is Lang.EN else f"%{value.replace('.', ',')}"


def _moved(ratio: float) -> str:
    if abs(ratio) < _FLAT:
        return pick("neredeyse hiç değişmedi", "barely changed")
    if ratio > 0:
        return pick(f"{percent(ratio)} arttı", f"rose {percent(ratio)}")
    return pick(f"{percent(ratio)} azaldı", f"fell {percent(ratio)}")


def for_prices(facts: TrendFacts) -> str:
    moved = _moved(facts.month_return)
    month = pick(f"son 1 ayda {moved}", f"{moved} in the last month")
    speed = ""
    if facts.rsi >= RSI_HIGH:
        speed = pick(" (kısa sürede hızlı yükselmiş)", " (a fast rise in a short time)")
    elif facts.rsi <= RSI_LOW:
        speed = pick(" (kısa sürede hızlı düşmüş)", " (a fast fall in a short time)")
    match facts.trend:
        case Trend.BULLISH:
            lead = pick(
                "Yükseliş ağır basıyor: fiyat 20 ve 50 günlük ortalamasının üstünde",
                "Gains dominate: the price is above its 20- and 50-day averages",
            )
        case Trend.BEARISH:
            lead = pick(
                "Düşüş ağır basıyor: fiyat 20 ve 50 günlük ortalamasının altında",
                "Losses dominate: the price is below its 20- and 50-day averages",
            )
        case Trend.SIDEWAYS:
            lead = pick(
                "Belirgin bir yön yok: fiyat ve ortalamaları aynı yönü göstermiyor",
                "No clear direction: the price and its averages do not agree",
            )
    return f"{lead}, {month}{speed}."


def for_fund(
    trend: Trend | None, month: float | None, quarter: float | None, year: float | None
) -> str:
    spans = (
        (pick("son 1 ayda", "in the last month"), month),
        (pick("son 3 ayda", "in the last 3 months"), quarter),
        (pick("son 1 yılda", "in the last year"), year),
    )
    parts = [
        pick(f"{label} {_moved(value)}", f"{_moved(value)} {label}")
        for label, value in spans
        if value is not None
    ]
    if trend is None or not parts:
        return pick(
            "Eğilim için yeterli getiri geçmişi yok.", "Not enough return history for a trend."
        )
    lead = {
        Trend.BULLISH: pick("Değeri son aylarda artmış", "Its value has risen in recent months"),
        Trend.BEARISH: pick("Değeri son aylarda azalmış", "Its value has fallen in recent months"),
        Trend.SIDEWAYS: pick("Belirgin bir yön yok", "No clear direction"),
    }[trend]
    return f"{lead}: {', '.join(parts)}."
