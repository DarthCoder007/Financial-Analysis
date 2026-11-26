"""Test doubles for the LLM layer (no network, deterministic)."""

import re
from collections.abc import Callable
from typing import cast

from pydantic import BaseModel

from app.analysis.narrative import NarrativeOut
from app.llm.client import Effort, LLMError, LLMResult, TokenUsage
from app.news.kap_detail import CatalystJudgement, CatalystsOut
from app.sentiment.service import ItemJudgement, SentimentBatchOut

Handler = Callable[[str], BaseModel | Exception]
_ITEM_RE = re.compile(r'<news id="([^"]+)">.*?title: (.*?)\n', re.S)


def default_sentiment(user: str) -> BaseModel:
    """Özel Durum / trafik -> bullish material; insider trade -> mildly bullish; rest neutral."""
    results = []
    for item_id, title in _ITEM_RE.findall(user):
        if "Özel Durum" in title or "rekor" in title.lower():
            j = ItemJudgement(
                id=item_id,
                label="bullish",
                score=0.6,
                confidence=0.8,
                is_financially_material=True,
                reason="Olumlu operasyonel veri.",
            )
        elif "Pay Alım Satım" in title:
            j = ItemJudgement(
                id=item_id,
                label="bullish",
                score=0.15,
                confidence=0.4,
                is_financially_material=True,
                reason="İçeriden alım bildirimi.",
            )
        else:
            j = ItemJudgement(
                id=item_id,
                label="neutral",
                score=0.0,
                confidence=0.7,
                is_financially_material=False,
                reason="Rutin duyuru.",
            )
        results.append(j)
    return SentimentBatchOut(results=results)


def default_narrative(_user: str) -> BaseModel:
    return NarrativeOut(
        summary="Teknik görünüm ve haber akışı birlikte değerlendirildiğinde baz senaryo öne "
        "çıkıyor.",
        bullish_thesis=(
            "Fiyat yakın direncin üzerine çıkar ve momentum güçlenirse yükseliş öne çıkabilir."
        ),
        base_thesis="Fiyat destek ile direnç arasında kalırsa yatay seyir sürebilir.",
        bearish_thesis="Fiyat yakın desteğin altına inerse düşüş senaryosu ağırlık kazanabilir.",
        rationale=[
            "Fiyat orta vadeli ortalamaların üzerinde seyrediyor.",
            "Haber akışı ılımlı olumlu.",
        ],
        risks=["Oynaklık artarsa sinyaller hızla değişebilir."],
    )


IMPACT = "Konya Selçuklu Belediyesi ile 1.600.000 USD bedelli sözleşme imzalandı."


def default_catalysts(user: str) -> BaseModel:
    ids = re.findall(r'<disclosure id="([^"]+)">', user)
    return CatalystsOut(
        results=[
            CatalystJudgement(id=i, catalyst_type="yeni_is_iliskisi", impact_summary=IMPACT)
            for i in ids
        ]
    )


class FakeLLM:
    def __init__(
        self,
        *,
        sentiment: Handler | None = default_sentiment,
        narrative: Handler | None = default_narrative,
        catalysts: Handler | None = default_catalysts,
    ) -> None:
        self.handlers: dict[type[BaseModel], Handler | None] = {
            SentimentBatchOut: sentiment,
            NarrativeOut: narrative,
            CatalystsOut: catalysts,
        }
        self.calls: list[tuple[str, str, str]] = []  # (output type, model, user message)
        self.systems: list[str] = []  # system prompt of every call
        self.usage: tuple[TokenUsage, ...] = ()  # billed for every answer

    def count(self, output: type[BaseModel]) -> int:
        return sum(1 for name, _, _ in self.calls if name == output.__name__)

    async def available(self) -> bool:
        return True

    async def parse[T: BaseModel](
        self,
        *,
        model: str,
        system: str,
        user: str,
        output: type[T],
        max_tokens: int,
        effort: Effort = "low",
        refusal_fallback: bool = False,
    ) -> LLMResult[T]:
        assert system
        assert "<news id=" not in system
        self.calls.append((output.__name__, model, user))
        self.systems.append(system)
        handler = self.handlers.get(output)
        if handler is None:
            raise LLMError("no fake handler")
        value = handler(user)
        if isinstance(value, Exception):
            raise value
        return LLMResult(value=cast(T, value), model=f"fake-{model}", usage=self.usage)

    async def aclose(self) -> None:
        return None
