"""Fact sentences and template narrative, generated from computed numbers only.

`build_facts` output is (1) the only allowed source of numbers for the LLM narrative and
(2) the raw material of the deterministic fallback narrative (`template_narrative`).
Sentences and number formats follow the language of the request (``app.core.language``):
Turkish ``1.234,56`` / ``%4,2`` / ``20.11.2026``, English ``1,234.56`` / ``4.2%`` / ``20 Nov 2026``.
"""

from dataclasses import dataclass, field
from datetime import date, datetime

from app.analysis.chart import ChartView, SessionNote
from app.analysis.factors import AdjustedTechnical, RelativeStrength, VolumeCheck
from app.analysis.scoring import ScenarioKind, SentimentAggregate, TechnicalScore
from app.core.language import Lang, Localized, current_lang, pick
from app.domain.indicators.chart_structures import Basis, ChartStructure, LevelName
from app.domain.indicators.timeframes import AlignmentKind, Direction, TimeframeAlignment
from app.regime.rules import Regime, RegimeKind
from app.schemas.fundamentals import Fundamentals

L = Localized
REGIME_TEXT: dict[RegimeKind, Localized] = {
    "bull": L("boğa", "bull"),
    "sideways": L("yatay", "sideways"),
    "bear_volatile": L("ayı / yüksek volatilite", "bear / high volatility"),
}
SCENARIO_TEXT: dict[ScenarioKind, Localized] = {
    "bullish": L("yükseliş", "bullish"),
    "base": L("yatay/baz", "sideways/base"),
    "bearish": L("düşüş", "bearish"),
}
_TREND = {
    "up": L("yükseliş eğiliminde", "trending up"),
    "down": L("düşüş eğiliminde", "trending down"),
    "sideways": L("yatay", "sideways"),
}
_MOM = {
    "positive": L("pozitif", "positive"),
    "negative": L("negatif", "negative"),
    "neutral": L("nötr", "neutral"),
}
_VOL = {"low": L("düşük", "low"), "normal": L("normal", "normal"), "high": L("yüksek", "high")}
_DIRECTION: dict[Direction, Localized] = {
    "up": L("yukarı yönlü", "up"),
    "down": L("aşağı yönlü", "down"),
    "sideways": L("yatay", "sideways"),
}
_ALIGNMENT: dict[AlignmentKind, Localized] = {
    "aligned_bullish": L(
        "iki zaman dilimi birlikte yukarı yönlü", "both timeframes point up together"
    ),
    "aligned_bearish": L(
        "iki zaman dilimi birlikte aşağı yönlü", "both timeframes point down together"
    ),
    "counter_trend_bounce": L(
        "haftalık düşüş içinde tepki yükselişi (boğa tuzağı riski)",
        "a relief rally within a weekly downtrend (bull trap risk)",
    ),
    "pullback_in_uptrend": L(
        "haftalık yükseliş içinde geri çekilme", "a pullback within a weekly uptrend"
    ),
    "mixed": L(
        "zaman dilimleri arasında belirgin bir yön uyumu yok",
        "the timeframes do not agree on a clear direction",
    ),
}
_BASIS: dict[Basis, Localized] = {
    "rsi": L("RSI(14)", "RSI(14)"),
    "macd": L("MACD histogramı", "the MACD histogram"),
}
_LEVEL: dict[LevelName, Localized] = {
    "support": L("yakın destek", "nearby support"),
    "resistance": L("yakın direnç", "nearby resistance"),
    "sma50": L("SMA50", "SMA50"),
    "ema200": L("EMA200", "EMA200"),
}
_LABEL = {
    "bullish": L("olumlu", "positive"),
    "neutral": L("nötr", "neutral"),
    "bearish": L("olumsuz", "negative"),
}
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def fnum(x: float, decimals: int = 2) -> str:
    """1.234,56 in Turkish, 1,234.56 in English."""
    s = f"{abs(x):,.{decimals}f}"
    if current_lang() is Lang.TR:
        s = s.replace(",", "_").replace(".", ",").replace("_", ".")
    return f"-{s}" if x < 0 else s


def fsigned(x: float, decimals: int = 2) -> str:
    return ("+" if x > 0 else "") + fnum(x, decimals)


