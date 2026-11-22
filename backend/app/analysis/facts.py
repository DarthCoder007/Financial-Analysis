"""Turkish fact sentences and template narrative, generated from computed numbers only.

`build_facts` output is (1) the only allowed source of numbers for the LLM narrative and
(2) the raw material of the deterministic fallback narrative (`template_narrative`).
"""

from dataclasses import dataclass, field
from datetime import datetime

from app.analysis.scoring import ScenarioKind, SentimentAggregate, TechnicalScore

SCENARIO_TR: dict[ScenarioKind, str] = {
    "bullish": "yükseliş",
    "base": "yatay/baz",
    "bearish": "düşüş",
}
_TREND_TR = {"up": "yükseliş eğiliminde", "down": "düşüş eğiliminde", "sideways": "yatay"}
_MOM_TR = {"positive": "pozitif", "negative": "negatif", "neutral": "nötr"}
_VOL_TR = {"low": "düşük", "normal": "normal", "high": "yüksek"}
_LABEL_TR = {"bullish": "olumlu", "neutral": "nötr", "bearish": "olumsuz"}


def fnum(x: float, decimals: int = 2) -> str:
    """Turkish number format: 1.234,56"""
    s = f"{abs(x):,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"-{s}" if x < 0 else s


def fsigned(x: float, decimals: int = 2) -> str:
    return ("+" if x > 0 else "") + fnum(x, decimals)


def fpct(ratio: float, decimals: int = 1) -> str:
    """0.0423 -> '%4,2' (absolute value; direction is stated in words)."""
    return f"%{fnum(abs(ratio) * 100, decimals)}"


def fdate(t: datetime) -> str:
    return t.strftime("%d.%m.%Y")


def sentiment_label(score: float | None) -> str | None:
    if score is None:
        return None
    return "bullish" if score > 0.15 else "bearish" if score < -0.15 else "neutral"


@dataclass(frozen=True, slots=True)
class FactInputs:
    display_name: str
    currency: str
    is_fund: bool
    interval_label: str  # "günlük" | "haftalık"
    horizon_text: str
    snap: dict[str, float | None]
    last_t: datetime | None
    change_n: int
    change_ratio: float | None
    price_decimals: int
    tech: TechnicalScore
    sentiment: SentimentAggregate
    news_count: int
    window_days: int
    support: list[float]
    resistance: list[float]
    composite: float
    probabilities: dict[ScenarioKind, float]


@dataclass(slots=True)
class Facts:
    lines: list[str] = field(default_factory=list)
    trend: list[str] = field(default_factory=list)
    momentum: list[str] = field(default_factory=list)
    news: list[str] = field(default_factory=list)


def _side(r: float) -> str:
    return "üzerinde" if r >= 0 else "altında"


def build_facts(f: FactInputs) -> Facts:
    s, d = f.snap, f.price_decimals
    out = Facts()
    out.lines.append(f"Analiz ufku: {f.horizon_text}; {f.interval_label} barlar kullanıldı.")
    if s.get("close") is not None and f.last_t is not None:
        out.lines.append(f"Son fiyat {fnum(s['close'] or 0, d)} {f.currency} ({fdate(f.last_t)}).")
    if f.change_ratio is not None:
        verb = "yükseldi" if f.change_ratio >= 0 else "geriledi"
        out.trend.append(f"Son {f.change_n} barda fiyat {fpct(f.change_ratio)} {verb}.")
    for key, label in (("price_vs_sma50", "SMA50"), ("price_vs_ema200", "EMA200")):
        r = s.get(key)
        if r is not None:
            out.trend.append(f"Fiyat {label} seviyesinin {fpct(r)} {_side(r)}.")
    sma20, sma50 = s.get("sma20"), s.get("sma50")
    if sma20 is not None and sma50 is not None:
        rel = "üzerinde" if sma20 >= sma50 else "altında"
        out.trend.append(f"Kısa vadeli ortalama SMA20, SMA50'nin {rel}.")
    rsi = s.get("rsi14")
    if rsi is not None:
        zone = (
            "aşırı alım bölgesinde"
            if rsi >= 70
            else "güçlü bölgede"
            if rsi >= 60
            else "aşırı satım bölgesinde"
            if rsi <= 30
            else "zayıf bölgede"
            if rsi <= 40
            else "nötr bölgede"
        )
        out.momentum.append(f"RSI(14) {fnum(rsi, 1)} ile {zone}.")
    hist = s.get("macd_hist")
    if hist is not None:
        sign = "pozitif" if hist >= 0 else "negatif"
        out.momentum.append(f"MACD histogramı {sign} ({fnum(hist, max(d, 4))}).")
    pb = s.get("bb_percent_b")
    if pb is not None:
        where = (
            "üst bandın üzerinde"
            if pb > 1
            else "alt bandın altında"
            if pb < 0
            else "bandın üst yarısında"
            if pb >= 0.5
            else "bandın alt yarısında"
        )
        out.momentum.append(f"Bollinger %B {fnum(pb, 2)}: fiyat {where}.")
    atr_pct = s.get("atr14_pct")
    if atr_pct is not None:
        out.lines.append(
            f"ATR(14) fiyatın {fpct(atr_pct)} kadarı; oynaklık kendi geçmişine göre "
            f"{_VOL_TR[f.tech.volatility_label]}."
        )
    if f.support or f.resistance:
        sup = " / ".join(fnum(v, d) for v in f.support) or "yok"
        res = " / ".join(fnum(v, d) for v in f.resistance) or "yok"
        out.lines.append(f"Yakın destek seviyeleri: {sup}; yakın direnç seviyeleri: {res}.")

    agg = f.sentiment
    if agg.score is not None:
        label = _LABEL_TR[sentiment_label(agg.score) or "neutral"]
        out.news.append(
            f"Son {f.window_days} günde sembolle ilgili {f.news_count} haber/bildirimden "
            f"{agg.material_count} tanesi finansal açıdan önemli; ağırlıklı haber skoru "
            f"{fsigned(agg.score)} ({label})."
        )
    elif f.is_fund:
        out.news.append(
            "Fonlar için haber akışı izlenmiyor; skor yalnızca fiyat verisine dayanıyor."
        )
    else:
        out.news.append(
            f"Son {f.window_days} günde finansal açıdan önemli haber/bildirim bulunamadı "
            f"({f.news_count} etiketli kayıt); skor ağırlıklı olarak teknik verilere dayanıyor."
        )
    tech = "yok" if f.tech.score is None else fsigned(f.tech.score)
    sent = "yok" if agg.score is None else fsigned(agg.score)
    out.lines.append(
        f"Teknik skor {tech}, haber skoru {sent}, birleşik skor {fsigned(f.composite)} "
        "(ölçek -1 ile +1 arası)."
    )
    p = f.probabilities
    out.lines.append(
        f"Senaryo olasılıkları: yükseliş {fpct(p['bullish'])}, baz {fpct(p['base'])}, "
        f"düşüş {fpct(p['bearish'])}."
    )
    if f.is_fund:
        out.lines.append(
            "Fon fiyatı günde bir kez açıklanan birim pay değeridir; gün içi aralık yoktur."
        )
    return out


