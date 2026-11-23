"""Three short bullets by Claude Haiku, guarded: the caller keeps the template if a rule breaks."""

import re
from collections.abc import Sequence

import structlog
from pydantic import BaseModel

from app.core.config import Settings
from app.digest.facts import BULLETS, Facts, code, percent, render_context, sign
from app.llm.client import StructuredLLM
from app.llm.guards import allowed_numbers, check_text, predictions
from app.llm.templates import load_prompt
from app.news.normalize import fold
from app.schemas.digest import DigestClose

log = structlog.get_logger(__name__)

PROMPT_VERSION = "digest.v1"
MAX_CHARS = 180
_PERCENT = re.compile(r"%\s?\d+(?:[.,]\d+)?")
_UP = re.compile(r"\b(yuksel|art|kazan|pozitif|yukari|yukseli)\w*")
_DOWN = re.compile(r"\b(dus|gerile|azal|kayb|negatif|asagi)\w*")


class DigestOut(BaseModel):
    bullets: list[str]


def problems(bullets: Sequence[str], facts: Facts) -> list[str]:
    context = render_context(facts)
    allowed = allowed_numbers(context)
    found = []
    if len(bullets) != min(BULLETS, len(context)):
        found.append(f"madde sayısı: {len(bullets)}")
    for bullet in bullets:
        found += check_text(bullet, allowed)
        found += [f"öngörü ifadesi: '{p}'" for p in predictions(bullet)]
        if not bullet or len(bullet) > MAX_CHARS:
            found.append("uzunluk")
        if "http" in bullet or "<" in bullet:
            found.append("bağlantı veya etiket")
        found += _wrong_moves(bullet, facts.closes)
    if len({fold(b) for b in bullets}) != len(bullets):
        found.append("tekrar")
    return found


def _wrong_moves(bullet: str, closes: Sequence[DigestClose]) -> list[str]:
    """Every percentage must stand next to its asset and in its direction."""
    text = fold(bullet)
    signs: set[int] = set()
    for match in _PERCENT.findall(bullet):
        owners = [c for c in closes if percent(c.change_1d) == match.replace(" ", "")]
        named = [c for c in owners if _mentions(text, c)]
        if owners and not named:
            return [f"başka varlığın oranı: '{match}'"]
        signs |= {sign(c.change_1d) for c in named}
    up, down = bool(_UP.search(text)), bool(_DOWN.search(text))
    if (1 in signs and down and not up) or (-1 in signs and up and not down):
        return ["yön uyuşmuyor"]
    return []


def _mentions(text: str, close: DigestClose) -> bool:
    words = f" {text} "
    names = {fold(code(close.symbol)), fold(close.name), (fold(close.name).split() or [""])[0]}
    if not close.followed:
        names |= {fold(close.name).rsplit(" ", 1)[0]}  # "S&P", "Nasdaq"
    return any(name and f" {name}" in words for name in names)


async def write_bullets(
    llm: StructuredLLM, settings: Settings, facts: Facts
) -> tuple[list[str], str] | None:
    """(bullets, model), or None when the text breaks a rule. Raises LLMError."""
    context = render_context(facts)
    count = min(BULLETS, len(context))
    lines = "\n".join(f"{i}. {line}" for i, line in enumerate(context, 1))
    result = await llm.parse(
        model=settings.llm_model_sentiment,
        system=load_prompt(PROMPT_VERSION).text,
        user=f"Write exactly {count} bullets.\n\n<facts>\n{lines}\n</facts>",
        output=DigestOut,
        max_tokens=2000,
        effort="low",
    )
    bullets = [" ".join(b.split()).removeprefix("- ") for b in result.value.bullets]
    if found := problems(bullets, facts):
        log.info("digest_rejected", problems=found[:5])
        return None
    return bullets, result.model