def fpct(ratio: float, decimals: int = 1) -> str:
    """0.0423 -> '%4,2' / '4.2%' (absolute value; direction is stated in words)."""
    value = fnum(abs(ratio) * 100, decimals)
    return pick(f"%{value}", f"{value}%")


def fday(d: date) -> str:
    """20.11.2026 in Turkish, 20 Nov 2026 in English (day first, no month/day confusion)."""
    return pick(d.strftime("%d.%m.%Y"), f"{d.day} {_MONTHS[d.month - 1]} {d.year}")


def fdate(t: datetime) -> str:
    return fday(t.date())


def sentiment_label(score: float | None) -> str | None:
    if score is None:
        return None
    return "bullish" if score > 0.15 else "bearish" if score < -0.15 else "neutral"


@dataclass(frozen=True, slots=True)
class FactInputs:
    display_name: str
    currency: str
    is_fund: bool
    interval_label: str  # "günlük" | "haftalık" (in the request language)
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
    sector_name: str = ""  # of the sector index, in the request language
    sector_strength: RelativeStrength | None = None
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
    return pick("üzerinde", "above") if r >= 0 else pick("altında", "below")


def _moved(ratio: float) -> str:
    if ratio >= 0:
        return pick(f"{fpct(ratio)} yükseldi", f"rose {fpct(ratio)}")
    return pick(f"{fpct(ratio)} geriledi", f"fell {fpct(ratio)}")


def _effect(value: float, composite: bool = False) -> str:
    if abs(value) < 0.005:
        return ""
    if composite:
        return pick(
            f" Bu katmanın birleşik skora etkisi {fsigned(value)}.",
            f" This layer's effect on the composite score is {fsigned(value)}.",
        )
    return pick(
        f" Bu katmanın teknik skora etkisi {fsigned(value)}.",
        f" This layer's effect on the technical score is {fsigned(value)}.",
    )


def _pct_of(ratio: float, what: str) -> str:
    """'EMA20'nin %4,2 üzerinde' / '4.2% above EMA20'."""
    return pick(f"{what}'nin {fpct(ratio)} {_side(ratio)}", f"{fpct(ratio)} {_side(ratio)} {what}")


def alignment_lines(a: TimeframeAlignment, effect: float = 0.0) -> list[str]:
    """The story first, then its numbers."""
    w = a.weekly
    position = pick(
        f"fiyat haftalık {_pct_of(w.price_vs_ema20, 'EMA20')}",
        f"the price was {_pct_of(w.price_vs_ema20, 'the weekly EMA20')}",
    )
    if w.price_vs_sma50 is not None:
        position += f", {_pct_of(w.price_vs_sma50, 'SMA50')}"
    story = pick(
        f"Zaman uyumu: haftalık ana trend {_DIRECTION[w.direction].get()}, günlük görünüm "
        f"{_DIRECTION[a.daily].get()}; {_ALIGNMENT[a.kind].get()}.",
        f"Timeframes: the weekly main trend is {_DIRECTION[w.direction].get()}, the daily view "
        f"{_DIRECTION[a.daily].get()}; {_ALIGNMENT[a.kind].get()}.",
    )
    numbers = pick(
        f"Son tamamlanan haftada ({fdate(w.as_of)}) {position}; haftalık EMA20 son 8 haftada "
        f"{_moved(w.slope)}.",
        f"In the last completed week ({fdate(w.as_of)}) {position}; the weekly EMA20 "
        f"{_moved(w.slope)} over the last 8 weeks.",
    )
    return [story + _effect(effect, composite=True), numbers]


def _confirmation(s: ChartStructure) -> str:
    if s.volume_ratio is None:
        return ""
    ratio = fnum(s.volume_ratio)
    if s.volume_confirmed:
        return pick(
            f" (hacim onaylı: 20 günlük ortalamanın {ratio} katı)",
            f" (volume confirmed: {ratio} times the 20-day average)",
        )
    return pick(
        f" (hacim onayı yok: 20 günlük ortalamanın {ratio} katı)",
        f" (no volume confirmation: {ratio} times the 20-day average)",
    )


