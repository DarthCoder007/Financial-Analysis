"""Turkish fact sentences and template narrative, generated from computed numbers only.

`build_facts` output is (1) the only allowed source of numbers for the LLM narrative and
(2) the raw material of the deterministic fallback narrative (`template_narrative`).
"""

from dataclasses import dataclass, field
from datetime import date, datetime

from app.analysis.chart import ChartView, SessionNote
from app.analysis.factors import AdjustedTechnical, RelativeStrength, VolumeCheck
from app.analysis.scoring import ScenarioKind, SentimentAggregate, TechnicalScore
from app.domain.indicators.chart_structures import Basis, ChartStructure, LevelName
from app.domain.indicators.timeframes import AlignmentKind, Direction, TimeframeAlignment
from app.regime.rules import Regime, RegimeKind
from app.schemas.fundamentals import Fundamentals

REGIME_TR: dict[RegimeKind, str] = {
    "bull": "boğa",
    "sideways": "yatay",
    "bear_volatile": "ayı / yüksek volatilite",
}
SCENARIO_TR: dict[ScenarioKind, str] = {
    "bullish": "yükseliş",
    "base": "yatay/baz",
    "bearish": "düşüş",
}
_TREND_TR = {"up": "yükseliş eğiliminde", "down": "düşüş eğiliminde", "sideways": "yatay"}
_MOM_TR = {"positive": "pozitif", "negative": "negatif", "neutral": "nötr"}
_VOL_TR = {"low": "düşük", "normal": "normal", "high": "yüksek"}
_DIRECTION_TR: dict[Direction, str] = {
    "up": "yukarı yönlü",
    "down": "aşağı yönlü",
    "sideways": "yatay",
}
_ALIGNMENT_TR: dict[AlignmentKind, str] = {
    "aligned_bullish": "iki zaman dilimi birlikte yukarı yönlü",
    "aligned_bearish": "iki zaman dilimi birlikte aşağı yönlü",
    "counter_trend_bounce": "haftalık düşüş içinde tepki yükselişi (boğa tuzağı riski)",
    "pullback_in_uptrend": "haftalık yükseliş içinde geri çekilme",
    "mixed": "zaman dilimleri arasında belirgin bir yön uyumu yok",
}
_BASIS_TR: dict[Basis, str] = {"rsi": "RSI(14)", "macd": "MACD histogramı"}
_LEVEL_TR: dict[LevelName, str] = {
    "support": "yakın destek",
    "resistance": "yakın direnç",
    "sma50": "SMA50",
    "ema200": "EMA200",
}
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
    # composite.v3 layers, None when they do not apply
    adjusted: AdjustedTechnical | None = None
    benchmark_name: str = ""
    regime: Regime | None = None
    strength: RelativeStrength | None = None
    volume: VolumeCheck | None = None
    fundamentals: Fundamentals | None = None
    valuation_effect: float = 0.0
    invalidation_condition: str | None = None
    chart: ChartView = field(default_factory=ChartView)
    alignment_effect: float = 0.0  # on the composite score
    regime_protection: float = 0.0  # on a positive composite score, bear_volatile reversals only
    flow_line: str | None = None  # stories of the last 72 hours
    catalyst_lines: tuple[str, ...] = ()  # extracted from KAP disclosures, third-party text

    @property
    def technical(self) -> float | None:
        return self.adjusted.score if self.adjusted else self.tech.score


@dataclass(slots=True)
class Facts:
    lines: list[str] = field(default_factory=list)
    market: list[str] = field(default_factory=list)
    chart: list[str] = field(default_factory=list)
    layers: list[str] = field(default_factory=list)
    trend: list[str] = field(default_factory=list)
    momentum: list[str] = field(default_factory=list)
    news: list[str] = field(default_factory=list)


def _side(r: float) -> str:
    return "üzerinde" if r >= 0 else "altında"


def _moved(ratio: float) -> str:
    return f"{fpct(ratio)} {'yükseldi' if ratio >= 0 else 'geriledi'}"


def _effect(value: float, what: str = "teknik skora") -> str:
    return f" Bu katmanın {what} etkisi {fsigned(value)}." if abs(value) >= 0.005 else ""


