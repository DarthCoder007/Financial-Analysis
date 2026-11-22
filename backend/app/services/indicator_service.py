"""Builds the IndicatorBundle: fetch with warm-up, compute, trim to the requested range."""

import math
from datetime import datetime

import numpy as np
import pandas as pd

from app.domain.indicators.engine import SNAPSHOT_WARMUP, compute, snapshot
from app.domain.indicators.spec import (
    BandsSpec,
    IndicatorSpec,
    LineSpec,
    MacdSpec,
    parse_indicator_set,
    warmup_bars,
)
from app.domain.periods import fetch_start, range_start, validate_interval_range
from app.domain.symbols import Symbol
from app.schemas.common import Interval, Range
from app.schemas.indicators import (
    BandsPoint,
    BandsSeries,
    BollingerParams,
    IndicatorBundle,
    IndicatorSeries,
    IndicatorSnapshot,
    LineSeries,
    MacdParams,
    MacdPoint,
    MacdSeries,
    ValuePoint,
)
from app.services.price_service import PriceService, price_decimals, provenance, trim_to_range

INDICATOR_DECIMALS = 6


def _clean(x: float) -> float | None:
    return None if math.isnan(x) else round(x, INDICATOR_DECIMALS)


def _times(df: pd.DataFrame) -> list[datetime]:
    return [t.to_pydatetime() for t in df.index]


def _col(df: pd.DataFrame, name: str) -> list[float | None]:
    return [_clean(x) for x in df[name].to_numpy(dtype=np.float64)]


def _to_series(spec: IndicatorSpec, df: pd.DataFrame) -> IndicatorSeries:
    ts = _times(df)
    match spec:
        case LineSpec():
            values = _col(df, "value")
            return LineSeries(
                key=spec.key,
                indicator=spec.indicator,
                period=spec.period,
                placement=spec.placement,
                points=[ValuePoint(t=t, value=v) for t, v in zip(ts, values, strict=True)],
            )
        case MacdSpec():
            cols = zip(ts, _col(df, "macd"), _col(df, "signal"), _col(df, "hist"), strict=True)
            return MacdSeries(
                params=MacdParams(fast=spec.fast, slow=spec.slow, signal=spec.signal),
                points=[MacdPoint(t=t, macd=m, signal=s, hist=h) for t, m, s, h in cols],
            )
        case BandsSpec():
            bcols = zip(
                ts,
                _col(df, "upper"),
                _col(df, "middle"),
                _col(df, "lower"),
                _col(df, "percent_b"),
                _col(df, "bandwidth"),
                strict=True,
            )
            return BandsSeries(
                params=BollingerParams(period=spec.period, std=spec.std),
                points=[
                    BandsPoint(t=t, upper=u, middle=m, lower=lo, percent_b=pb, bandwidth=bw)
                    for t, u, m, lo, pb, bw in bcols
                ],
            )
    raise AssertionError(spec)  # pragma: no cover


class IndicatorService:
    def __init__(self, prices: PriceService) -> None:
        self._prices = prices

    async def get_bundle(
        self, symbol: Symbol, interval: Interval, range_: Range, indicator_set: str
    ) -> IndicatorBundle:
        validate_interval_range(interval, range_)
        specs = parse_indicator_set(indicator_set)
        warmup = max([SNAPSHOT_WARMUP, *(warmup_bars(s) for s in specs)])

        today = self._prices.today()
        frame, fetched_at = await self._prices.get_frame(
            symbol, interval, fetch_start(today, interval, range_, warmup), today
        )
        full = frame.bars
        visible_start = range_start(today, range_)
        visible = trim_to_range(full, visible_start)

        series = [_to_series(s, trim_to_range(compute(full, s), visible_start)) for s in specs]
        snap = {
            k: (None if v is None else round(v, INDICATOR_DECIMALS))
            for k, v in snapshot(full).items()
        }
        if snap["close"] is not None:  # same precision as PriceBar.c
            snap["close"] = round(snap["close"], price_decimals(frame))
        last_t = full.index[-1].to_pydatetime() if not full.empty else None

        return IndicatorBundle(
            symbol=symbol.canonical,
            market=symbol.market,
            interval=interval,
            range=range_,
            warmup_bars=int(len(full) - len(visible)),
            provenance=provenance(frame, visible, fetched_at),
            series=series,
            latest=IndicatorSnapshot(t=last_t, **snap),
        )
