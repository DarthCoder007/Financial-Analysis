import pandas as pd

from app.domain.indicators._core import ema_alpha, seeded_recursive_mean


def sma(close: pd.Series, period: int) -> pd.Series:
    """Simple moving average; NaN for the first `period - 1` bars."""
    return close.rolling(window=period, min_periods=period).mean()


def ema(close: pd.Series, period: int) -> pd.Series:
    """Exponential moving average (alpha = 2/(n+1)), seeded with SMA(n)."""
    values = close.to_numpy(dtype="float64", na_value=float("nan"))
    return pd.Series(
        seeded_recursive_mean(values, period, ema_alpha(period)), index=close.index, name="ema"
    )