def alignment_lines(a: TimeframeAlignment, effect: float = 0.0) -> list[str]:
    """The story first, then its numbers."""
    w = a.weekly
    position = f"fiyat haftalık EMA20'nin {fpct(w.price_vs_ema20)} {_side(w.price_vs_ema20)}"
    if w.price_vs_sma50 is not None:
        position += f", SMA50'nin {fpct(w.price_vs_sma50)} {_side(w.price_vs_sma50)}"
    return [
        f"Zaman uyumu: haftalık ana trend {_DIRECTION_TR[w.direction]}, günlük görünüm "
        f"{_DIRECTION_TR[a.daily]}; {_ALIGNMENT_TR[a.kind]}.{_effect(effect, 'birleşik skora')}",
        f"Son tamamlanan haftada ({fdate(w.as_of)}) {position}; haftalık EMA20 son 8 haftada "
        f"{_moved(w.slope)}.",
    ]


def _confirmation(s: ChartStructure) -> str:
    if s.volume_ratio is None:
        return ""
    state = "hacim onaylı" if s.volume_confirmed else "hacim onayı yok"
    return f" ({state}: 20 günlük ortalamanın {fnum(s.volume_ratio)} katı)"


def structure_line(s: ChartStructure, decimals: int) -> str:
    day = s.day.strftime("%d.%m.%Y")
    if s.kind in ("bullish_divergence", "bearish_divergence"):
        up = s.kind == "bullish_divergence"
        name, what = ("Pozitif", "dip") if up else ("Negatif", "tepe")
        than = ("düşük", "yüksek") if up else ("yüksek", "düşük")
        since = s.since.strftime("%d.%m.%Y") if s.since else day
        basis = " ve ".join(_BASIS_TR[b] for b in s.basis)
        return (
            f"{name} uyumsuzluk: fiyat {since} tarihine göre {day} tarihinde daha {than[0]} {what} "
            f"yaparken {basis} daha {than[1]} {what} yaptı."
        )
    if s.kind == "bollinger_squeeze":
        return (
            "Bollinger sıkışması: bant genişliği son 120 işlem gününün en dar "
            f"{fpct(s.percentile or 0, 0)} diliminde; sıkışma yön göstermez."
        )
    if s.kind in ("squeeze_breakout_up", "squeeze_breakout_down"):
        where = "üst bandın üzerinde" if s.kind == "squeeze_breakout_up" else "alt bandın altında"
        return (
            f"Sıkışma kırılımı: Bollinger sıkışmasının ardından {day} seansı {where} "
            f"kapandı{_confirmation(s)}."
        )
    level = f"{_LEVEL_TR[s.level_name or 'support']} seviyesi ({fnum(s.level or 0.0, decimals)})"
    match s.kind:
        case "support_retest":
            return f"Destek testi: {day} seansında {level} test edildi ve fiyat üzerinde tutundu."
        case "support_breakdown":
            return f"Destek kırılımı: {day} seansında {level} altında kapanış{_confirmation(s)}."
        case "resistance_breakout":
            return f"Direnç kırılımı: {day} seansında {level} üzerinde kapanış{_confirmation(s)}."
        case "resistance_rejection":
            return f"Dirençten dönüş: {day} seansında {level} test edildi ve fiyat altında kaldı."
    raise AssertionError(s.kind)  # pragma: no cover


def session_line(n: SessionNote) -> str:
    """The running session, as context only."""
    where = ""
    if n.vwap_distance is not None:
        where = f" fiyat VWAP'ın {fpct(n.vwap_distance)} {_side(n.vwap_distance)},"
    return (
        f"Devam eden seans (yalnızca bağlam, skora girmez):{where} son bir saatin momentumu "
        f"{_MOM_TR[n.momentum]}."
    )


def alignment_risk(a: TimeframeAlignment | None) -> str | None:
    if a is None or a.kind != "counter_trend_bounce":
        return None
    return (
        "Haftalık ana trend aşağı yönlüyken görülen yükseliş tepki alımı sınırında kalabilir "
        "(boğa tuzağı riski)."
    )


