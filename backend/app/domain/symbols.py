"""Canonical symbol model: `{MARKET}:{CODE}` (e.g. BIST:THYAO, NASDAQ:AAPL, TEFAS:AFT).

Provider-specific spellings (THYAO.IS, BRK-B) never leave the providers layer.
"""

import re
from dataclasses import dataclass

from app.core.errors import InvalidSymbolError
from app.schemas.common import Market

_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,14}$")
_TEFAS_CODE_RE = re.compile(r"^[A-Z0-9]{3}$")

# Suffixes users commonly paste from Yahoo; stripped so "BIST:THYAO.IS" == "BIST:THYAO".
_STRIP_SUFFIXES: dict[Market, tuple[str, ...]] = {Market.BIST: (".IS", ".E")}


@dataclass(frozen=True, slots=True)
class Symbol:
    market: Market
    code: str

    @property
    def canonical(self) -> str:
        return f"{self.market.value}:{self.code}"

    def __str__(self) -> str:
        return self.canonical


def parse_symbol(raw: str) -> Symbol:
    text = raw.strip().upper()
    if ":" not in text:
        raise InvalidSymbolError(
            f"'{raw}' is not a canonical symbol; expected MARKET:CODE, e.g. BIST:THYAO",
            details={"supported_markets": [m.value for m in Market]},
        )
    market_part, _, code = text.partition(":")
    try:
        market = Market(market_part)
    except ValueError:
        raise InvalidSymbolError(
            f"Unknown market '{market_part}'",
            details={"supported_markets": [m.value for m in Market]},
        ) from None

    for suffix in _STRIP_SUFFIXES.get(market, ()):
        if code.endswith(suffix):
            code = code.removesuffix(suffix)

    pattern = _TEFAS_CODE_RE if market is Market.TEFAS else _CODE_RE
    if not pattern.fullmatch(code):  # `$` alone would accept a trailing newline
        raise InvalidSymbolError(f"Invalid code '{code}' for market {market.value}")
    return Symbol(market=market, code=code)
