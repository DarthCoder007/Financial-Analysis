import numpy as np
import pandas as pd


def bollinger(close: pd.Series, period: int = 20, std: float = 2.0) -> pd.DataFrame:
    """Bollinger Bands with population standard deviation (ddof=0, as in TA-Lib/TradingView).

    percent_b = (close - lower) / (upper - lower); bandwidth = (upper - lower) / middle.
    """
    middle = close.rolling(window=period, min_periods=period).mean()
    dev = close.rolling(window=period, min_periods=period).std(ddof=0)
    upper = middle + std * dev
    lower = middle - std * dev
    width = upper - lower
    percent_b = ((close - lower) / width).where(width != 0, 0.5)
    bandwidth = (width / middle).where(middle != 0, np.nan)
    return pd.DataFrame(
        {
            "upper": upper,
            "middle": middle,
            "lower": lower,
            "percent_b": percent_b.where(middle.notna()),
            "bandwidth": bandwidth,
        },
        index=close.index,
    )