def _divergence(s: ChartStructure, day: str) -> str:
    up = s.kind == "bullish_divergence"
    since = fday(s.since) if s.since else day
    basis = pick(" ve ", " and ").join(_BASIS[b].get() for b in s.basis)
    if current_lang() is Lang.EN:
        name = "Bullish divergence" if up else "Bearish divergence"
        price, other = ("a lower low", "a higher low") if up else ("a higher high", "a lower high")
        return (
            f"{name}: on {day} the price made {price} than on {since} while {basis} made {other}."
        )
    name, what = ("Pozitif", "dip") if up else ("Negatif", "tepe")
    than = ("düşük", "yüksek") if up else ("yüksek", "düşük")
    return (
        f"{name} uyumsuzluk: fiyat {since} tarihine göre {day} tarihinde daha {than[0]} {what} "
        f"yaparken {basis} daha {than[1]} {what} yaptı."
    )


def structure_line(s: ChartStructure, decimals: int) -> str:
    day = fday(s.day)
    if s.kind in ("bullish_divergence", "bearish_divergence"):
        return _divergence(s, day)
    if s.kind == "bollinger_squeeze":
        share = fpct(s.percentile or 0, 0)
        return pick(
            "Bollinger sıkışması: bant genişliği son 120 işlem gününün en dar "
            f"{share} diliminde; sıkışma yön göstermez.",
            f"Bollinger squeeze: the band width is in the narrowest {share} of the last 120 "
            "trading days; a squeeze shows no direction.",
        )
    if s.kind in ("squeeze_breakout_up", "squeeze_breakout_down"):
        up = s.kind == "squeeze_breakout_up"
        where = pick(
            "üst bandın üzerinde" if up else "alt bandın altında",
            "above the upper band" if up else "below the lower band",
        )
        return pick(
            f"Sıkışma kırılımı: Bollinger sıkışmasının ardından {day} seansı {where} "
            f"kapandı{_confirmation(s)}.",
            f"Squeeze breakout: after a Bollinger squeeze the {day} session closed {where}"
            f"{_confirmation(s)}.",
        )
    name = _LEVEL[s.level_name or "support"].get()
    value = fnum(s.level or 0.0, decimals)
    level = pick(f"{name} seviyesi ({value})", f"the {name} level ({value})")
    match s.kind:
        case "support_retest":
            return pick(
                f"Destek testi: {day} seansında {level} test edildi ve fiyat üzerinde tutundu.",
                f"Support test: in the {day} session {level} was tested and the price held "
                "above it.",
            )
        case "support_breakdown":
            return pick(
                f"Destek kırılımı: {day} seansında {level} altında kapanış{_confirmation(s)}.",
                f"Support breakdown: the {day} session closed below {level}{_confirmation(s)}.",
            )
        case "resistance_breakout":
            return pick(
                f"Direnç kırılımı: {day} seansında {level} üzerinde kapanış{_confirmation(s)}.",
                f"Resistance breakout: the {day} session closed above {level}{_confirmation(s)}.",
            )
        case "resistance_rejection":
            return pick(
                f"Dirençten dönüş: {day} seansında {level} test edildi ve fiyat altında kaldı.",
                f"Resistance rejection: in the {day} session {level} was tested and the price "
                "stayed below it.",
            )
    raise AssertionError(s.kind)  # pragma: no cover


def session_line(n: SessionNote) -> str:
    """The running session, as context only."""
    where = ""
    if n.vwap_distance is not None:
        where = pick(
            f" fiyat VWAP'ın {fpct(n.vwap_distance)} {_side(n.vwap_distance)},",
            f" the price is {fpct(n.vwap_distance)} {_side(n.vwap_distance)} VWAP,",
        )
    momentum = _MOM[n.momentum].get()
    return pick(
        f"Devam eden seans (yalnızca bağlam, skora girmez):{where} son bir saatin momentumu "
        f"{momentum}.",
        f"Running session (context only, not scored):{where} the momentum of the last hour is "
        f"{momentum}.",
    )


def alignment_risk(a: TimeframeAlignment | None) -> str | None:
    if a is None or a.kind != "counter_trend_bounce":
        return None
    return pick(
        "Haftalık ana trend aşağı yönlüyken görülen yükseliş tepki alımı sınırında kalabilir "
        "(boğa tuzağı riski).",
        "A rise while the weekly main trend points down can stay a relief rally (bull trap risk).",
    )


