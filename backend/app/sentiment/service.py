"""Per-item news sentiment: rules pre-filter, then batched LLM classification (Claude Haiku).

Each item is scored once and stored on its row (`sentiment_*` columns); failures increment
`sentiment_attempts` and are retried until SENTIMENT_MAX_ATTEMPTS. Runs from the scheduler
(`score_pending`) and on demand before an analysis (`score_symbol`).
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

import structlog
from pydantic import BaseModel

from app.core.config import Settings
from app.db.models import NewsItemRow
from app.llm.client import LLMError, StructuredLLM
from app.llm.templates import load_prompt
from app.news.repository import NewsRepository, SentimentUpdate
from app.sentiment.rules import RULES_VERSION, rule_judgement

log = structlog.get_logger(__name__)

PROMPT_VERSION = "sentiment.v1"
NEUTRAL_BAND = 0.15
NON_MATERIAL_BAND = 0.1
_SUMMARY_CHARS = 500


class ItemJudgement(BaseModel):
    """LLM output per item. Ranges are enforced in `normalize`, not in the JSON schema."""

    id: str
    label: Literal["bullish", "neutral", "bearish"]
    score: float
    confidence: float
    is_financially_material: bool
    reason: str


class SentimentBatchOut(BaseModel):
    results: list[ItemJudgement]


@dataclass(slots=True)
class SentimentRunStats:
    considered: int = 0
    by_rules: int = 0
    by_llm: int = 0
    failed: int = 0
    skipped_no_llm: int = 0
    errors: list[str] = field(default_factory=list)


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def normalize(j: ItemJudgement) -> tuple[str, float, float]:
    """Makes label, score and materiality consistent (deterministic post-processing)."""
    score = _clamp(float(j.score), -1.0, 1.0)
    confidence = _clamp(float(j.confidence), 0.0, 1.0)
    label: str = j.label
    if not j.is_financially_material:
        return "neutral", _clamp(score, -NON_MATERIAL_BAND, NON_MATERIAL_BAND), confidence
    if label == "neutral":
        score = _clamp(score, -NEUTRAL_BAND, NEUTRAL_BAND)
    elif (label == "bullish") != (score > 0):  # sign disagrees with label: trust the number
        label = (
            "bullish" if score > NEUTRAL_BAND else "bearish" if score < -NEUTRAL_BAND else "neutral"
        )
    return label, round(score, 4), round(confidence, 4)


def _escape(text: str) -> str:
    return text.replace("<", "‹").replace(">", "›")


def render_items(rows: list[NewsItemRow], name_for: Callable[[str], str | None]) -> str:
    parts = []
    for row in rows:
        symbols = ", ".join(
            f"{s.symbol} ({name})" if (name := name_for(s.symbol)) else s.symbol
            for s in sorted(row.symbols, key=lambda s: s.symbol)
        )
        summary = (row.summary or "")[:_SUMMARY_CHARS]
        parts.append(
            f'<news id="{row.id}">\n'
            f"source: {_escape(row.source_name)} | kind: {row.kind}"
            f" | category: {_escape(row.category or '-')}\n"
            f"published: {row.published_at.date().isoformat()}\n"
            f"symbols: {symbols or '-'}\n"
            f"title: {_escape(row.title)}\n"
            f"summary: {_escape(summary) or '-'}\n"
            "</news>"
        )
    return f"Classify these {len(rows)} items. Return one result per id.\n\n" + "\n\n".join(parts)


class SentimentService:
    def __init__(
        self,
        repo: NewsRepository,
        llm: StructuredLLM | None,
        settings: Settings,
        *,
        name_for: Callable[[str], str | None] = lambda _s: None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repo = repo
        self._llm = llm if settings.sentiment_enabled else None
        self._settings = settings
        self._name_for = name_for
        self._clock = clock
        self._prompt = load_prompt(PROMPT_VERSION)
        self._lock = asyncio.Lock()  # one scoring run at a time: no double-billing of an item

    @property
    def llm_enabled(self) -> bool:
        return self._llm is not None

    async def score_pending(self) -> SentimentRunStats:
        """Scheduler job: symbol-tagged items first, then the rest of the feed."""
        budget = self._settings.sentiment_max_items_per_run
        stats = SentimentRunStats()
        for tagged_only in (True, False):
            if budget <= 0:
                break
            rows = await self._repo.pending_sentiment(
                limit=budget,
                max_attempts=self._settings.sentiment_max_attempts,
                tagged_only=tagged_only,
            )
            run = await self._score(rows)
            budget -= run.considered
            _merge(stats, run)
            if run.errors:
                break  # API trouble: leave the rest for the next run
        return stats

    async def score_symbol(self, symbol: str, *, since: datetime) -> SentimentRunStats:
        rows = await self._repo.pending_sentiment(
            limit=self._settings.sentiment_max_items_per_run,
            max_attempts=self._settings.sentiment_max_attempts,
            symbol=symbol,
            since=since,
        )
        return await self._score(rows)

    async def _score(self, rows: list[NewsItemRow]) -> SentimentRunStats:
        stats = SentimentRunStats(considered=len(rows))
        if not rows:
            return stats
        async with self._lock:
            now = self._clock()
            rule_updates: list[SentimentUpdate] = []
            for_llm: list[NewsItemRow] = []
            for row in rows:
                rule = rule_judgement(row)
                if rule is None:
                    for_llm.append(row)
                    continue
                rule_updates.append(
                    SentimentUpdate(
                        news_id=row.id,
                        label=rule.label,
                        score=rule.score,
                        confidence=rule.confidence,
                        material=rule.material,
                        reason=rule.reason,
                        model=RULES_VERSION,
                        prompt_version=RULES_VERSION,
                        scored_at=now,
                    )
                )
            stats.by_rules = await self._repo.save_sentiment(rule_updates)

            if self._llm is None:
                stats.skipped_no_llm = len(for_llm)
                return stats
            size = self._settings.sentiment_batch_size
            for i in range(0, len(for_llm), size):
                batch = for_llm[i : i + size]
                try:
                    done = await self._score_batch(self._llm, batch)
                except LLMError as exc:
                    if exc.reason == "budget":  # not an attempt: scored with the next budget
                        stats.skipped_no_llm = len(for_llm) - i
                        break
                    await self._repo.mark_sentiment_failed([r.id for r in batch], exc.message)
                    stats.failed += len(batch)
                    stats.errors.append(exc.message)
                    log.warning("sentiment_batch_failed", error=exc.message, reason=exc.reason)
                    if exc.outage:
                        break  # don't hammer a failing/rate-limited API; retry next run
                    continue
                stats.by_llm += done
                stats.failed += len(batch) - done
        log.info(
            "sentiment_run",
            considered=stats.considered,
            rules=stats.by_rules,
            llm=stats.by_llm,
            failed=stats.failed,
        )
        return stats

    async def _score_batch(self, llm: StructuredLLM, batch: list[NewsItemRow]) -> int:
        result = await llm.parse(
            model=self._settings.llm_model_sentiment,
            system=self._prompt.text,
            user=render_items(batch, self._name_for),
            output=SentimentBatchOut,
            max_tokens=8000,
            effort="low",
        )
        wanted = {r.id for r in batch}
        now = self._clock()
        updates: dict[str, SentimentUpdate] = {}
        for j in result.value.results:
            if j.id not in wanted or j.id in updates:
                continue  # unknown or duplicate id: ignore (never trust ids blindly)
            label, score, confidence = normalize(j)
            updates[j.id] = SentimentUpdate(
                news_id=j.id,
                label=label,
                score=score,
                confidence=confidence,
                material=j.is_financially_material,
                reason=j.reason.strip()[:300] or None,
                model=result.model,
                prompt_version=self._prompt.version,
                scored_at=now,
            )
        await self._repo.save_sentiment(list(updates.values()))
        missing = sorted(wanted - updates.keys())
        await self._repo.mark_sentiment_failed(missing, "missing from LLM output")
        return len(updates)


def _merge(into: SentimentRunStats, other: SentimentRunStats) -> None:
    into.considered += other.considered
    into.by_rules += other.by_rules
    into.by_llm += other.by_llm
    into.failed += other.failed
    into.skipped_no_llm += other.skipped_no_llm
    into.errors += other.errors