def regime_line(regime: Regime, benchmark: str) -> str:
    return (
        f"Genel piyasa ({benchmark}, {fdate(regime.as_of)} kapanışı): {REGIME_TR[regime.kind]} "
        f"rejimi; endeks son 20 işlem gününde {_moved(regime.return_20d)}, oynaklığı son bir "
        f"yıldaki günlerin {fpct(regime.volatility_percentile, 0)} kadarından yüksek ya da onlara "
        "eşit."
    )


def strength_lines(s: RelativeStrength, benchmark: str, effect: float = 0.0) -> list[str]:
    return [
        f"{fdate(s.as_of)} kapanışına göre son 5 işlem gününde varlık {_moved(s.return_5d)}, "
        f"{benchmark} {_moved(s.benchmark_5d)}; "
        f"son 20 işlem gününde varlık {_moved(s.return_20d)}, {benchmark} "
        f"{_moved(s.benchmark_20d)}.",
        f"Endekse göre fark 5 günde {fsigned(s.alpha_5d * 100, 1)} puan, 20 günde "
        f"{fsigned(s.alpha_20d * 100, 1)} puan.{_effect(effect)}",
    ]


def session_note(
    strength: RelativeStrength | None, benchmark: str, index_session: date | None
) -> str | None:
    """Two parts of one report that end on different sessions of the index. Prices of single
    stocks can arrive a session later than the index."""
    if strength is None or index_session is None or strength.as_of.date() == index_session:
        return None
    return (
        f"Kıyas tarihleri: varlığın {benchmark} ile kıyası {fdate(strength.as_of)}, piyasa geneli "
        f"bölümü {index_session:%d.%m.%Y} kapanışına dayanır; 5 günlük değişimler bu yüzden "
        "farklı olabilir."
    )


def with_note(rationale: list[str], note: str | None) -> list[str]:
    return [*rationale[:5], note] if note else rationale


def volume_line(v: VolumeCheck, score: float | None, effect: float = 0.0) -> str:
    text = f"Son tamamlanan seansta hacim 20 günlük ortalamanın {fnum(v.ratio)} katı"
    if v.level == "low":
        text += "; hareketin hacim teyidi zayıf"
    elif score is not None and v.confirms(score):
        text += "; teknik görünüm yönündeki hareket hacimle teyitli"
    elif v.level == "high":
        text += "; yüksek hacim teknik görünümle aynı yönde değil"
    return f"{text}.{_effect(effect)}"


def valuation_line(v: Fundamentals, effect: float = 0.0) -> str:
    def ratio(value: float | None, name: str, label: str, why: str) -> str:
        if value is not None:
            return f"{label} {fnum(value)}"
        return f"{label} anlamlı değil ({why})" if name in v.not_meaningful else f"{label} yok"

    pe = ratio(v.pe, "pe", "F/K", "zarar ya da 40 üzeri")
    pb = ratio(v.pb, "pb", "PD/DD", "negatif özkaynak ya da 40 üzeri")
    text = f"Temel göstergeler ({v.source}): {pe}, {pb}."
    return text + _effect(effect, "birleşik skora")


def market_risk(regime: Regime | None, benchmark: str) -> str | None:
    """Added to the risks of every report written in a bear_volatile market."""
    if regime is None or regime.kind != "bear_volatile":
        return None
    return (
        f"Genel piyasa baskısı: {benchmark} ayı / yüksek volatilite rejiminde; endeksteki "
        "hareketler tekil görünümü hızla bozabilir, dönüş sinyalleri daha az güvenilirdir."
    )