def regime_line(regime: Regime, benchmark: str) -> str:
    kind = REGIME_TEXT[regime.kind].get()
    vol = fpct(regime.volatility_percentile, 0)
    return pick(
        f"Genel piyasa ({benchmark}, {fdate(regime.as_of)} kapanışı): {kind} "
        f"rejimi; endeks son 20 işlem gününde {_moved(regime.return_20d)}, oynaklığı son bir "
        f"yıldaki günlerin {vol} kadarından yüksek ya da onlara eşit.",
        f"Overall market ({benchmark}, close of {fdate(regime.as_of)}): {kind} regime; "
        f"the index {_moved(regime.return_20d)} over the last 20 trading days, and its "
        f"volatility is higher than or equal to {vol} of the days of the past year.",
    )


def strength_lines(s: RelativeStrength, benchmark: str, effect: float = 0.0) -> list[str]:
    a5, a20 = fsigned(s.alpha_5d * 100, 1), fsigned(s.alpha_20d * 100, 1)
    return [
        pick(
            f"{fdate(s.as_of)} kapanışına göre son 5 işlem gününde varlık {_moved(s.return_5d)}, "
            f"{benchmark} {_moved(s.benchmark_5d)}; "
            f"son 20 işlem gününde varlık {_moved(s.return_20d)}, {benchmark} "
            f"{_moved(s.benchmark_20d)}.",
            f"As of the {fdate(s.as_of)} close, over the last 5 trading days the asset "
            f"{_moved(s.return_5d)} and {benchmark} {_moved(s.benchmark_5d)}; over the last 20 "
            f"trading days the asset {_moved(s.return_20d)} and {benchmark} "
            f"{_moved(s.benchmark_20d)}.",
        ),
        pick(
            f"Endekse göre fark 5 günde {a5} puan, 20 günde {a20} puan.",
            f"The gap to the index is {a5} points over 5 days and {a20} points over 20 days.",
        )
        + _effect(effect),
    ]


def sector_line(s: RelativeStrength, index: str) -> str:
    """Context only: the sector comparison does not enter the score."""
    a5, a20 = fsigned(s.alpha_5d * 100, 1), fsigned(s.alpha_20d * 100, 1)
    return pick(
        f"Sektör kıyası ({index}, {fdate(s.as_of)} kapanışı): son 5 işlem gününde varlık "
        f"{_moved(s.return_5d)}, sektör endeksi {_moved(s.benchmark_5d)}; fark 5 günde {a5}, "
        f"20 günde {a20} puan. Sektör kıyası bağlamdır, skora girmez.",
        f"Sector comparison ({index}, close of {fdate(s.as_of)}): over the last 5 trading days "
        f"the asset {_moved(s.return_5d)} and the sector index {_moved(s.benchmark_5d)}; the gap "
        f"is {a5} points over 5 days and {a20} points over 20 days. The sector comparison is "
        "context and does not enter the score.",
    )


def session_note(
    strength: RelativeStrength | None, benchmark: str, index_session: date | None
) -> str | None:
    """Two parts of one report that end on different sessions of the index. Prices of single
    stocks can arrive a session later than the index."""
    if strength is None or index_session is None or strength.as_of.date() == index_session:
        return None
    return pick(
        f"Kıyas tarihleri: varlığın {benchmark} ile kıyası {fdate(strength.as_of)}, piyasa geneli "
        f"bölümü {fday(index_session)} kapanışına dayanır; 5 günlük değişimler bu yüzden "
        "farklı olabilir.",
        f"Comparison dates: the comparison with {benchmark} rests on the {fdate(strength.as_of)} "
        f"close, the overall market part on the {fday(index_session)} close; the 5-day changes "
        "can differ for this reason.",
    )


def with_note(rationale: list[str], note: str | None) -> list[str]:
    return [*rationale[:5], note] if note else rationale


