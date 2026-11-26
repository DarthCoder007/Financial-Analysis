"""Deterministic part of the macro agenda: which headlines belong to it and the market sentences.
Pure functions (no I/O, no clock, no LLM)."""

import hashlib
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

import pandas as pd

from app.analysis.facts import fnum, fpct
from app.news.normalize import fold, title_hash

Section = Literal["tr", "us"]
Category = Literal["tcmb_faiz", "tuik_enflasyon", "fed_faiz"]

SECTION_OF: dict[Category, Section] = {
    "tcmb_faiz": "tr",
    "tuik_enflasyon": "tr",
    "fed_faiz": "us",
}
MAX_HEADLINES = 2  # per category, newest first
# General economy feeds of established outlets (app/news/sources.py).
TRUSTED_SOURCES = frozenset(
    {"bloomberght", "dunya", "aa_ekonomi", "ekonomim", "haberturk_ekonomi", "investing_tr"}
    | {"investing_tr_economy", "investing_tr_indicators"}
    | {"cnbc_markets", "cnbc_economy", "marketwatch", "investing_us_economy", "fed_monetary"}
)

_FOREIGN = re.compile(
    r"\b(abd|amerika\w*|avrupa\w*|ecb|japon\w*|ingil\w*|alman\w*|cin|rusya\w*|fed|fomc|kuresel"
    r"|euro bolge\w*|hindistan\w*|isvicre\w*)\b"
)
_TCMB = re.compile(r"\b(ppk\w*|politika faizi\w*|para politikasi kurulu\w*)\b")
_CENTRAL_BANK = re.compile(r"\b(tcmb\w*|merkez bankasi\w*)\b")
_RATE = re.compile(r"\bfaiz\w*\b")
_INFLATION = re.compile(r"\b(enflasyon\w*|tufe\w*|tuketici fiyat\w*)\b")
_PUBLISHED = re.compile(r"\b(tuik\w*|acikla\w*|aylik|yillik|belli oldu|geriledi|yukseldi|yuzde)\b")
_NO_RELEASE = re.compile(r"\b(beklenti|tahmin|anket|muhasebe|kredi kart)\w*")
_FED = re.compile(r"\b(fed|fomc|federal reserve|powell)\b")
_FED_TOPIC = re.compile(
    r"\b(faiz\w*|rates?|interest|hikes?|cuts?|minutes|tutanak\w*|meeting|toplanti\w*|fomc)\b"
)


def category_of(title: str) -> Category | None:
    """The macro decision or release a headline is about, None for everything else."""
    if "?" in title:  # "Faiz kararı ne zaman?" reports no decision
        return None
    text = fold(title)
    if _FED.search(text) and _FED_TOPIC.search(text):
        return "fed_faiz"
    if _FOREIGN.search(text) or _NO_RELEASE.search(text):
        return None
    if _TCMB.search(text) or (_CENTRAL_BANK.search(text) and _RATE.search(text)):
        return "tcmb_faiz"
    if _INFLATION.search(text) and _PUBLISHED.search(text):
        return "tuik_enflasyon"
    return None


@dataclass(frozen=True, slots=True)
class MacroHeadline:
    id: str
    category: Category
    title: str
    source_name: str
    url: str
    published_at: datetime

    @property
    def section(self) -> Section:
        return SECTION_OF[self.category]


def pick_headlines(found: Iterable[MacroHeadline]) -> list[MacroHeadline]:
    """The newest headlines of every category; copies of one title count once."""
    picked: list[MacroHeadline] = []
    seen: set[str] = set()
    for h in sorted(found, key=lambda h: (h.published_at, h.id), reverse=True):
        key = title_hash(h.title)
        same = sum(p.category == h.category for p in picked)
        if key not in seen and same < MAX_HEADLINES:
            seen.add(key)
            picked.append(h)
    return picked


# ── market sentences ─────────────────────────────────────
@dataclass(frozen=True, slots=True)
class MacroFact:
    section: Section
    key: str
    text: str
    percent: str | None = None  # as written in the text
    sign: int = 0  # direction of that percentage
    session: str | None = None  # ISO date the moves of an index end on


def _moved(ratio: float, decimals: int = 1) -> str:
    if round(abs(ratio) * 100, decimals) == 0:
        return "yatay kaldı"
    return f"{fpct(ratio, decimals)} {'yükseldi' if ratio > 0 else 'geriledi'}"


def _sign(ratio: float, decimals: int = 1) -> int:
    shown = round(ratio * 100, decimals)
    return (shown > 0) - (shown < 0)


def index_fact(section: Section, key: str, name: str, closes: pd.Series) -> MacroFact | None:
    """Last completed session of an index."""
    closes = closes.dropna()
    if len(closes) < 6:
        return None
    last = float(closes.iloc[-1])
    day = last / float(closes.iloc[-2]) - 1
    week = last / float(closes.iloc[-6]) - 1
    as_of: datetime = closes.index[-1].to_pydatetime()
    text = (
        f"{name} {as_of:%d.%m.%Y} seansında {_moved(day)}; bu kapanışa göre son 5 işlem gününde "
        f"ise {_moved(week)}."
    )
    percent = fpct(day) if _sign(day) else None
    return MacroFact(section, key, text, percent, _sign(day), as_of.date().isoformat())


def fx_fact(rate: float, day: date, previous: float | None) -> MacroFact:
    text = f"USD/TRY, TCMB'nin {day:%d.%m.%Y} gösterge kurunda {fnum(rate)} TL"
    if previous is None or previous <= 0:
        return MacroFact("tr", "usd_try", text + ".")
    change = rate / previous - 1
    moved = _moved(change, 2)
    percent = fpct(change, 2) if _sign(change, 2) else None
    return MacroFact(
        "tr", "usd_try", f"{text}; bir önceki iş gününe göre {moved}.", percent, _sign(change, 2)
    )


def fingerprint(facts: Sequence[MacroFact], headlines: Sequence[MacroHeadline]) -> str:
    """Changes when a session closes, a rate is published or a decision is reported."""
    newest: dict[Category, str] = {}
    for h in headlines:
        newest.setdefault(h.category, h.id)
    parts = [*(f.text for f in facts), *sorted(newest.values())]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


# ── template ─────────────────────────────────────────────
_LABEL = {
    "tcmb_faiz": "TCMB faiz",
    "tuik_enflasyon": "TÜİK enflasyon",
    "fed_faiz": "Fed faiz",
}


def template_bullet(
    section: Section, facts: Sequence[MacroFact], headlines: Sequence[MacroHeadline]
) -> str | None:
    """Text of a section without the LLM: its first market sentence and what the agenda holds."""
    lines = [f.text for f in facts if f.section == section][:1]
    labels = list(dict.fromkeys(_LABEL[h.category] for h in headlines if h.section == section))
    if labels:
        lines.append(f"Son günlerin haber gündeminde {' ve '.join(labels)} başlıkları var.")
    return " ".join(lines) or None
