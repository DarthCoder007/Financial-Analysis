"""Parsing of the `set=` query parameter into typed indicator specs, plus warm-up sizing."""

import re
from dataclasses import dataclass
from typing import Literal

from app.core.errors import ValidationAppError

LineIndicator = Literal["rsi", "sma", "ema", "atr"]

_DEFAULT_PERIOD: dict[str, int] = {"rsi": 14, "sma": 20, "ema": 20, "atr": 14}
_LINE_RE = re.compile(r"^(rsi|sma|ema|atr)(\d{1,3})?$")
MIN_PERIOD, MAX_PERIOD = 2, 400
MAX_SPECS = 12

DEFAULT_SET = "rsi14,macd,bbands,sma20,sma50,ema200,atr14"


@dataclass(frozen=True, slots=True)
class LineSpec:
    indicator: LineIndicator
    period: int

    @property
    def key(self) -> str:
        return f"{self.indicator}{self.period}"

    @property
    def placement(self) -> Literal["overlay", "pane"]:
        return "overlay" if self.indicator in ("sma", "ema") else "pane"


@dataclass(frozen=True, slots=True)
class MacdSpec:
    fast: int = 12
    slow: int = 26
    signal: int = 9

    key = "macd"


@dataclass(frozen=True, slots=True)
class BandsSpec:
    period: int = 20
    std: float = 2.0

    key = "bbands"


IndicatorSpec = LineSpec | MacdSpec | BandsSpec


def parse_indicator_set(raw: str) -> list[IndicatorSpec]:
    tokens = [t.strip().lower() for t in raw.split(",") if t.strip()]
    if not tokens:
        raise ValidationAppError("Indicator set is empty", details={"example": DEFAULT_SET})
    if len(tokens) > MAX_SPECS:
        raise ValidationAppError(f"At most {MAX_SPECS} indicators per request")

    specs: list[IndicatorSpec] = []
    for item in tokens:
        spec: IndicatorSpec
        if item == "macd":
            spec = MacdSpec()
        elif item in ("bbands", "bb", "bollinger"):
            spec = BandsSpec()
        elif m := _LINE_RE.match(item):
            name: LineIndicator = m.group(1)  # type: ignore[assignment]
            period = int(m.group(2)) if m.group(2) else _DEFAULT_PERIOD[name]
            if not MIN_PERIOD <= period <= MAX_PERIOD:
                raise ValidationAppError(
                    f"Period for '{item}' must be between {MIN_PERIOD} and {MAX_PERIOD}"
                )
            spec = LineSpec(indicator=name, period=period)
        else:
            raise ValidationAppError(
                f"Unknown indicator '{item}'",
                details={"supported": ["rsiN", "smaN", "emaN", "atrN", "macd", "bbands"]},
            )
        if spec not in specs:
            specs.append(spec)
    return specs


def warmup_bars(spec: IndicatorSpec) -> int:
    """History needed before the first displayed bar for the value to be stable.

    Rolling windows need exactly `n` bars. SMA-seeded recursive averages additionally need time to
    forget the seed: EMA weight decays as (1-2/(n+1))^k, Wilder as (1-1/n)^k.
    """
    match spec:
        case LineSpec(indicator="sma", period=p) | BandsSpec(period=p):
            return p
        case LineSpec(indicator="ema", period=p):
            return 3 * p
        case LineSpec(period=p):  # rsi, atr (Wilder)
            return max(10 * p, 100)
        case MacdSpec(slow=s, signal=g):
            return 3 * s + g
    raise AssertionError(f"unhandled spec {spec!r}")  # pragma: no cover