def volume_line(v: VolumeCheck, score: float | None, effect: float = 0.0) -> str:
    ratio = fnum(v.ratio)
    text = pick(
        f"Son tamamlanan seansta hacim 20 günlük ortalamanın {ratio} katı",
        f"Volume in the last completed session was {ratio} times the 20-day average",
    )
    if v.level == "low":
        text += pick("; hareketin hacim teyidi zayıf", "; volume barely confirms the move")
    elif score is not None and v.confirms(score):
        text += pick(
            "; teknik görünüm yönündeki hareket hacimle teyitli",
            "; volume confirms the move in the direction of the technical view",
        )
    elif v.level == "high":
        text += pick(
            "; yüksek hacim teknik görünümle aynı yönde değil",
            "; the high volume does not point the same way as the technical view",
        )
    return f"{text}.{_effect(effect)}"


def valuation_line(v: Fundamentals, effect: float = 0.0) -> str:
    def ratio(value: float | None, name: str, label: str, why: Localized) -> str:
        if value is not None:
            return f"{label} {fnum(value)}"
        if name in v.not_meaningful:
            return pick(f"{label} anlamlı değil ({why.tr})", f"{label} not meaningful ({why.en})")
        return pick(f"{label} yok", f"{label} not available")

    pe = ratio(v.pe, "pe", pick("F/K", "P/E"), L("zarar ya da 40 üzeri", "a loss or above 40"))
    pb = ratio(
        v.pb,
        "pb",
        pick("PD/DD", "P/B"),
        L("negatif özkaynak ya da 40 üzeri", "negative equity or above 40"),
    )
    text = pick(
        f"Temel göstergeler ({v.source}): {pe}, {pb}.", f"Key figures ({v.source}): {pe}, {pb}."
    )
    return text + _effect(effect, composite=True)


def market_risk(regime: Regime | None, benchmark: str) -> str | None:
    """Added to the risks of every report written in a bear_volatile market."""
    if regime is None or regime.kind != "bear_volatile":
        return None
    return pick(
        f"Genel piyasa baskısı: {benchmark} ayı / yüksek volatilite rejiminde; endeksteki "
        "hareketler tekil görünümü hızla bozabilir, dönüş sinyalleri daha az güvenilirdir.",
        f"Market-wide pressure: {benchmark} is in a bear / high volatility regime; moves of the "
        "index can quickly spoil the single picture, and reversal signals are less reliable.",
    )


def with_market_risk(risks: list[str], f: FactInputs) -> list[str]:
    risk = market_risk(f.regime, f.benchmark_name)
    return [risk, *risks][:5] if risk else risks


def _rsi_zone(rsi: float) -> str:
    if rsi >= 70:
        return pick("aşırı alım bölgesinde", "in the overbought zone")
    if rsi >= 60:
        return pick("güçlü bölgede", "in the strong zone")
    if rsi <= 30:
        return pick("aşırı satım bölgesinde", "in the oversold zone")
    if rsi <= 40:
        return pick("zayıf bölgede", "in the weak zone")
    return pick("nötr bölgede", "in the neutral zone")


def _band(pb: float) -> str:
    if pb > 1:
        return pick("üst bandın üzerinde", "above the upper band")
    if pb < 0:
        return pick("alt bandın altında", "below the lower band")
    if pb >= 0.5:
        return pick("bandın üst yarısında", "in the upper half of the band")
    return pick("bandın alt yarısında", "in the lower half of the band")


