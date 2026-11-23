"""How a past signal is compared with what happened. Pure (no I/O, no clock).

Reference close  the session in progress when the signal appeared; outside trading hours the last
                 completed one. The price at the very moment is not stored, and a stored price could
                 not be compared with history that has been adjusted for splits and dividends since.
                 A move before the reference close is never credited to the signal.
Outcome close    h sessions of the asset later (h = 5, 10): sessions are counted by its own bars, so
                 holidays and halts are not days.
Radar signal     hit when the close moved in the direction of the signal (unchanged = miss).
Report           hit when the realised scenario equals the dominant one. Realised: up or down when
                 the log return leaves +-OUTCOME_SIGMA * sigma * sqrt(h), otherwise base. These are
                 the classes of the backtest (ADR 0002).

Any change to a rule or constant here MUST bump AUDIT_VERSION (stored with every outcome).
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

import pandas as pd

from app.domain.market_hours import last_session, session_date
from app.regime.rules import RegimeKind, classify
from app.schemas.common import Market

AUDIT_VERSION = "audit.v1"

HORIZONS: tuple[int, ...] = (5, 10)
VOL_WINDOW = 60  # sessions behind sigma, as in the backtest of the short horizon
OUTCOME_SIGMA = 0.5
MIN_SAMPLES = 20  # below this a share says nothing

Source = Literal["radar", "report"]
Claim = Literal["bullish", "bearish", "base"]
CLAIMS: dict[str, Claim] = {"bullish": "bullish", "bearish": "bearish", "base": "base"}


@dataclass(frozen=True, slots=True)
class Sample:
    """A signal that can be audited."""

    source: Source
    source_id: int
    symbol: str
    market: Market
    claim: Claim
    setups: tuple[str, ...]  # radar only
    regime: RegimeKind | None  # stored with the report; computed for radar signals
    version: str  # rules_version / scoring_version
    at: datetime


@dataclass(frozen=True, slots=True)
class Outcome:
    sample: Sample
    horizon: int
    regime: RegimeKind | None
    entry_date: date
    entry_close: float
    exit_date: date
    exit_close: float
    return_ratio: float
    threshold: float | None  # reports: log return that separates up/down from base
    hit: bool


def reference_day(market: Market, at: datetime) -> date:
    """Date of the reference close (a holiday: the last bar before it counts)."""
    return session_date(market, at) or last_session(market, at)


def weekday_after(day: date, sessions: int) -> date:
    """The date `sessions` weekdays later: the earliest one the outcome can exist on."""
    while sessions > 0:
        day += timedelta(days=1)
        sessions -= day.weekday() < 5
    return day


def due_date(sample: Sample, horizon: int) -> date:
    return weekday_after(reference_day(sample.market, sample.at), horizon)


def regime_at(benchmark: pd.DataFrame | None, market: Market, at: datetime) -> RegimeKind | None:
    """Regime of the benchmark on the last session completed when the signal appeared."""
    if benchmark is None:
        return None
    known = benchmark.loc[benchmark.index <= pd.Timestamp(last_session(market, at), tz="UTC")]
    regime = classify(known)
    return regime.kind if regime else None


def evaluate(
    sample: Sample, closes: pd.Series, horizon: int, regime: RegimeKind | None
) -> Outcome | None:
    """None while the outcome close does not exist. `closes`: completed sessions, oldest first."""
    day = pd.Timestamp(reference_day(sample.market, sample.at), tz="UTC")
    entry = int(closes.index.searchsorted(day, side="right")) - 1
    if entry < 0 or entry + horizon >= len(closes):
        return None
    first, last = float(closes.iloc[entry]), float(closes.iloc[entry + horizon])
    ratio = last / first - 1
    threshold = None
    if sample.source == "radar":
        hit = ratio > 0 if sample.claim == "bullish" else ratio < 0
    else:
        threshold = _threshold(closes.iloc[: entry + 1], horizon)
        if threshold is None:
            return None  # too little history for the classes
        hit = sample.claim == _realised(math.log(last / first), threshold)
    return Outcome(
        sample=sample,
        horizon=horizon,
        regime=regime,
        entry_date=closes.index[entry].date(),
        entry_close=first,
        exit_date=closes.index[entry + horizon].date(),
        exit_close=last,
        return_ratio=ratio,
        threshold=threshold,
        hit=hit,
    )


def _threshold(known: pd.Series, horizon: int) -> float | None:
    """From the volatility known on the reference day."""
    logs = pd.Series([math.log(float(c)) for c in known.tail(VOL_WINDOW + 1)]).diff().dropna()
    if len(logs) < VOL_WINDOW:
        return None
    sigma = float(logs.std())
    return OUTCOME_SIGMA * sigma * math.sqrt(horizon) if sigma > 0 else None


def _realised(log_return: float, threshold: float) -> Claim:
    if log_return > threshold:
        return "bullish"
    return "bearish" if log_return < -threshold else "base"


def first_per_session(samples: Iterable[Sample]) -> list[Sample]:
    """Reports are rewritten every half hour: only the first of a symbol and session counts."""
    chosen: dict[tuple[str, date], Sample] = {}
    for s in sorted(samples, key=lambda s: (s.at, s.source_id)):
        chosen.setdefault((s.symbol, reference_day(s.market, s.at)), s)
    return list(chosen.values())


@dataclass(frozen=True, slots=True)
class Tally:
    samples: int
    hits: int
    hit_rate: float | None
    average_return: float | None
    sufficient: bool


def tally(rows: Iterable[tuple[bool, float]]) -> Tally:
    """`rows`: hit and return of every sample."""
    found = list(rows)
    n, hits = len(found), sum(hit for hit, _ in found)
    return Tally(
        samples=n,
        hits=hits,
        hit_rate=round(hits / n, 4) if n else None,
        average_return=round(sum(r for _, r in found) / n, 6) if n else None,
        sufficient=n >= MIN_SAMPLES,
    )