def with_market_risk(risks: list[str], f: FactInputs) -> list[str]:
    risk = market_risk(f.regime, f.benchmark_name)
    return [risk, *risks][:5] if risk else risks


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

    chart = f.chart
    if chart.alignment is not None:
        story, numbers = alignment_lines(chart.alignment, f.alignment_effect)
        out.chart.append(story)
    out.chart += [structure_line(s, d) for s in chart.structures]
    if chart.alignment is not None:
        out.chart.append(numbers)
    if chart.session is not None:
        out.chart.append(session_line(chart.session))

    adjusted = f.adjusted
    if f.regime is not None:
        out.market.append(regime_line(f.regime, f.benchmark_name))
    if f.strength is not None:
        effect = adjusted.relative_strength if adjusted else 0.0
        out.layers += strength_lines(f.strength, f.benchmark_name, effect)
    if f.volume is not None:
        effect = adjusted.volume if adjusted else 0.0
        out.layers.append(volume_line(f.volume, f.technical, effect))
    if adjusted is not None and adjusted.regime:
        out.layers.append(
            "Zayıf piyasa rejiminde aşırı satım sinyali yarım ağırlıkla sayıldı."
            + _effect(adjusted.regime)
        )
    if f.regime_protection:
        out.layers.append(
            "Zayıf piyasa rejiminde dönüş sinyaline dayanan pozitif birleşik skor yarım sayıldı."
            + _effect(f.regime_protection, "birleşik skora")
        )
    if f.fundamentals is not None:
        out.layers.append(valuation_line(f.fundamentals, f.valuation_effect))

    agg = f.sentiment
    if agg.score is not None:
        label = _LABEL_TR[sentiment_label(agg.score) or "neutral"]
        out.news.append(
            f"Son {f.window_days} günde sembolle ilgili {f.news_count} haber/bildirimden "
            f"{agg.material_count} tanesi finansal açıdan önemli; ağırlıklı haber skoru "
            f"{fsigned(agg.score)} ({label})."
        )
        if f.flow_line:
            out.news.append(f.flow_line)
    elif f.is_fund:
        out.news.append(
            "Fonlar için haber akışı izlenmiyor; skor yalnızca fiyat verisine dayanıyor."
        )
    else:
        out.news.append(
            f"Son {f.window_days} günde finansal açıdan önemli haber/bildirim bulunamadı "
            f"({f.news_count} etiketli kayıt); skor ağırlıklı olarak teknik verilere dayanıyor."
        )
    tech = "yok" if f.technical is None else fsigned(f.technical)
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
    if f.invalidation_condition:
        out.lines.append(f"Geçersiz kılma seviyesi: {f.invalidation_condition}.")
    if f.is_fund:
        out.lines.append(
            "Fon fiyatı günde bir kez açıklanan birim pay değeridir; gün içi aralık yoktur."
        )
    return out


def all_fact_lines(facts: Facts) -> list[str]:
    return [
        *facts.lines[:2],
        *facts.market,
        *facts.chart,
        *facts.trend,
        *facts.momentum,
        *facts.layers,
        *facts.news,
        *facts.lines[2:],
    ]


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
    momentum = facts.momentum[: 1 if facts.layers else 2]
    layers = [ln for ln in facts.layers[1:] if "etkisi" in ln or "hacim" in ln][:1]
    chart = facts.chart[: len(f.chart.structures) + (f.chart.alignment is not None)][:2]
    trend = facts.trend[: 1 if chart else 2]
    momentum = momentum[: 2 - len(chart)]
    rationale = [*chart, *trend, *momentum, *layers, *f.catalyst_lines[:1], *facts.news[:1]]
    if len(rationale) < 2:
        rationale += [ln for ln in facts.lines if ln not in rationale][: 2 - len(rationale)]
    bounce = alignment_risk(f.chart.alignment)
    risks: list[str] = [bounce] if bounce else []
    if t.volatility_label == "high":
        risks.append("Oynaklık yüksek; kısa sürede sert fiyat hareketleri görülebilir.")
    if f.volume is not None and f.volume.level == "low":
        risks.append("Son seansın hacmi düşük; fiyat hareketinin teyidi zayıf.")
    if f.sentiment.score is None and not f.is_fund:
        risks.append("Haber akışı sınırlı; skor ağırlıklı olarak teknik verilere dayanıyor.")
    if (
        f.sentiment.score is not None
        and f.technical is not None
        and abs(f.sentiment.score) > 0.2
        and abs(f.technical) > 0.2
        and (f.sentiment.score > 0) != (f.technical > 0)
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
