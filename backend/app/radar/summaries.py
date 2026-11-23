"""Two-sentence "why is it on the radar" texts by Claude Haiku, guarded; the template text stays
when the LLM is off, fails or breaks a rule."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

import structlog
from pydantic import BaseModel

from app.core.config import Settings
from app.llm.client import LLMError, StructuredLLM
from app.llm.guards import allowed_numbers, check_text
from app.llm.templates import load_prompt
from app.news.normalize import fold

log = structlog.get_logger(__name__)

PROMPT_VERSION = "radar.v1"
BATCH_SIZE = 8
MAX_CHARS = 400
# Predictions, price targets and opportunity wording, on top of the shared guards (folded text).
_PREDICTION = re.compile(
    r"\b(firsat\w*|hedef fiyat\w*|fiyat hedef\w*"
    r"|(yuksel|dus|art|azal|cik|in|gerile|toparlan|surdur|kazan|kaybed)\w{0,3}"
    r"(ecek|acak)\w*)\b"
)
_SENTENCE_END = re.compile(r"[.!?…](?=\s|$)")
_ABBREVIATIONS = re.compile(r"\b(a\.\s?ş\.|a\.\s?o\.|t\.\s?a\.\s?ş\.|inc\.|corp\.|co\.|vb\.)", re.I)


class SignalSummary(BaseModel):
    id: int
    summary: str


class RadarSummariesOut(BaseModel):
    results: list[SignalSummary]


@dataclass(frozen=True, slots=True)
class SummaryRequest:
    id: int
    context: str  # see render_context


@dataclass(frozen=True, slots=True)
class SummaryBatchResult:
    accepted: dict[int, str]
    model: str


def _escape(text: str) -> str:
    return text.replace("<", "‹").replace(">", "›").replace('"', "'")


def render_context(
    *, symbol: str, name: str | None, direction: str, facts: Sequence[str], news: Sequence[str]
) -> str:
    """Body of one signal; stored with it, so that a retry sees the same input."""
    lines = [
        f"symbol: {symbol}",
        f"name: {_escape(name or '-')}",
        f"direction: {direction}",
        "<facts>",
        *(f"{i}. {line}" for i, line in enumerate(facts, 1)),
        "</facts>",
        *news,
    ]
    return "\n".join(lines)


def render_news(source: str, label: str, title: str) -> str:
    return f'<news source="{_escape(source)}" sentiment="{label}">{_escape(title)}</news>'


def problems(summary: str, context: str) -> list[str]:
    found = check_text(summary, allowed_numbers([context]))
    if not summary or len(summary) > MAX_CHARS:
        found.append("uzunluk")
    if len(_SENTENCE_END.findall(_ABBREVIATIONS.sub("", summary))) != 2:
        found.append("iki cümle değil")
    if match := _PREDICTION.search(fold(summary)):
        found.append(f"öngörü ifadesi: '{match.group(0)}'")
    return found


async def write_summaries(
    llm: StructuredLLM, settings: Settings, batch: Sequence[SummaryRequest]
) -> SummaryBatchResult:
    """Raises LLMError. Signals without an accepted text are simply missing from the result."""
    prompt = load_prompt(PROMPT_VERSION)
    body = "\n\n".join(f'<signal id="{r.id}">\n{r.context}\n</signal>' for r in batch)
    result = await llm.parse(
        model=settings.llm_model_sentiment,
        system=prompt.text,
        user=f"Explain these {len(batch)} signals. Return one result per id.\n\n{body}",
        output=RadarSummariesOut,
        max_tokens=4000,
        effort="low",
    )
    contexts = {r.id: r.context for r in batch}
    accepted: dict[int, str] = {}
    for item in result.value.results:
        context = contexts.get(item.id)
        if context is None or item.id in accepted:
            continue  # unknown or duplicate id
        text = " ".join(item.summary.split())
        if found := problems(text, context):
            log.info("radar_summary_rejected", signal_id=item.id, problems=found[:5])
            continue
        accepted[item.id] = text
    return SummaryBatchResult(accepted, result.model)


__all__ = ["LLMError", "SummaryRequest", "render_context", "render_news", "write_summaries"]
