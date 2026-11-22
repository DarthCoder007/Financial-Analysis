import numpy as np
import pandas as pd

from app.domain.indicators._core import seeded_recursive_mean, wilder_alpha


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's RSI in [0, 100].

    Average gain/loss use Wilder smoothing (alpha = 1/n) seeded with the mean of the first `n`
    price changes. RSI = 100 when there are no losses, 50 when the price is completely flat.
    """
    values = close.to_numpy(dtype="float64", na_value=np.nan)
    delta = np.diff(values, prepend=np.nan)
    gains = np.where(np.isnan(delta), np.nan, np.clip(delta, 0.0, None))
    losses = np.where(np.isnan(delta), np.nan, np.clip(-delta, 0.0, None))
    alpha = wilder_alpha(period)
    avg_gain = seeded_recursive_mean(gains, period, alpha)
    avg_loss = seeded_recursive_mean(losses, period, alpha)

    with np.errstate(divide="ignore", invalid="ignore"):
        rs = avg_gain / avg_loss
        out = 100.0 - 100.0 / (1.0 + rs)
    out = np.where((avg_loss == 0) & (avg_gain > 0), 100.0, out)
    out = np.where((avg_loss == 0) & (avg_gain == 0), 50.0, out)
    out = np.where(np.isnan(avg_gain) | np.isnan(avg_loss), np.nan, out)
    return pd.Series(out, index=close.index, name="rsi")
