"""Daily LLM budget: prices, the persistent counter, limits under concurrency, and what the
Anthropic client reports as billed. No network: the SDK runs on a mock transport."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from app.db.base import Base
from app.db.models import LLMUsageRow
from app.db.session import build_engine, build_sessionmaker
from app.llm.budget import BudgetedLLM, LLMBudget, cost_microusd, price_of, worst_case
from app.llm.client import AnthropicLLM, LLMError, LLMResult, TokenUsage

HAIKU, SONNET = "claude-haiku-5-5", "claude-sonnet-5-5"
NOON = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)  # 12:00 in Turkey
DAY = date(2026, 11, 25)


class Out(BaseModel):
    text: str


class Clock:
    now = NOON

    def __call__(self) -> datetime:
        return self.now


class Inner:
    """Answers with the given usage; blocks while `gate` is closed."""

    def __init__(self, usage: tuple[TokenUsage, ...] = ()) -> None:
        self.usage = usage
        self.error: Exception | None = None
        self.gate = asyncio.Event()
        self.gate.set()
        self.calls = 0

    async def available(self) -> bool:
        return True

    async def parse(self, **_: Any) -> LLMResult[Any]:
        self.calls += 1
        await self.gate.wait()
        if self.error:
            raise self.error
        return LLMResult(value=Out(text="ok"), model=HAIKU, usage=self.usage)

    async def aclose(self) -> None:
        return None


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    engine = build_engine(f"sqlite+aiosqlite:///{(tmp_path / 'budget.db').as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def make(engine: AsyncEngine, clock: Clock) -> Callable[..., LLMBudget]:
    def build(limit_usd: float = 1.0, max_calls: int = 100) -> LLMBudget:
        return LLMBudget(
            build_sessionmaker(engine), limit_usd=limit_usd, max_calls=max_calls, clock=clock
        )

    return build


async def call(llm: BudgetedLLM, model: str = HAIKU, max_tokens: int = 1000) -> LLMResult[Out]:
    return await llm.parse(model=model, system="s", user="u", output=Out, max_tokens=max_tokens)


async def rows(engine: AsyncEngine) -> list[LLMUsageRow]:
    sessions: async_sessionmaker[Any] = build_sessionmaker(engine)
    async with sessions() as session:
        return list(await session.scalars(select(LLMUsageRow).order_by(LLMUsageRow.model)))


# ── prices ───────────────────────────────────────────────
def test_cost_follows_the_list_price_of_each_kind_of_token() -> None:
    haiku = TokenUsage(model=HAIKU, input=1000, output=1000, cache_read=10_000, cache_write=1000)
    assert cost_microusd(haiku) == 100 + 500 + 100 + 125
    sonnet = TokenUsage(model=SONNET, input=1000, output=1000, cache_read=1000, cache_write=1000)
    assert cost_microusd(sonnet) == 2000 + 10_000 + 100 + 2500
    assert cost_microusd(TokenUsage(model=HAIKU, cache_read=1)) == 1  # rounded up
    assert cost_microusd(TokenUsage(model=SONNET)) == 0


def test_price_of_long_prompts_dated_and_unknown_models() -> None:
    assert price_of(HAIKU, 100_000).input == 0.10
    assert price_of(HAIKU, 100_001).input == 0.50
    assert price_of(f"{SONNET}-20261001", 10) == price_of(SONNET, 10)
    for model in ("claude-next", "claude-sonnet-5", ""):
        assert price_of(model, 10).output >= price_of("claude-fable-5-2", 10).output


def test_the_worst_case_covers_a_real_call() -> None:
    real = TokenUsage(model=SONNET, input=2295, output=1304, cache_write=3153)  # live, 2026-11-25
    assert worst_case(SONNET, chars=(2295 + 3153) * 2, max_tokens=8000) > cost_microusd(real)


# ── counter ──────────────────────────────────────────────
async def test_usage_is_stored_per_day_and_model(
    engine: AsyncEngine, make: Callable[..., LLMBudget], clock: Clock
) -> None:
    budget = make()
    haiku = Inner((TokenUsage(model=HAIKU, input=10, output=20, cache_read=30, cache_write=40),))
    for _ in range(2):
        await call(BudgetedLLM(haiku, budget))
    await call(BudgetedLLM(Inner((TokenUsage(model=SONNET, output=100),)), budget), SONNET)
    stored = await rows(engine)
    assert [(r.date, r.model, r.calls) for r in stored] == [(DAY, HAIKU, 2), (DAY, SONNET, 1)]
    first = stored[0]
    assert (first.input_tokens, first.output_tokens) == (20, 40)
    assert (first.cache_read_tokens, first.cache_write_tokens) == (60, 80)
    assert stored[1].cost_microusd == 1000

    again = await make().status()  # another process
    assert (again.calls, again.used_microusd) == (3, 1000 + first.cost_microusd)
    assert again.resets_at == datetime(2026, 11, 25, 21, 0, tzinfo=UTC)


async def test_the_day_is_the_turkish_one(
    engine: AsyncEngine, make: Callable[..., LLMBudget], clock: Clock
) -> None:
    budget = make(max_calls=1)
    llm = BudgetedLLM(Inner(), budget)
    clock.now = datetime(2026, 11, 25, 20, 59, tzinfo=UTC)
    await call(llm)
    assert not await llm.available()
    with pytest.raises(LLMError) as exc:
        await call(llm)
    assert (exc.value.reason, exc.value.outage) == ("budget", True)
    clock.now += timedelta(minutes=1)
    assert await llm.available()
    await call(llm)
    assert [r.date for r in await rows(engine)] == [DAY, date(2026, 11, 26)]


async def test_a_fallback_of_the_server_is_one_call_at_both_prices(
    engine: AsyncEngine, make: Callable[..., LLMBudget]
) -> None:
    usage = (
        TokenUsage(model=SONNET, input=1000),
        TokenUsage(model="claude-opus-5-5", input=1000, output=100),
    )
    budget = make()
    await call(BudgetedLLM(Inner(usage), budget), SONNET)
    status = await budget.status()
    assert (status.calls, status.used_microusd) == (1, 2000 + 4000 + 2000)


# ── limits ───────────────────────────────────────────────
async def test_the_cost_limit_stops_calls(make: Callable[..., LLMBudget]) -> None:
    inner = Inner((TokenUsage(model=SONNET, output=1000),))  # 0.01 USD
    llm = BudgetedLLM(inner, make(limit_usd=0.02))
    await call(llm)
    await call(llm)
    with pytest.raises(LLMError, match="budget"):
        await call(llm)
    assert inner.calls == 2


@pytest.mark.parametrize("limits", [{"limit_usd": 0.0}, {"max_calls": 0}])
async def test_zero_means_no_call(make: Callable[..., LLMBudget], limits: dict[str, Any]) -> None:
    inner = Inner()
    budget = make(**limits)
    with pytest.raises(LLMError, match="budget"):
        await call(BudgetedLLM(inner, budget))
    assert (await budget.status()).exhausted
    assert inner.calls == 0


async def test_parallel_calls_cannot_pass_the_limit_together(
    make: Callable[..., LLMBudget],
) -> None:
    inner = Inner((TokenUsage(model=SONNET, output=1000),))
    inner.gate.clear()
    budget = make(limit_usd=0.02)
    llm = BudgetedLLM(inner, budget)
    tasks = [asyncio.create_task(call(llm, SONNET, 1000)) for _ in range(6)]
    for _ in range(200):
        await asyncio.sleep(0.005)
        if sum(t.done() for t in tasks) == 4:
            break
    assert inner.calls == 2  # 0.01 USD reserved each
    assert not await llm.available()
    inner.gate.set()
    results = await asyncio.gather(*tasks, return_exceptions=True)
    assert sum(isinstance(r, LLMError) for r in results) == 4
    assert (await budget.status()).calls == 2


async def test_parallel_calls_share_the_call_limit(make: Callable[..., LLMBudget]) -> None:
    inner = Inner()
    llm = BudgetedLLM(inner, make(max_calls=3))
    results = await asyncio.gather(*(call(llm) for _ in range(8)), return_exceptions=True)
    assert sum(isinstance(r, LLMError) for r in results) == 5
    assert inner.calls == 3


# ── failed calls ─────────────────────────────────────────
async def test_failed_calls_cost_what_they_were_billed_for(make: Callable[..., LLMBudget]) -> None:
    budget = make()
    inner = Inner()
    llm = BudgetedLLM(inner, budget)
    inner.error = LLMError("rate limited")
    with pytest.raises(LLMError):
        await call(llm)
    status = await budget.status()
    assert (status.calls, status.used_microusd) == (1, 0)

    inner.error = LLMError(
        "bad", reason="invalid_output", usage=(TokenUsage(model=HAIKU, output=200),)
    )
    with pytest.raises(LLMError):
        await call(llm)
    assert (await budget.status()).used_microusd == 100

    inner.error = LLMError("timed out", usage=None)
    with pytest.raises(LLMError):
        await call(llm, max_tokens=2000)
    status = await budget.status()
    assert (status.calls, status.used_microusd) == (3, 100 + worst_case(HAIKU, 2, 2000))


async def test_a_cancelled_call_counts_with_its_reservation(
    make: Callable[..., LLMBudget],
) -> None:
    inner = Inner()
    inner.gate.clear()
    budget = make()
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(call(BudgetedLLM(inner, budget)), timeout=0.2)
    status = await budget.status()
    assert (status.calls, status.used_microusd) == (1, worst_case(HAIKU, 2, 1000))


async def test_a_failed_write_is_counted_and_repeated(
    engine: AsyncEngine, make: Callable[..., LLMBudget], monkeypatch: pytest.MonkeyPatch
) -> None:
    budget = make(max_calls=2)
    llm = BudgetedLLM(Inner((TokenUsage(model=HAIKU, output=2000),)), budget)
    save = LLMBudget._save

    async def locked(*_: object) -> None:
        raise OperationalError("update", {}, Exception("database is locked"))

    monkeypatch.setattr(LLMBudget, "_save", locked)
    assert (await call(llm)).value.text == "ok"  # the answer is not lost
    assert await rows(engine) == []
    assert (await budget.status()).used_microusd == 1000
    monkeypatch.setattr(LLMBudget, "_save", save)
    await call(llm)
    assert [(r.calls, r.cost_microusd) for r in await rows(engine)] == [(2, 2000)]
    assert (await budget.status()).exhausted


async def test_without_a_readable_counter_no_call_is_made(
    engine: AsyncEngine, make: Callable[..., LLMBudget]
) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    inner = Inner()
    llm = BudgetedLLM(inner, make())
    assert not await llm.available()
    with pytest.raises(LLMError) as exc:
        await call(llm)
    assert exc.value.reason == "unavailable"
    assert inner.calls == 0


# ── Anthropic client ─────────────────────────────────────
USAGE = {
    "input_tokens": 11,
    "output_tokens": 22,
    "cache_read_input_tokens": 33,
    "cache_creation_input_tokens": 44,
}
BILLED = TokenUsage(model=HAIKU, input=11, output=22, cache_read=33, cache_write=44)


def message(text: str = '{"text": "ok"}', **over: Any) -> dict[str, Any]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": HAIKU,
        "content": [{"type": "text", "text": text}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": USAGE,
        **over,
    }


def client(handler: Callable[[httpx2.Request], httpx2.Response]) -> AnthropicLLM:
    llm = AnthropicLLM("test-key", timeout_seconds=5, max_retries=0)
    llm._client = anthropic.AsyncAnthropic(
        api_key="test-key",
        max_retries=0,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    return llm


async def ask(llm: AnthropicLLM) -> LLMResult[Out]:
    return await llm.parse(model=HAIKU, system="s", user="u", output=Out, max_tokens=100)


async def test_the_client_reports_the_billed_tokens() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        return httpx2.Response(200, json=message())

    result = await ask(client(handler))
    assert (result.value.text, result.usage) == ("ok", (BILLED,))
    assert sent[0]["system"][0]["cache_control"] == {"type": "ephemeral"}


async def test_every_attempt_of_a_server_side_fallback_is_billed() -> None:
    attempts = [
        {"type": "message", "model": SONNET, **USAGE},
        {"type": "fallback_message", "model": "claude-opus-5-5", **USAGE},
    ]
    body = message(model="claude-opus-5-5", usage={**USAGE, "iterations": attempts})
    result = await ask(client(lambda _: httpx2.Response(200, json=body)))
    assert [u.model for u in result.usage] == [SONNET, "claude-opus-5-5"]
    assert {u.output for u in result.usage} == {22}


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (message("not json"), "invalid_output"),
        (message('{"other": 1}'), "invalid_output"),
        (message('{"text": "o', stop_reason="max_tokens"), "invalid_output"),
        (message("", stop_reason="refusal"), "refusal"),
    ],
)
async def test_unusable_answers_are_billed(body: dict[str, Any], reason: str) -> None:
    with pytest.raises(LLMError) as exc:
        await ask(client(lambda _: httpx2.Response(200, json=body)))
    assert exc.value.usage == (BILLED,)
    assert exc.value.reason in (reason, "invalid_output")


@pytest.mark.parametrize("status", [400, 401, 429, 500, 529])
async def test_rejected_requests_are_not_billed(status: int) -> None:
    error = {"type": "error", "error": {"type": "x", "message": "no"}}
    with pytest.raises(LLMError) as exc:
        await ask(client(lambda _: httpx2.Response(status, json=error)))
    assert exc.value.usage == ()


async def test_the_bill_of_a_timeout_is_unknown() -> None:
    def slow(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow", request=request)

    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down", request=request)

    with pytest.raises(LLMError) as exc:
        await ask(client(slow))
    assert exc.value.usage is None
    with pytest.raises(LLMError) as exc:
        await ask(client(down))
    assert exc.value.usage == ()
