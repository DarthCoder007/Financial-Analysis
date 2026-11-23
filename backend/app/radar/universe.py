"""Symbols every scan covers, besides whatever users follow.

BIST 30 constituents of Q4 2026 (checked 2026-11-23 against three published lists). The index is
revised every quarter; an outdated entry only means the radar covers a slightly different set.
"""

from app.domain.symbols import Symbol, parse_symbol
from app.domain.us_names import US_NAMES

BIST30: tuple[str, ...] = (
    *("AEFES", "AKBNK", "ASELS", "ASTOR", "BIMAS", "EKGYO", "ENKAI", "EREGL", "FROTO", "GARAN"),
    *("GUBRF", "ISCTR", "KCHOL", "KRDMD", "MGROS", "PETKM", "PGSUS", "SAHOL", "SASA", "SISE"),
    *("TAVHL", "TCELL", "THYAO", "TOASO", "TRALT", "TRMET", "TTKOM", "TUPRS", "VAKBN", "YKBNK"),
)

DEFAULT_UNIVERSE: tuple[Symbol, ...] = tuple(
    parse_symbol(s) for s in (*(f"BIST:{code}" for code in BIST30), *US_NAMES)
)
