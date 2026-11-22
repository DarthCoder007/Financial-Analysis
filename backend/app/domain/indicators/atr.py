import numpy as np
import pandas as pd

from app.domain.indicators._core import seeded_recursive_mean, wilder_alpha


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    """max(high-low, |high-prev_close|, |low-prev_close|); the first bar uses high-low."""
    prev_close = close.shift(1)
    ranges = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1)
    return ranges.max(axis=1, skipna=True)


def atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    """Average True Range with Wilder smoothing, seeded with the mean of the first `n` TRs."""
    tr = true_range(high, low, close).to_numpy(dtype="float64", na_value=np.nan)
    return pd.Series(
        seeded_recursive_mean(tr, period, wilder_alpha(period)), index=close.index, name="atr"
    )
