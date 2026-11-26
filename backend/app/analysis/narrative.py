"""LLM narrative (Claude Sonnet) over computed facts, with output guards and one corrective retry.

The model receives only computed numbers, fact sentences and headlines; it writes text. Guards
(app/llm/guards.py) reject advice wording and any number not present in the input. On a second
failure the caller falls back to the template narrative.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass

import structlog
from pydantic import BaseModel

from app.analysis.facts import Narrative
from app.core.config import Settings
from app.core.language import pick
from app.llm.client import LLMError, StructuredLLM
from app.llm.guards import allowed_numbers, check_text, unsupported_structures
from app.llm.templates import load_prompt

log = structlog.get_logger(__name__)

PROMPT_VERSION = "analysis.v6"


def prompt_version() -> str:
    """The prompt in the request language: the English one carries the same rules."""
    return pick(PROMPT_VERSION, f"{PROMPT_VERSION}.en")


class NarrativeOut(BaseModel):
    summary: str
    bullish_thesis: str
    base_thesis: str
    bearish_thesis: str
    rationale: list[str]
    risks: list[str]


class GuardRejectedError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass(frozen=True, slots=True)
class Headline:
    id: str
    date: str
    source: str
    title: str
    label: str | None


@dataclass(frozen=True, slots=True)
class NarrativeResult:
    narrative: Narrative
    model: str
    prompt_version: str
    attempts: int


def _escape(text: str) -> str:
    return text.replace("<", "‹").replace(">", "›")


@dataclass(frozen=True, slots=True)
class CatalystNote:
    """KAP disclosure with the effect stated in its text."""

    id: str
    date: str
    type: str
    impact: str


def render_context(
    asset: dict[str, str],
    computed: dict[str, object],
    facts: list[str],
    news: list[Headline],
    catalysts: Sequence[CatalystNote] = (),
    macro: Sequence[str] = (),
) -> str:
    news_xml = "\n".join(
        f'<news id="{h.id}" date="{h.date}" source="{_escape(h.source)}" '
        f'sentiment="{h.label or "unscored"}">{_escape(h.title)}</news>'
        for h in news
    )
    catalyst_xml = "\n".join(
        f'<catalyst id="{c.id}" date="{c.date}" type="{c.type}">{_escape(c.impact)}</catalyst>'
        for c in catalysts
    )
    return (
        f"<asset>\n{json.dumps(asset, ensure_ascii=False, sort_keys=True)}\n</asset>\n\n"
        f"<computed>\n{json.dumps(computed, ensure_ascii=False, sort_keys=True)}\n</computed>\n\n"
        "<facts>\n"
        + "\n".join(f"{i}. {line}" for i, line in enumerate(facts, 1))
        + "\n</facts>"
        + (
            "\n\n<macro>\n" + "\n".join(f"- {_escape(m)}" for m in macro) + "\n</macro>"
            if macro
            else ""
        )
        + (f"\n\n{catalyst_xml}" if catalyst_xml else "")
        + (f"\n\n{news_xml}" if news_xml else "")
    )


def validate(
    out: NarrativeOut, allowed: frozenset[float], context: str
) -> tuple[Narrative, list[str]]:
    rationale = [r.strip() for r in out.rationale if r.strip()][:6]
    risks = [r.strip() for r in out.risks if r.strip()][:5]
    problems: list[str] = []
    if len(rationale) < 2:
        problems.append("rationale en az 2 madde olmalı")
    if not risks:
        problems.append("risks en az 1 madde olmalı")
    texts = {
        "summary": out.summary,
        "bullish_thesis": out.bullish_thesis,
        "base_thesis": out.base_thesis,
        "bearish_thesis": out.bearish_thesis,
        **{f"rationale[{i}]": t for i, t in enumerate(rationale)},
        **{f"risks[{i}]": t for i, t in enumerate(risks)},
    }
    for name, text in texts.items():
        if not text.strip():
            problems.append(f"{name} boş")
        problems += [f"{name}: {p}" for p in check_text(text, allowed)]
        problems += [
            f"{name}: girdide olmayan grafik yapısı: '{s}'"
            for s in unsupported_structures(text, context)
        ]
    narrative = Narrative(
        summary=out.summary.strip(),
        theses={
            "bullish": out.bullish_thesis.strip(),
            "base": out.base_thesis.strip(),
            "bearish": out.bearish_thesis.strip(),
        },
        rationale=rationale,
        risks=risks,
    )
    return narrative, problems


async def write_narrative(llm: StructuredLLM, settings: Settings, context: str) -> NarrativeResult:
    """Raises LLMError (API/refusal) or GuardRejectedError (two guard failures)."""
    prompt = load_prompt(prompt_version())
    allowed = allowed_numbers([context])
    user = context
    problems: list[str] = []
    for attempt in (1, 2):
        result = await llm.parse(
            model=settings.llm_model_analysis,
            system=prompt.text,
            user=user,
            output=NarrativeOut,
            max_tokens=8000,
            effort="medium",
            refusal_fallback=True,
        )
        narrative, problems = validate(result.value, allowed, context)
        if not problems:
            return NarrativeResult(narrative, result.model, prompt.version, attempt)
        log.warning("narrative_guard_failed", attempt=attempt, problems=problems[:10])
        user = (
            context
            + pick(
                "\n\n<correction>Önceki yanıtın şu kuralları ihlal etti:\n- ",
                "\n\n<correction>Your previous answer broke these rules:\n- ",
            )
            + "\n- ".join(problems[:15])
            + pick(
                "\nYanıtı bu sorunlar olmadan yeniden yaz; sayıları yalnızca <facts>, <macro> ve"
                " <computed> içinden aynen kopyala ya da hiç kullanma.</correction>",
                "\nWrite the answer again without these problems; copy numbers only verbatim"
                " from <facts>, <macro> and <computed>, or use none.</correction>",
            )
        )
    raise GuardRejectedError(problems)


__all__ = ["GuardRejectedError", "Headline", "LLMError", "NarrativeResult", "write_narrative"]
