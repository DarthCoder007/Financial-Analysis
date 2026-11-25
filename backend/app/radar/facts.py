"""Turkish fact sentences and the two-sentence template summary of a radar signal.

Built from computed values only: the facts are the only source of numbers for the LLM summary.
"""

from app.analysis.facts import (
    alignment_lines,
    fnum,
    fsigned,
    strength_lines,
    structure_line,
    volume_line,
)
from app.news.flow import flow_line
from app.news.stories import NewsFlow
from app.radar.rules import Candidate, TechnicalEvent, TechnicalView
from app.schemas.radar import RadarTrigger

_DIRECTION_TR = {"bullish": "olumlu", "bearish": "olumsuz", "neutral": "yönü belirsiz"}
_CAVEAT = {
    "technical_news": "Teknik görünüm ve haber akışı şu an aynı yönde, ancak bu tablo sonraki "
    "fiyat hareketini tek başına göstermez.",
    "catalyst": "Haberin fiyata ne ölçüde yansıyacağı belirsizdir; etki sınırlı kalabilir ya da "
    "önceden fiyatlanmış olabilir.",
    "bear_reversal": "Genel piyasa ayı / yüksek volatilite rejiminde; bu ortamda aşırı satımdan "
    "dönüşler daha az güvenilirdir.",
    "counter_trend": "Haftalık ana trend aşağı yönlü; günlük grafikteki yükseliş tepki alımı "
    "sınırında kalabilir.",
    "thin_volume": "Son seansın hacmi ortalamanın altında kaldı; hareketin hacim teyidi zayıf.",
    "technical": "Göstergeler şu an aynı yönde, ancak bu tablo sonraki fiyat hareketini tek başına "
    "göstermez.",
}
_EVENT_CAVEAT = {
    RadarTrigger.RSI_REVERSAL: "Bu dönüş kısa süreli bir tepki olabilir; eğilimin değiştiğini tek "
    "başına göstermez.",
    RadarTrigger.MACD_CROSS: "MACD kesişimleri sık görülür ve yatay piyasada yanıltıcı olabilir.",
    RadarTrigger.BOLLINGER_BREAK: "Bandın dışına taşmak oynaklığın arttığını gösterir; hareketin "
    "süreceği anlamına gelmez.",
    RadarTrigger.SMA_CROSS: "Ortalama kesişimi gecikmeli bir göstergedir; hareketin bir kısmı "
    "geride kalmış olabilir.",
}


def _event(e: TechnicalEvent) -> str:
    up = e.direction == "bullish"
    match e.trigger:
        case RadarTrigger.RSI_REVERSAL:
            zone, way = ("aşırı satım", "yukarı") if up else ("aşırı alım", "aşağı")
            seen = fnum(e.value, 1)
            return f"RSI(14) {seen} değerini gördükten sonra {zone} bölgesinden {way} döndü"
        case RadarTrigger.MACD_CROSS:
            return f"MACD, sinyal çizgisini {'yukarı' if up else 'aşağı'} kesti"
        case RadarTrigger.BOLLINGER_BREAK:
            move = "üst Bollinger bandının üzerine çıktı"
            return f"fiyat {move if up else 'alt Bollinger bandının altına indi'}"
        case RadarTrigger.SMA_CROSS:
            return f"20 günlük ortalama 50 günlük ortalamayı {'yukarı' if up else 'aşağı'} kesti"
    raise AssertionError(e.trigger)  # pragma: no cover


def _score(c: Candidate, view: TechnicalView | None) -> str | None:
    if not c.technical_news or view is None or view.score is None:
        return None
    side = "güçlü" if c.direction == "bullish" else "zayıf"
    return f"teknik skor {fsigned(view.score)} ile {side} bölgede"


def _news(c: Candidate) -> str | None:
    if not c.catalysts:
        return None
    kap = sum(1 for x in c.catalysts if x.is_kap)
    other = len(c.catalysts) - kap
    parts = []
    if kap:
        parts.append("bir KAP bildirimi" if kap == 1 else f"{kap} KAP bildirimi")
    if other:
        parts.append("bir haber" if other == 1 else f"{other} haber")
    tone = _DIRECTION_TR[c.direction]
    what = " ve ".join(parts)
    if tone == "yönü belirsiz":
        return f"son 24 saatte finansal etkisi önemli ama {tone} {what} yayımlandı"
    return f"son 24 saatte finansal etkisi {tone} değerlendirilen {what} yayımlandı"


def fact_lines(c: Candidate, view: TechnicalView | None, flow: NewsFlow | None = None) -> list[str]:
    raw = [_score(c, view), *(_event(e) for e in c.events), _news(c)]
    lines = [f"{_capital(line)}." for line in raw if line]
    if c.catalysts and (line := flow_line(flow)):
        lines.append(line)
    if view is None or not (c.technical or c.technical_news):
        return lines
    if view.volume is not None:
        lines.append(volume_line(view.volume, 1.0 if c.direction == "bullish" else -1.0))
    if view.strength is not None:
        lines.append(strength_lines(view.strength, view.benchmark_name)[1])
    if view.chart.alignment is not None:
        lines.append(alignment_lines(view.chart.alignment)[0])
    lines += [structure_line(s, _decimals(s.level)) for s in view.chart.structures]
    if view.regime == "bear_volatile":
        lines.append(f"Genel piyasa ({view.benchmark_name}) ayı / yüksek volatilite rejiminde.")
    return lines


def _decimals(level: float | None) -> int:
    return 4 if level is not None and abs(level) < 1 else 2


def chart_lines(c: Candidate, view: TechnicalView | None) -> list[str]:
    """Structured chart state of a chart signal; its sentences are in the facts."""
    if view is None or not (c.technical or c.technical_news):
        return []
    a = view.chart.alignment
    lines = [f"timeframe_alignment: {a.kind}"] if a else []
    if view.chart.structures:
        lines.append("chart_structures: " + ", ".join(s.kind for s in view.chart.structures))
    return lines


def _context_caveat(c: Candidate, view: TechnicalView | None) -> str | None:
    """What the market context says about a purely technical signal."""
    if view is None:
        return None
    reversal = any(e.trigger is RadarTrigger.RSI_REVERSAL for e in c.events)
    if reversal and c.direction == "bullish" and view.regime == "bear_volatile":
        return _CAVEAT["bear_reversal"]
    a = view.chart.alignment
    if c.direction == "bullish" and a is not None and a.kind == "counter_trend_bounce":
        return _CAVEAT["counter_trend"]
    if view.volume is not None and view.volume.level == "low":
        return _CAVEAT["thin_volume"]
    return None


def template_summary(c: Candidate, view: TechnicalView | None) -> str:
    chart = [s for s in (_score(c, view), *(_event(e) for e in c.events)) if s]
    news = _news(c)
    if chart:
        first = "Günlük grafikte " + _join(chart) + (f"; {news}" if news else "")
    elif impact := next((x.impact for x in c.catalysts if x.impact), None):
        first = f"KAP bildirimi: {impact.rstrip('.')}"
    else:
        first = news or ""
    kind = "technical_news" if c.technical_news else "catalyst" if c.catalyst else "technical"
    caveat = _CAVEAT[kind]
    if kind == "technical" and len(c.events) == 1:
        caveat = _EVENT_CAVEAT[c.events[0].trigger]
    if kind == "technical":
        caveat = _context_caveat(c, view) or caveat
    return f"{_capital(first)}. {caveat}"


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " ve " + parts[-1]


def _capital(text: str) -> str:
    head = {"i": "İ", "ı": "I"}.get(text[0], text[0].upper())
    return head + text[1:]
