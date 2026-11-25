"""Two macro bullets (Türkiye, USA) by Claude Haiku, guarded per bullet; a bullet that breaks a rule
is replaced by its template."""

import re
from collections.abc import Sequence
from datetime import date

import structlog
from pydantic import BaseModel

from app.core.config import Settings
from app.llm.client import StructuredLLM
from app.llm.guards import allowed_numbers, check_text, predictions, sentence_count
from app.llm.templates import load_prompt
from app.macro.rules import Category, MacroFact, MacroHeadline, Section
from app.news.normalize import fold

log = structlog.get_logger(__name__)

PROMPT_VERSION = "macro.v2"
MAX_CHARS = 280
MAX_SENTENCES = 2
_UP = re.compile(r"\b(yuksel|art|kazan|pozitif|yukari|deger kazan)\w*")
_DOWN = re.compile(r"\b(dus|gerile|azal|kayb|negatif|asagi)\w*")
_PERCENT = re.compile(r"%\s?\d+(?:[.,]\d+)?")
# Words (folded) one of which must stand in a bullet that uses a number of this source.
_FACT_NAMES: dict[str, tuple[str, ...]] = {
    "bist100": ("bist", "borsa istanbul", "endeks"),
    "usd_try": ("usd", "dolar", "kur"),
    "sp500": ("s p 500", "s p", "endeks"),
}
_CATEGORY_NAMES: dict[Category, tuple[str, ...]] = {
    "tcmb_faiz": ("tcmb", "ppk", "merkez bankasi", "politika faizi", "faiz"),
    "tuik_enflasyon": ("tuik", "enflasyon", "tufe"),
    "fed_faiz": ("fed", "fomc"),
}


class MacroOut(BaseModel):
    turkey: str | None
    usa: str | None


def _escape(text: str) -> str:
    return text.replace("<", "‹").replace(">", "›").replace('"', "'")


def render_section(
    section: Section, facts: Sequence[MacroFact], headlines: Sequence[MacroHeadline]
) -> str:
    lines = [f'<section id="{"turkey" if section == "tr" else "usa"}">']
    lines += [f"<fact>{f.text}</fact>" for f in facts if f.section == section]
    lines += [
        f'<headline topic="{h.category}" source="{_escape(h.source_name)}" '
        f'date="{h.published_at:%d.%m.%Y}">{_escape(h.title)}</headline>'
        for h in headlines
        if h.section == section
    ]
    return "\n".join([*lines, "</section>"])


def _named(text: str, names: Sequence[str]) -> bool:
    return any(f" {name}" in text for name in names)


def problems(
    bullet: str,
    section: Section,
    facts: Sequence[MacroFact],
    headlines: Sequence[MacroHeadline],
) -> list[str]:
    facts = [f for f in facts if f.section == section]
    headlines = [h for h in headlines if h.section == section]
    # (numbers of a source, words that have to accompany them)
    sources = [(allowed_numbers([f.text]), _FACT_NAMES[f.key]) for f in facts]
    sources += [
        (allowed_numbers([f"{h.title} {h.published_at:%d.%m.%Y}"]), _CATEGORY_NAMES[h.category])
        for h in headlines
    ]
    text = f" {fold(bullet)}"
    usable = frozenset[float]().union(*(n for n, names in sources if _named(text, names)))
    found = check_text(bullet, usable | allowed_numbers([]))
    found += [f"öngörü ifadesi: '{p}'" for p in predictions(bullet)]
    if not bullet or len(bullet) > MAX_CHARS:
        found.append("uzunluk")
    if not 1 <= sentence_count(bullet) <= MAX_SENTENCES:
        found.append("cümle sayısı")
    if "http" in bullet or "<" in bullet:
        found.append("bağlantı veya etiket")
    return found + _wrong_moves(bullet, text, facts) + _undated(bullet, text, facts)


def _undated(bullet: str, text: str, facts: Sequence[MacroFact]) -> list[str]:
    """A percentage of an index comes with its session: the report next to it can end on another."""
    shown = {p.replace(" ", "") for p in _PERCENT.findall(bullet)}
    for f in facts:
        if f.session is None or not _named(text, _FACT_NAMES[f.key]):
            continue
        day = f"{date.fromisoformat(f.session):%d.%m.%Y}"
        if day not in bullet and shown & set(_PERCENT.findall(f.text)):
            return [f"seans tarihi yok: {day}"]
    return []


def _wrong_moves(bullet: str, text: str, facts: Sequence[MacroFact]) -> list[str]:
    """A daily percentage of an index or the rate stands next to its name and direction."""
    signs: set[int] = set()
    for match in _PERCENT.findall(bullet):
        owners = [f for f in facts if f.percent == match.replace(" ", "")]
        named = [f for f in owners if _named(text, _FACT_NAMES[f.key])]
        if owners and not named:
            return [f"başka göstergenin oranı: '{match}'"]
        signs |= {f.sign for f in named}
    up, down = bool(_UP.search(text)), bool(_DOWN.search(text))
    if (1 in signs and down and not up) or (-1 in signs and up and not down):
        return ["yön uyuşmuyor"]
    return []


async def write_bullets(
    llm: StructuredLLM,
    settings: Settings,
    facts: Sequence[MacroFact],
    headlines: Sequence[MacroHeadline],
) -> tuple[dict[Section, str], str]:
    """(accepted bullets, model). Raises LLMError."""
    body = "\n\n".join(render_section(s, facts, headlines) for s in ("tr", "us"))
    result = await llm.parse(
        model=settings.llm_model_sentiment,
        system=load_prompt(PROMPT_VERSION).text,
        user=f"Write the two bullets.\n\n{body}",
        output=MacroOut,
        max_tokens=2000,
        effort="low",
    )
    accepted: dict[Section, str] = {}
    written: tuple[tuple[Section, str | None], ...] = (
        ("tr", result.value.turkey),
        ("us", result.value.usa),
    )
    for section, raw in written:
        bullet = " ".join((raw or "").split()).removeprefix("- ")
        if not bullet:
            continue
        if found := problems(bullet, section, facts, headlines):
            log.info("macro_rejected", section=section, problems=found[:5])
            continue
        accepted[section] = bullet
    return accepted, result.model