def _price_lines(f: FactInputs, out: Facts) -> None:
    s, d = f.snap, f.price_decimals
    out.lines.append(
        pick(
            f"Analiz ufku: {f.horizon_text}; {f.interval_label} barlar kullanıldı.",
            f"Analysis horizon: {f.horizon_text}; {f.interval_label} bars were used.",
        )
    )
    if s.get("close") is not None and f.last_t is not None:
        price = f"{fnum(s['close'] or 0, d)} {f.currency}"
        out.lines.append(
            pick(
                f"Son fiyat {price} ({fdate(f.last_t)}).",
                f"Last price {price} ({fdate(f.last_t)}).",
            )
        )
    if f.change_ratio is not None:
        out.trend.append(
            pick(
                f"Son {f.change_n} barda fiyat {_moved(f.change_ratio)}.",
                f"Over the last {f.change_n} bars the price {_moved(f.change_ratio)}.",
            )
        )
    for key, label in (("price_vs_sma50", "SMA50"), ("price_vs_ema200", "EMA200")):
        r = s.get(key)
        if r is not None:
            out.trend.append(
                pick(
                    f"Fiyat {label} seviyesinin {fpct(r)} {_side(r)}.",
                    f"The price is {fpct(r)} {_side(r)} {label}.",
                )
            )
    sma20, sma50 = s.get("sma20"), s.get("sma50")
    if sma20 is not None and sma50 is not None:
        out.trend.append(
            pick(
                f"Kısa vadeli ortalama SMA20, SMA50'nin {_side(sma20 - sma50)}.",
                f"The short-term average SMA20 is {_side(sma20 - sma50)} SMA50.",
            )
        )
    rsi = s.get("rsi14")
    if rsi is not None:
        out.momentum.append(
            pick(
                f"RSI(14) {fnum(rsi, 1)} ile {_rsi_zone(rsi)}.",
                f"RSI(14) at {fnum(rsi, 1)} is {_rsi_zone(rsi)}.",
            )
        )
    hist = s.get("macd_hist")
    if hist is not None:
        sign = _MOM["positive" if hist >= 0 else "negative"].get()
        value = fnum(hist, max(d, 4))
        out.momentum.append(
            pick(f"MACD histogramı {sign} ({value}).", f"The MACD histogram is {sign} ({value}).")
        )
    pb = s.get("bb_percent_b")
    if pb is not None:
        out.momentum.append(
            pick(
                f"Bollinger %B {fnum(pb, 2)}: fiyat {_band(pb)}.",
                f"Bollinger %B {fnum(pb, 2)}: the price is {_band(pb)}.",
            )
        )
    atr_pct = s.get("atr14_pct")
    if atr_pct is not None:
        vol = _VOL[f.tech.volatility_label].get()
        out.lines.append(
            pick(
                f"ATR(14) fiyatın {fpct(atr_pct)} kadarı; oynaklık kendi geçmişine göre {vol}.",
                f"ATR(14) is {fpct(atr_pct)} of the price; volatility is {vol} against its own "
                "history.",
            )
        )
    if f.support or f.resistance:
        none = pick("yok", "none")
        sup = " / ".join(fnum(v, d) for v in f.support) or none
        res = " / ".join(fnum(v, d) for v in f.resistance) or none
        out.lines.append(
            pick(
                f"Yakın destek seviyeleri: {sup}; yakın direnç seviyeleri: {res}.",
                f"Nearby support levels: {sup}; nearby resistance levels: {res}.",
            )
        )


def _layer_lines(f: FactInputs, out: Facts) -> None:
    adjusted = f.adjusted
    if f.regime is not None:
        out.market.append(regime_line(f.regime, f.benchmark_name))
    if f.strength is not None:
        effect = adjusted.relative_strength if adjusted else 0.0
        out.layers += strength_lines(f.strength, f.benchmark_name, effect)
    if f.sector_strength is not None:
        out.layers.append(sector_line(f.sector_strength, f.sector_name))
    if f.volume is not None:
        effect = adjusted.volume if adjusted else 0.0
        out.layers.append(volume_line(f.volume, f.technical, effect))
    if adjusted is not None and adjusted.regime:
        out.layers.append(
            pick(
                "Zayıf piyasa rejiminde aşırı satım sinyali yarım ağırlıkla sayıldı.",
                "In a weak market regime the oversold signal was counted at half weight.",
            )
            + _effect(adjusted.regime)
        )
    if f.regime_protection:
        out.layers.append(
            pick(
                "Zayıf piyasa rejiminde dönüş sinyaline dayanan pozitif birleşik skor yarım "
                "sayıldı.",
                "In a weak market regime a positive composite score resting on a reversal "
                "signal was counted at half.",
            )
            + _effect(f.regime_protection, composite=True)
        )
    if f.fundamentals is not None:
        out.layers.append(valuation_line(f.fundamentals, f.valuation_effect))


