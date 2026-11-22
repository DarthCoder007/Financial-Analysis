import pandas as pd

from app.domain.indicators._core import ema_alpha, seeded_recursive_mean
from app.domain.indicators.moving_averages import ema


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    """MACD line (EMA fast - EMA slow), signal line (EMA of MACD) and histogram."""
    if fast >= slow:
        raise ValueError("fast period must be smaller than slow period")
    line = ema(close, fast) - ema(close, slow)
    sig = pd.Series(
        seeded_recursive_mean(line.to_numpy(dtype="float64"), signal, ema_alpha(signal)),
        index=close.index,
    )
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig}, index=close.index)
