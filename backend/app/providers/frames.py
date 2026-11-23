"""Builds normalized OHLCV frames from provider rows. Pure functions."""

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any, Literal

import numpy as np
import pandas as pd

from app.providers.base import OHLCV_COLUMNS

PRICE_COLUMNS = ["open", "high", "low", "close"]


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def ohlcv_frame(
    rows: Sequence[Mapping[str, Any]], time_key: str, *, extra: Sequence[str] = ()
) -> pd.DataFrame:
    """Rows (numbers or numeric strings) -> ascending UTC frame; rows without prices are dropped.

    `time_key` holds an ISO date/datetime in UTC or epoch seconds; daily bars therefore land on
    00:00 UTC of their session date.
    """
    columns = [*OHLCV_COLUMNS, *extra]
    raw = pd.DataFrame(list(rows))
    if raw.empty or not {time_key, *PRICE_COLUMNS} <= set(raw.columns):
        index = pd.DatetimeIndex([], tz="UTC", name="t")
        return pd.DataFrame(columns=columns, index=index, dtype="float64")
    stamps = raw[time_key]
    unit: Literal["s"] | None = "s" if pd.api.types.is_numeric_dtype(stamps) else None
    parsed = pd.to_datetime(stamps, utc=True, unit=unit, errors="coerce")
    df = raw.reindex(columns=columns).apply(pd.to_numeric, errors="coerce").astype("float64")
    df = df.replace([np.inf, -np.inf], np.nan)
    df.index = pd.DatetimeIndex(parsed, name="t").as_unit("ns")
    df = df[df[PRICE_COLUMNS].gt(0).all(axis=1).to_numpy() & df.index.notna()]
    unique: pd.DataFrame = df[~df.index.duplicated(keep="last")]
    return unique.sort_index()


def clip(bars: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """Bars with UTC dates in [start, end] (inclusive)."""
    lo = pd.Timestamp(start, tz="UTC")
    hi = pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=1)
    return bars.loc[(bars.index >= lo) & (bars.index < hi)]


def weekly_bars(daily: pd.DataFrame) -> pd.DataFrame:
    """Weekly bars stamped on Monday (the convention of the other equity providers)."""
    if daily.empty:
        return daily
    index = pd.DatetimeIndex(daily.index)
    monday = (index - pd.to_timedelta(index.day_of_week, unit="D")).rename("t")
    grouped = daily.groupby(monday)
    return pd.DataFrame(
        {
            "open": grouped["open"].first(),
            "high": grouped["high"].max(),
            "low": grouped["low"].min(),
            "close": grouped["close"].last(),
            "volume": grouped["volume"].sum(min_count=1),
        }
    )