def _news_lines(f: FactInputs, out: Facts) -> None:
    agg = f.sentiment
    if agg.score is not None:
        label = _LABEL[sentiment_label(agg.score) or "neutral"].get()
        out.news.append(
            pick(
                f"Son {f.window_days} günde sembolle ilgili {f.news_count} haber/bildirimden "
                f"{agg.material_count} tanesi finansal açıdan önemli; ağırlıklı haber skoru "
                f"{fsigned(agg.score)} ({label}).",
                f"Of {f.news_count} news items/disclosures about the symbol in the last "
                f"{f.window_days} days, {agg.material_count} are financially material; the "
                f"weighted news score is {fsigned(agg.score)} ({label}).",
            )
        )
        if f.flow_line:
            out.news.append(f.flow_line)
    elif f.is_fund:
        out.news.append(
            pick(
                "Fonlar için haber akışı izlenmiyor; skor yalnızca fiyat verisine dayanıyor.",
                "News is not tracked for funds; the score rests on price data only.",
            )
        )
    else:
        out.news.append(
            pick(
                f"Son {f.window_days} günde finansal açıdan önemli haber/bildirim bulunamadı "
                f"({f.news_count} etiketli kayıt); skor ağırlıklı olarak teknik verilere "
                "dayanıyor.",
                f"No financially material news or disclosure was found in the last "
                f"{f.window_days} days ({f.news_count} labelled items); the score rests mainly on "
                "technical data.",
            )
        )


