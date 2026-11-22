"""Numeric primitives shared by indicators. Pure, deterministic, no I/O.

Recursive averages are seeded with the simple mean of their first `n` valid values — the
convention used by TA-Lib and TradingView — so results do not depend on an arbitrary first value.
"""

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]


def seeded_recursive_mean(values: FloatArray, n: int, alpha: float) -> FloatArray:
    """Exponential smoothing seeded with SMA(n).

    out[seed] = mean(values[first:first+n]); out[i] = alpha*values[i] + (1-alpha)*out[i-1].
    Leading NaNs are skipped; output is NaN until the seed index. A NaN inside the series
    carries the previous average forward (providers drop such rows, so this is defensive).
    """
    if n < 1:
        raise ValueError("n must be >= 1")
    out = np.full(values.shape, np.nan, dtype=np.float64)
    valid = ~np.isnan(values)
    if not valid.any():
        return out
    first = int(np.argmax(valid))
    seed_end = first + n  # exclusive
    if seed_end > len(values) or not valid[first:seed_end].all():
        return out
    prev = float(values[first:seed_end].mean())
    out[seed_end - 1] = prev
    for i in range(seed_end, len(values)):
        x = values[i]
        if not np.isnan(x):
            prev = alpha * float(x) + (1.0 - alpha) * prev
        out[i] = prev
    return out


def ema_alpha(n: int) -> float:
    return 2.0 / (n + 1.0)


def wilder_alpha(n: int) -> float:
    return 1.0 / n
