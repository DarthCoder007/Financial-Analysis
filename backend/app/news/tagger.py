"""Deterministic symbol tagging for news text (no LLM).

Rules, in order:
1. Name/alias phrases (folded, diacritic-insensitive n-grams) from the BIST directory and the
   curated US alias table -> match "name"/"alias". Not in texts about sports, where a company
   name is a sponsor or an arena (the listed clubs keep their tags). Title roots of BIST companies
   count only in a business context (app/news/company_context.py).
2. BIST tickers written in upper case (THYAO) -> match "ticker". Skipped for shouting headlines
   (mostly upper case), where every word would look like a ticker.
3. Explicit US ticker markers: $AAPL, (AAPL), (NASDAQ: AAPL), NYSE:KO -> match "ticker", only for
   tickers whose exchange is known (US alias table or tracked symbols).
4. Tickers a feed names as an item's categories (Seeking Alpha; at most three) -> match "ticker",
   with the same known-exchange rule.
"""

import re

from app.news.company_context import business_near, cased_tokens, is_sports, means_other
from app.news.directory import BistDirectory
from app.news.normalize import tokens
from app.news.types import RawNewsItem

US_ALIASES: dict[str, tuple[str, ...]] = {
    "NASDAQ:AAPL": ("apple",),
    "NASDAQ:MSFT": ("microsoft",),
    "NASDAQ:NVDA": ("nvidia",),
    "NASDAQ:GOOGL": ("alphabet", "google"),
    "NASDAQ:AMZN": ("amazon",),
    "NASDAQ:META": ("meta platforms", "facebook"),
    "NASDAQ:TSLA": ("tesla",),
    "NASDAQ:AVGO": ("broadcom",),
    "NASDAQ:AMD": ("advanced micro devices",),
    "NASDAQ:NFLX": ("netflix",),
    "NASDAQ:INTC": ("intel",),
    "NASDAQ:COST": ("costco",),
    "NASDAQ:ADBE": ("adobe",),
    "NASDAQ:PEP": ("pepsico",),
    "NASDAQ:PLTR": ("palantir",),
    "NYSE:BRK.B": ("berkshire hathaway",),
    "NYSE:JPM": ("jpmorgan", "jp morgan"),
    "NYSE:KO": ("coca cola",),
    "NYSE:WMT": ("walmart",),
    "NYSE:XOM": ("exxon mobil", "exxonmobil"),
    "NYSE:DIS": ("disney",),
    "NYSE:BA": ("boeing",),
    "NYSE:ORCL": ("oracle",),
    "NYSE:CRM": ("salesforce",),
    "NYSE:NKE": ("nike",),
    "NYSE:GS": ("goldman sachs",),
    "NYSE:MS": ("morgan stanley",),
}

_BIST_TICKER = re.compile(r"\b[A-Z][A-Z0-9]{3,5}\b")
_US_MARKERS = (
    re.compile(r"\$([A-Z]{1,5})\b"),
    re.compile(r"\((?:(?:NASDAQ|NYSE)\s*:\s*)?([A-Z]{1,5}(?:\.[A-Z])?)\)"),
    re.compile(r"\b(?:NASDAQ|NYSE)\s*:\s*([A-Z]{1,5}(?:\.[A-Z])?)\b"),
)
SHOUTING_RATIO = 0.6

# Sponsor naming: a brand directly followed by a league/venue/team word is a sponsorship title,
# not news about the company ("Türkiye Sigorta Basketbol Süper Ligi", "Turkcell Basketbol
# Gelişim Merkezi", "Türk Telekom Arena"). Seen live on 2026-11-22: a basketball derby report
# was tagged BIST:TURSG and BIST:TCELL. Folded tokens.
_SPONSORSHIP_NEXT = frozenset(
    {
        "basketbol",
        "futbol",
        "voleybol",
        "hentbol",
        "super",
        "lig",
        "ligi",
        "arena",
        "arenasi",
        "sports",
        "stadyumu",
        "stadi",
        "stadium",
        "park",
        "parki",
        "kupa",
        "kupasi",
        "gelisim",
        "salonu",
    }
)
# The clubs themselves keep their tags ("Beşiktaş Basketbol", "Fenerbahçe Arena" are the club).
_CLUB_SYMBOLS = frozenset({"BIST:BJKAS", "BIST:FENER", "BIST:GSRAY", "BIST:TSPOR"})


def _is_shouting(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) / len(letters) > SHOUTING_RATIO


class SymbolTagger:
    def __init__(self, directory: BistDirectory, tracked_us: list[str] | None = None) -> None:
        self._directory = directory
        self._phrases: dict[tuple[str, ...], tuple[str, str]] = {}  # phrase -> (symbol, match)
        for phrase, tickers in directory.aliases.items():
            if len(tickers) == 1:
                (ticker,) = tickers
                self._phrases[phrase] = (f"BIST:{ticker}", "name")
        for symbol, names in US_ALIASES.items():
            for name in names:
                self._phrases[tuple(name.split())] = (symbol, "alias")
        self._max_n = max((len(p) for p in self._phrases), default=1)
        self._weak = {p: f"BIST:{t}" for p, t in directory.weak_aliases.items()}

        self._us_by_ticker: dict[str, str] = {s.split(":", 1)[1]: s for s in US_ALIASES}
        for symbol in tracked_us or []:
            market, _, code = symbol.partition(":")
            if market in ("NASDAQ", "NYSE"):
                self._us_by_ticker[code] = symbol

    def tag(self, item: RawNewsItem) -> RawNewsItem:
        sports = is_sports(tokens(f"{item.title} {item.summary or ''}"))
        for part in (item.title, item.summary or ""):
            if not part:
                continue
            self._tag_phrases(item, part, sports=sports)
            if not sports and item.language == "tr":
                self._tag_roots(item, part)
            if not _is_shouting(part):
                for code in _BIST_TICKER.findall(part):
                    if code in self._directory.companies:
                        item.add_symbol(f"BIST:{code}", "ticker")
            for pattern in _US_MARKERS:
                for code in pattern.findall(part):
                    symbol = self._us_by_ticker.get(code)
                    if symbol:
                        item.add_symbol(symbol, "ticker")
        for code in item.tickers:  # named by the feed itself (Seeking Alpha)
            if symbol := self._us_by_ticker.get(code):
                item.add_symbol(symbol, "ticker")
        return item

    def _tag_roots(self, item: RawNewsItem, text: str) -> None:
        words = cased_tokens(text)
        folded = [w for w, _ in words]
        for n in (2, 1):
            for i in range(len(words) - n + 1):
                symbol = self._weak.get(tuple(folded[i : i + n]))
                if symbol is None or symbol in item.symbols:
                    continue
                proper = all(capital for _, capital in words[i : i + n])
                if proper and business_near(folded, i, n) and not means_other(folded, i, n):
                    item.add_symbol(symbol, "name")

    def _tag_phrases(self, item: RawNewsItem, text: str, *, sports: bool) -> None:
        toks = tokens(text)
        for n in range(self._max_n, 0, -1):
            for i in range(len(toks) - n + 1):
                hit = self._phrases.get(tuple(toks[i : i + n]))
                if hit:
                    symbol, match = hit
                    if sports and symbol not in _CLUB_SYMBOLS:
                        continue
                    after = toks[i + n] if i + n < len(toks) else None
                    if after in _SPONSORSHIP_NEXT and symbol not in _CLUB_SYMBOLS:
                        continue
                    if symbol not in item.symbols:
                        item.add_symbol(symbol, match)  # type: ignore[arg-type]