def build_facts(f: FactInputs) -> Facts:
    out = Facts()
    _price_lines(f, out)

    chart = f.chart
    if chart.alignment is not None:
        story, numbers = alignment_lines(chart.alignment, f.alignment_effect)
        out.chart.append(story)
    out.chart += [structure_line(s, f.price_decimals) for s in chart.structures]
    if chart.alignment is not None:
        out.chart.append(numbers)
    if chart.session is not None:
        out.chart.append(session_line(chart.session))

    _layer_lines(f, out)
    _news_lines(f, out)
    agg = f.sentiment
    none = pick("yok", "none")
    tech = none if f.technical is None else fsigned(f.technical)
    sent = none if agg.score is None else fsigned(agg.score)
    out.lines.append(
        pick(
            f"Teknik skor {tech}, haber skoru {sent}, birleşik skor {fsigned(f.composite)} "
            "(ölçek -1 ile +1 arası).",
            f"Technical score {tech}, news score {sent}, composite score {fsigned(f.composite)} "
            "(scale -1 to +1).",
        )
    )
    p = f.probabilities
    out.lines.append(
        pick(
            f"Senaryo olasılıkları: yükseliş {fpct(p['bullish'])}, baz {fpct(p['base'])}, "
            f"düşüş {fpct(p['bearish'])}.",
            f"Scenario probabilities: bullish {fpct(p['bullish'])}, base {fpct(p['base'])}, "
            f"bearish {fpct(p['bearish'])}.",
        )
    )
    if f.invalidation_condition:
        out.lines.append(
            pick(
                f"Geçersiz kılma seviyesi: {f.invalidation_condition}.",
                f"Invalidation level: {f.invalidation_condition}.",
            )
        )
    if f.is_fund:
        out.lines.append(
            pick(
                "Fon fiyatı günde bir kez açıklanan birim pay değeridir; gün içi aralık yoktur.",
                "A fund price is the unit value published once a day; there is no intraday range.",
            )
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


def _theses(f: FactInputs) -> dict[ScenarioKind, str]:
    d = f.price_decimals
    s0 = fnum(f.support[0], d) if f.support else None
    r0 = fnum(f.resistance[0], d) if f.resistance else None
    return {
        "bullish": (
            pick(
                f"Fiyat {r0} direncinin üzerine çıkar ve momentum güçlenirse yükseliş senaryosu "
                "öne çıkabilir.",
                f"If the price moves above the {r0} resistance and momentum strengthens, the "
                "bullish scenario can come to the fore.",
            )
            if r0
            else pick(
                "Momentum güçlenir ve fiyat ortalamaların üzerinde kalırsa yükseliş senaryosu "
                "öne çıkabilir.",
                "If momentum strengthens and the price stays above its averages, the bullish "
                "scenario can come to the fore.",
            )
        ),
        "base": (
            pick(
                f"Fiyat {s0} – {r0} aralığında kalırsa yatay seyir senaryosu geçerliliğini korur.",
                f"If the price stays in the {s0} – {r0} range, the sideways scenario still holds.",
            )
            if s0 and r0
            else pick(
                "Belirgin bir haber ya da teknik kırılım olmazsa yatay seyir senaryosu "
                "geçerliliğini korur.",
                "Without notable news or a technical break, the sideways scenario still holds.",
            )
        ),
        "bearish": (
            pick(
                f"Fiyat {s0} desteğinin altına inerse düşüş senaryosu ağırlık kazanabilir.",
                f"If the price falls below the {s0} support, the bearish scenario can gain weight.",
            )
            if s0
            else pick(
                "Momentum zayıflar ve fiyat ortalamaların altına inerse düşüş senaryosu "
                "ağırlık kazanabilir.",
                "If momentum weakens and the price falls below its averages, the bearish "
                "scenario can gain weight.",
            )
        ),
    }


def _risks(f: FactInputs) -> list[str]:
    t = f.tech
    bounce = alignment_risk(f.chart.alignment)
    risks: list[str] = [bounce] if bounce else []
    if t.volatility_label == "high":
        risks.append(
            pick(
                "Oynaklık yüksek; kısa sürede sert fiyat hareketleri görülebilir.",
                "Volatility is high; sharp price moves can occur within a short time.",
            )
        )
    if f.volume is not None and f.volume.level == "low":
        risks.append(
            pick(
                "Son seansın hacmi düşük; fiyat hareketinin teyidi zayıf.",
                "Volume in the last session was low; the price move is weakly confirmed.",
            )
        )
    if f.sentiment.score is None and not f.is_fund:
        risks.append(
            pick(
                "Haber akışı sınırlı; skor ağırlıklı olarak teknik verilere dayanıyor.",
                "The news flow is limited; the score rests mainly on technical data.",
            )
        )
    if (
        f.sentiment.score is not None
        and f.technical is not None
        and abs(f.sentiment.score) > 0.2
        and abs(f.technical) > 0.2
        and (f.sentiment.score > 0) != (f.technical > 0)
    ):
        risks.append(
            pick(
                "Teknik göstergeler ile haber akışı farklı yönleri işaret ediyor.",
                "The technical indicators and the news flow point in different directions.",
            )
        )
    if f.is_fund:
        risks.append(
            pick(
                "Fon fiyatı günde bir kez açıklanır; portföydeki varlıkların gün içi hareketi "
                "yansımaz.",
                "A fund price is published once a day; it does not reflect intraday moves of "
                "its holdings.",
            )
        )
    if t.missing:
        risks.append(
            pick(
                "Bazı göstergeler için yeterli fiyat geçmişi yok; sinyaller daha az güvenilir.",
                "Some indicators lack enough price history; the signals are less reliable.",
            )
        )
    risks.append(
        pick(
            "Teknik göstergeler geçmiş fiyatlara dayanır ve beklenmedik haberleri öngöremez.",
            "Technical indicators rest on past prices and cannot foresee unexpected news.",
        )
    )
    return risks


def template_narrative(f: FactInputs, facts: Facts, dominant: ScenarioKind) -> Narrative:
    t = f.tech
    p = f.probabilities[dominant]
    trend, momentum_label = _TREND[t.trend_label].get(), _MOM[t.momentum_label].get()
    scenario = SCENARIO_TEXT[dominant].get()
    summary = pick(
        f"{f.display_name}: teknik görünüm {trend}, momentum {momentum_label}; birleşik skor "
        f"{fsigned(f.composite)} ile en olası senaryo {scenario} ({fpct(p)}).",
        f"{f.display_name}: the technical view is {trend}, momentum {momentum_label}; with a "
        f"composite score of {fsigned(f.composite)} the most likely scenario is {scenario} "
        f"({fpct(p)}).",
    )
    momentum = facts.momentum[: 1 if facts.layers else 2]
    effect_word, volume_word = pick("etkisi", "effect"), pick("hacim", "olume")
    layers = [ln for ln in facts.layers[1:] if effect_word in ln or volume_word in ln][:1]
    chart = facts.chart[: len(f.chart.structures) + (f.chart.alignment is not None)][:2]
    trend_lines = facts.trend[: 1 if chart else 2]
    momentum = momentum[: 2 - len(chart)]
    rationale = [*chart, *trend_lines, *momentum, *layers, *f.catalyst_lines[:1], *facts.news[:1]]
    if len(rationale) < 2:
        rationale += [ln for ln in facts.lines if ln not in rationale][: 2 - len(rationale)]
    return Narrative(
        summary=summary, theses=_theses(f), rationale=rationale[:6], risks=_risks(f)[:5]
    )
