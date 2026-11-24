"""BIST company directory (ticker <-> KAP member OID, name aliases), built from KAP's company list.

Source: GET https://www.kap.org.tr/tr/api/company/items/IGS/A (verified 2026-11-22, ~760 rows with
`stockCode` like "THYAO" or "AKM, AKMEN", `mkkMemberOid`, `kapMemberTitle`).

Alias policy — precision over recall (a wrong company tag poisons sentiment):
- the full company name without legal suffixes ("destek finans faktoring") when it has 2+ words,
  or is one distinctive word;
- curated brand nicknames (BIST_ALIASES);
- title roots of every company ("kontrolmatik", "zorlu enerji"), only as weak aliases: see
  app/news/company_context.py. Used without its filter they matched everyday Turkish words
  ("destek", "lider", "gelecek", "büyük", "doğru", "değer") and names ("Rodrigo") on 2026-11-22.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from app.news.company_context import weak_aliases
from app.news.normalize import fold

_TICKER_RE = re.compile(r"^[A-Z0-9]{4,6}$")

# Trailing legal-form tokens removed from company titles (after fold()).
_LEGAL_TAIL = frozenset(
    {
        "a",
        "s",
        "o",
        "t",
        "as",
        "ao",
        "tas",
        "anonim",
        "sirketi",
        "ortakligi",
        "sanayi",
        "ve",
        "ticaret",
        "san",
        "tic",
        "limited",
        "ltd",
        "sti",
        "ticaretve",
        "sanayii",
    }
)
# Words too common to identify a company when a title consists of that single word.
_GENERIC_WORDS = frozenset(
    {
        "turk",
        "turkiye",
        "anadolu",
        "istanbul",
        "ege",
        "global",
        "yeni",
        "grup",
        "holding",
        "yatirim",
        "enerji",
        "finans",
        "banka",
        "gida",
        "tekstil",
        "teknoloji",
        "varlik",
        "avrupa",
        "destek",
        "lider",
        "gelecek",
        "buyuk",
        "dogru",
        "deger",
        "federal",
        "merkez",
    }
)

# Curated nicknames/brands commonly used in Turkish financial press (folded form).
BIST_ALIASES: dict[str, tuple[str, ...]] = {
    "THYAO": ("thy", "turk hava yollari"),
    "PGSUS": ("pegasus",),
    "TAVHL": ("tav havalimanlari",),
    "GARAN": ("garanti bbva", "garanti bankasi"),
    "ISCTR": ("is bankasi", "turkiye is bankasi"),
    "AKBNK": ("akbank",),
    "YKBNK": ("yapi kredi",),
    "HALKB": ("halkbank",),
    "VAKBN": ("vakifbank",),
    "SKBNK": ("sekerbank",),
    "ALBRK": ("albaraka",),
    "ISMEN": ("is yatirim",),
    "SAHOL": ("sabanci holding",),
    "KCHOL": ("koc holding",),
    "DOHOL": ("dogan holding",),
    "ALARK": ("alarko",),
    "TKFEN": ("tekfen",),
    "ENKAI": ("enka insaat",),
    "FROTO": ("ford otosan",),
    "TOASO": ("tofas",),
    "OTKAR": ("otokar",),
    "DOAS": ("dogus otomotiv",),
    "TTRAK": ("turk traktor",),
    "ARCLK": ("arcelik",),
    "VESTL": ("vestel",),
    "BIMAS": ("bim",),
    "MGROS": ("migros",),
    "SOKM": ("sok marketler",),
    "ULKER": ("ulker",),
    "AEFES": ("anadolu efes",),
    "CCOLA": ("coca cola icecek",),
    "VAKKO": ("vakko",),
    "TTKOM": ("turk telekom",),
    "TCELL": ("turkcell",),
    "SISE": ("sisecam",),
    "EREGL": ("erdemir",),
    "KRDMD": ("kardemir",),
    "TUPRS": ("tupras",),
    "PETKM": ("petkim",),
    "AYGAZ": ("aygaz",),
    "ENJSA": ("enerjisa",),
    "AKSEN": ("aksa enerji",),
    "GUBRF": ("gubretas",),
    "HEKTS": ("hektas",),
    "SASA": ("sasa polyester",),
    "ASELS": ("aselsan",),
    "KONTR": ("kontrolmatik",),
    "EKGYO": ("emlak konut",),
    "CIMSA": ("cimsa",),
    "OYAKC": ("oyak cimento",),
    "BJKAS": ("besiktas",),
    "FENER": ("fenerbahce",),
    "GSRAY": ("galatasaray",),
    "TSPOR": ("trabzonspor",),
}


@dataclass(frozen=True, slots=True)
class Company:
    tickers: tuple[str, ...]
    oid: str | None
    title: str


@dataclass(slots=True)
class BistDirectory:
    companies: dict[str, Company] = field(default_factory=dict)  # ticker -> company
    # folded phrase -> tickers (only unambiguous phrases are kept)
    aliases: dict[tuple[str, ...], frozenset[str]] = field(default_factory=dict)
    # folded title root -> ticker, valid only in a business context
    weak_aliases: dict[tuple[str, ...], str] = field(default_factory=dict)

    @property
    def tickers(self) -> frozenset[str]:
        return frozenset(self.companies)

    def oid_for(self, ticker: str) -> str | None:
        company = self.companies.get(ticker)
        return company.oid if company else None

    @classmethod
    def from_kap_rows(cls, rows: list[dict[str, Any]]) -> "BistDirectory":
        directory = cls()
        phrases: dict[tuple[str, ...], set[str]] = defaultdict(set)
        names: dict[str, tuple[str, ...]] = {}

        for row in rows:
            codes = tuple(
                c.strip().upper()
                for c in str(row.get("stockCode") or "").split(",")
                if _TICKER_RE.match(c.strip().upper())
            )
            if not codes:
                continue
            title = str(row.get("kapMemberTitle") or "").strip()
            company = Company(tickers=codes, oid=row.get("mkkMemberOid"), title=title)
            for code in codes:
                directory.companies[code] = company
            name = names[codes[0]] = company_name_tokens(title)
            single_ok = len(name) == 1 and len(name[0]) >= 5 and name[0] not in _GENERIC_WORDS
            if len(name) >= 2 or single_ok:
                phrases[name].add(codes[0])

        for ticker, nicknames in BIST_ALIASES.items():
            if ticker in directory.companies:
                for nick in nicknames:
                    phrases[tuple(nick.split())] = {ticker}

        # Phrases shared by several companies are ambiguous and dropped.
        directory.aliases = {k: frozenset(v) for k, v in phrases.items() if len(v) == 1}
        directory.weak_aliases = {k: v for k, v in weak_aliases(names).items() if k not in phrases}
        return directory


def company_name_tokens(title: str) -> tuple[str, ...]:
    toks = fold(title).split()
    while toks and toks[-1] in _LEGAL_TAIL:
        toks.pop()
    return tuple(toks)
