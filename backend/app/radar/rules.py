"""Deterministic radar rules. Pure functions (no I/O, no clock, no LLM).

They describe what the chart and the news show now. The technical score has no proven directional
skill (ADR 0002), so a match is a reason to look at an asset, never a forecast.

Rules (a signal can satisfy several of them):
  technical_news  |technical score| >= 0.35 and material news of the same direction (high priority)
  technical       RSI reversal, MACD cross, Bollinger break or SMA20/SMA50 cross on the last two
                  daily bars that has not been undone since
  catalyst        high-importance KAP disclosure, or material news with |score| >= 0.5

v2: the technical score has the composite.v3 layers (relative strength, volume, regime). A
breakout or crossover confirmed by volume has medium priority on its own; while the benchmark is
in the bear_volatile regime an oversold reversal does not raise the priority.

Any change to a constant or rule here MUST bump RULES_VERSION (stored with every signal).
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal

import pandas as pd

from app.analysis.chart import ChartView
from app.analysis.factors import RelativeStrength, VolumeCheck, adjust_technical
from app.analysis.scoring import technical_score
from app.domain.indicators.atr import atr
from app.domain.indicators.bollinger import bollinger
from app.domain.indicators.engine import snapshot
from app.domain.indicators.macd import macd
from app.domain.indicators.moving_averages import sma
from app.domain.indicators.rsi import rsi
from app.regime.rules import RegimeKind
from app.schemas.news import CatalystType
from app.schemas.radar import RadarDirection, RadarTrigger

RULES_VERSION = "radar.v2"

SCORE_MIN = 0.35
NEWS_WINDOW = timedelta(hours=24)
STRONG_NEWS = 0.5
RSI_LOW, RSI_HIGH = 32.0, 68.0
RSI_TURN = 1.0  # points RSI has to move away from its extreme
MACD_MIN_STEP = 0.03  # histogram change in ATR units; ignores crosses of a flat line (NAV funds)
EVENT_BARS = 2  # the latest bar and the one before it
DATA_MAX_AGE = timedelta(days=12)  # longer than any holiday: a halted asset has no setup
LEAD_CATALYSTS = 2

Direction = Literal["bullish", "bearish"]
DIRECTIONS: tuple[Direction, ...] = ("bullish", "bearish")
HIGH, MEDIUM, LOW = 3, 2, 1


@dataclass(frozen=True, slots=True)
class TechnicalEvent:
    trigger: RadarTrigger
    direction: Direction
    day: date
    value: float = 0.0  # RSI at its extreme


@dataclass(frozen=True, slots=True)
class TechnicalView:
    score: float | None
    events: tuple[TechnicalEvent, ...]
    as_of: datetime | None
    volume: VolumeCheck | None = None  # last completed session
    strength: RelativeStrength | None = None
    regime: RegimeKind | None = None
    benchmark_name: str = ""
    chart: ChartView = field(default_factory=ChartView)  # context, matches nothing


@dataclass(frozen=True, slots=True)
class Catalyst:
    """A news item scored as financially material."""

    id: str
    kind: str
    title: str
    url: str
    source_name: str
    published_at: datetime
    label: RadarDirection
    score: float
    importance: str
    catalyst_type: CatalystType | None = None  # from the text of a KAP disclosure
    impact: str | None = None
    story: str | None = None  # items of the same story share it

    @property
    def is_kap(self) -> bool:
        return self.kind == "kap_disclosure"

    @property
    def strong(self) -> bool:
        return (self.is_kap and self.importance == "high") or abs(self.score) >= STRONG_NEWS


@dataclass(frozen=True, slots=True)
class Candidate:
    direction: RadarDirection
    priority: int
    technical_news: bool
    technical: bool
    catalyst: bool
    triggers: tuple[RadarTrigger, ...]
    events: tuple[TechnicalEvent, ...]
    catalysts: tuple[Catalyst, ...]  # strongest first, one per story
    fingerprint: str  # what matched, including bar dates and the leading news


def technical_view(
    bars: pd.DataFrame,
    *,
    now: datetime,
    strength: RelativeStrength | None = None,
    volume: VolumeCheck | None = None,
    regime: RegimeKind | None = None,
    benchmark_name: str = "",
    chart: ChartView | None = None,
) -> TechnicalView:
    bars = bars.dropna(subset=["close"])
    if bars.empty:
        return TechnicalView(None, (), None)
    as_of = bars.index[-1].to_pydatetime()
    if now - as_of > DATA_MAX_AGE:
        return TechnicalView(None, (), as_of)
    tech = technical_score(snapshot(bars), bars)
    score = adjust_technical(tech, strength=strength, volume=volume, regime=regime).score
    events = tuple(technical_events(bars))
    return TechnicalView(
        score,
        events,
        as_of,
        volume,
        strength,
        regime,
        benchmark_name,
        chart or ChartView(),
    )


def technical_events(bars: pd.DataFrame) -> list[TechnicalEvent]:
    """Newest event per trigger and direction. NaN (short history) never matches."""
    close = bars["close"]
    r = rsi(close, 14).to_numpy()
    hist = macd(close)["hist"].to_numpy()
    atr14 = atr(bars["high"], bars["low"], close, 14).to_numpy()
    bands = bollinger(close)
    upper, lower = bands["upper"].to_numpy(), bands["lower"].to_numpy()
    gap = (sma(close, 20) - sma(close, 50)).to_numpy()
    c = close.to_numpy()
    last = len(c) - 1
    found: list[TechnicalEvent] = []

    def add(trigger: RadarTrigger, direction: Direction, i: int, value: float = 0.0) -> None:
        if all(e.trigger is not trigger or e.direction != direction for e in found):
            found.append(TechnicalEvent(trigger, direction, bars.index[i].date(), value))

    for i in range(last, max(last - EVENT_BARS, 1), -1):
        for direction in DIRECTIONS:
            up = 1.0 if direction == "bullish" else -1.0

            extreme = r[i - 1] <= RSI_LOW if up > 0 else r[i - 1] >= RSI_HIGH
            turned = up * (r[i] - r[i - 1]) >= RSI_TURN and up * (r[i - 2] - r[i - 1]) >= 0
            holds = up * (r[last] - r[i - 1]) >= RSI_TURN and up * (c[last] - c[i - 1]) > 0
            if extreme and turned and holds:
                add(RadarTrigger.RSI_REVERSAL, direction, i, round(float(r[i - 1]), 1))

            step = up * (hist[i] - hist[i - 1])
            crossed = up * hist[i - 1] <= 0 < up * hist[i]
            if crossed and step >= MACD_MIN_STEP * atr14[i] > 0 and up * hist[last] > 0:
                add(RadarTrigger.MACD_CROSS, direction, i)

            band = upper if up > 0 else lower
            broke = up * (c[i - 1] - band[i - 1]) <= 0 < up * (c[i] - band[i])
            if broke and up * (c[last] - c[i - 1]) > 0:
                add(RadarTrigger.BOLLINGER_BREAK, direction, i)

            if up * gap[i - 1] <= 0 < up * gap[i] and up * gap[last] > 0:
                add(RadarTrigger.SMA_CROSS, direction, i)
    order = list(RadarTrigger)
    return sorted(found, key=lambda e: order.index(e.trigger))


def _event_priority(view: TechnicalView, events: Sequence[TechnicalEvent], sign: int) -> int:
    counted = [
        e
        for e in events
        if not (
            view.regime == "bear_volatile" and sign > 0 and e.trigger is RadarTrigger.RSI_REVERSAL
        )
    ]
    moves = [e for e in counted if e.trigger is not RadarTrigger.RSI_REVERSAL]
    confirmed = bool(moves) and view.volume is not None and view.volume.confirms(sign)
    return MEDIUM if len(counted) > 1 or confirmed else LOW


def evaluate(view: TechnicalView | None, catalysts: Sequence[Catalyst]) -> list[Candidate]:
    """At most one candidate per direction. `view` is None when prices are unavailable."""
    out: list[Candidate] = []
    for direction in DIRECTIONS:
        sign = 1 if direction == "bullish" else -1
        events = tuple(e for e in view.events if e.direction == direction) if view else ()
        aligned = [c for c in catalysts if c.label == direction]
        score = view.score if view else None
        agrees = bool(aligned) and score is not None and sign * score >= SCORE_MIN
        used = aligned if agrees else [c for c in aligned if c.strong]
        strong = any(c.strong for c in used)
        if not (agrees or events or strong):
            continue
        by_events = _event_priority(view, events, sign) if view else LOW
        out.append(
            _candidate(
                direction,
                priority=HIGH if agrees else MEDIUM if strong else by_events,
                technical_news=agrees,
                catalyst=strong,
                events=events,
                catalysts=used,
            )
        )
    undirected = [c for c in catalysts if c.label == "neutral" and c.is_kap and c.strong]
    if undirected:
        out.append(
            _candidate(
                "neutral",
                priority=MEDIUM,
                technical_news=False,
                catalyst=True,
                events=(),
                catalysts=undirected,
            )
        )
    return out


def _one_per_story(ranked: Sequence[Catalyst]) -> tuple[Catalyst, ...]:
    seen: set[str] = set()
    leads = []
    for c in ranked:
        story = c.story or c.id
        if story not in seen:
            seen.add(story)
            leads.append(c)
    return tuple(leads)


def _candidate(
    direction: RadarDirection,
    *,
    priority: int,
    technical_news: bool,
    catalyst: bool,
    events: tuple[TechnicalEvent, ...],
    catalysts: Sequence[Catalyst],
) -> Candidate:
    ranked = sorted(catalysts, key=lambda c: (not c.is_kap, -abs(c.score), c.published_at, c.id))
    # What matched is settled: copies of a story would only push other stories off the card.
    leads = _one_per_story(ranked)
    triggers = [RadarTrigger.TECHNICAL_STRENGTH] if technical_news else []
    triggers += [e.trigger for e in events]
    if any(c.is_kap for c in ranked):
        triggers.append(RadarTrigger.KAP)
    if any(not c.is_kap for c in ranked):
        triggers.append(RadarTrigger.NEWS)
    parts = [
        f"agrees={technical_news}",
        *sorted(f"{e.trigger.value}@{e.day.isoformat()}" for e in events),
        *(c.id for c in leads[:LEAD_CATALYSTS]),
    ]
    return Candidate(
        direction=direction,
        priority=priority,
        technical_news=technical_news,
        technical=bool(events),
        catalyst=catalyst,
        triggers=tuple(triggers),
        events=events,
        catalysts=leads,
        fingerprint=hashlib.sha256("|".join(parts).encode()).hexdigest(),
    )
