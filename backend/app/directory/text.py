"""One plain sentence per asset, filled in by code: never by a language model."""

from app.domain.trend import RSI_HIGH, RSI_LOW, TrendFacts
from app.schemas.common import Trend

NO_DATA = "Eğilim için yeterli fiyat geçmişi yok."
PENDING = "Fiyat yükleniyor."
UNAVAILABLE = "Fiyat şu anda alınamıyor."
BROKEN = "Fiyat geçmişinde bölünme benzeri bir kopma var; eğilim hesaplanmadı."
STALE = "Son günlerde yeni fiyat yok; eğilim hesaplanmadı."
_FLAT = 0.0005


def percent(ratio: float) -> str:
    """0.0842 -> "%8,4" (always positive: the verb carries the direction)."""
    return f"%{abs(ratio) * 100:.1f}".replace(".", ",")


def _moved(ratio: float) -> str:
    if abs(ratio) < _FLAT:
        return "neredeyse hiç değişmedi"
    return f"{percent(ratio)} {'arttı' if ratio > 0 else 'azaldı'}"


def for_prices(facts: TrendFacts) -> str:
    month = f"son 1 ayda {_moved(facts.month_return)}"
    speed = ""
    if facts.rsi >= RSI_HIGH:
        speed = " (kısa sürede hızlı yükselmiş)"
    elif facts.rsi <= RSI_LOW:
        speed = " (kısa sürede hızlı düşmüş)"
    match facts.trend:
        case Trend.BULLISH:
            lead = "Yükseliş ağır basıyor: fiyat 20 ve 50 günlük ortalamasının üstünde"
        case Trend.BEARISH:
            lead = "Düşüş ağır basıyor: fiyat 20 ve 50 günlük ortalamasının altında"
        case Trend.SIDEWAYS:
            lead = "Belirgin bir yön yok: fiyat ve ortalamaları aynı yönü göstermiyor"
    return f"{lead}, {month}{speed}."


def for_fund(
    trend: Trend | None, month: float | None, quarter: float | None, year: float | None
) -> str:
    parts = [
        f"son {label} {_moved(value)}"
        for label, value in (("1 ayda", month), ("3 ayda", quarter), ("1 yılda", year))
        if value is not None
    ]
    if trend is None or not parts:
        return "Eğilim için yeterli getiri geçmişi yok."
    lead = {
        Trend.BULLISH: "Değeri son aylarda artmış",
        Trend.BEARISH: "Değeri son aylarda azalmış",
        Trend.SIDEWAYS: "Belirgin bir yön yok",
    }[trend]
    return f"{lead}: {', '.join(parts)}."