def all_fact_lines(facts: Facts) -> list[str]:
    return [*facts.lines[:2], *facts.trend, *facts.momentum, *facts.news, *facts.lines[2:]]


@dataclass(frozen=True, slots=True)
class Narrative:
    summary: str
    theses: dict[ScenarioKind, str]
    rationale: list[str]
    risks: list[str]


def template_narrative(f: FactInputs, facts: Facts, dominant: ScenarioKind) -> Narrative:
    d = f.price_decimals
    t = f.tech
    p = f.probabilities[dominant]
    summary = (
        f"{f.display_name}: teknik görünüm {_TREND_TR[t.trend_label]}, momentum "
        f"{_MOM_TR[t.momentum_label]}; birleşik skor {fsigned(f.composite)} ile en olası senaryo "
        f"{SCENARIO_TR[dominant]} ({fpct(p)})."
    )
    s0 = fnum(f.support[0], d) if f.support else None
    r0 = fnum(f.resistance[0], d) if f.resistance else None
    theses: dict[ScenarioKind, str] = {
        "bullish": (
            f"Fiyat {r0} direncinin üzerine çıkar ve momentum güçlenirse yükseliş senaryosu "
            "öne çıkabilir."
            if r0
            else "Momentum güçlenir ve fiyat ortalamaların üzerinde kalırsa yükseliş senaryosu "
            "öne çıkabilir."
        ),
        "base": (
            f"Fiyat {s0} – {r0} aralığında kalırsa yatay seyir senaryosu geçerliliğini korur."
            if s0 and r0
            else "Belirgin bir haber ya da teknik kırılım olmazsa yatay seyir senaryosu "
            "geçerliliğini korur."
        ),
        "bearish": (
            f"Fiyat {s0} desteğinin altına inerse düşüş senaryosu ağırlık kazanabilir."
            if s0
            else "Momentum zayıflar ve fiyat ortalamaların altına inerse düşüş senaryosu "
            "ağırlık kazanabilir."
        ),
    }
    rationale = [*facts.trend[:2], *facts.momentum[:2], *facts.news[:1]]
    if len(rationale) < 2:
        rationale += [ln for ln in facts.lines if ln not in rationale][: 2 - len(rationale)]
    risks: list[str] = []
    if t.volatility_label == "high":
        risks.append("Oynaklık yüksek; kısa sürede sert fiyat hareketleri görülebilir.")
    if f.sentiment.score is None and not f.is_fund:
        risks.append("Haber akışı sınırlı; skor ağırlıklı olarak teknik verilere dayanıyor.")
    if (
        f.sentiment.score is not None
        and t.score is not None
        and abs(f.sentiment.score) > 0.2
        and abs(t.score) > 0.2
        and (f.sentiment.score > 0) != (t.score > 0)
    ):
        risks.append("Teknik göstergeler ile haber akışı farklı yönleri işaret ediyor.")
    if f.is_fund:
        risks.append(
            "Fon fiyatı günde bir kez açıklanır; portföydeki varlıkların gün içi hareketi yansımaz."
        )
    if t.missing:
        risks.append(
            "Bazı göstergeler için yeterli fiyat geçmişi yok; sinyaller daha az güvenilir."
        )
    risks.append("Teknik göstergeler geçmiş fiyatlara dayanır ve beklenmedik haberleri öngöremez.")
    return Narrative(summary=summary, theses=theses, rationale=rationale[:6], risks=risks[:5])
