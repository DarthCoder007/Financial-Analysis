"""Daily AI limit per account or device: one unit per new generation, refused calls fail like a
used-up budget, jobs (no scope) are never limited."""

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from app.db.base import Base
from app.db.session import build_engine, build_sessionmaker
from app.llm.budget import BudgetedLLM, LLMBudget, UserQuota, quota_blocked, quota_scope
from app.llm.client import LLMError
from tests.unit.test_llm_budget import Clock, Inner, Out


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    engine = build_engine(f"sqlite+aiosqlite:///{(tmp_path / 'quota.db').as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


def build(engine: AsyncEngine, clock: Clock, limit: int) -> tuple[BudgetedLLM, UserQuota, Inner]:
    sessions = build_sessionmaker(engine)
    budget = LLMBudget(sessions, limit_usd=10.0, max_calls=1000, clock=clock)
    quota = UserQuota(sessions, limit=limit, clock=clock)
    inner = Inner()
    return BudgetedLLM(inner, budget, quota), quota, inner


async def call(llm: BudgetedLLM) -> None:
    await llm.parse(model="claude-haiku-5-5", system="s", user="u", output=Out, max_tokens=10)


async def test_one_unit_per_generation(engine: AsyncEngine) -> None:
    llm, quota, inner = build(engine, Clock(), limit=2)
    for _ in range(2):
        with quota_scope("device-a"):
            await call(llm)
            await call(llm)  # the same generation: free
    assert await quota.used("device-a") == 2
    with quota_scope("device-a") as scope:
        assert not await llm.available()
        with pytest.raises(LLMError) as raised:
            await call(llm)
        assert raised.value.reason == "budget"  # callers take their deterministic path
        assert quota_blocked()
        assert scope is not None
        assert scope.blocked
    assert not quota_blocked()
    assert inner.calls == 4
    with quota_scope("device-b"):  # another tester still has the full limit
        await call(llm)
    await call(llm)  # a job: no scope, no limit
    assert inner.calls == 6
    assert await quota.used("device-a") == 2


async def test_parallel_calls_of_one_generation_take_one_unit(engine: AsyncEngine) -> None:
    llm, quota, _ = build(engine, Clock(), limit=5)
    with quota_scope("device-a"):
        await asyncio.gather(*(call(llm) for _ in range(4)))
    assert await quota.used("device-a") == 1


async def test_the_limit_resets_on_the_turkish_day(engine: AsyncEngine) -> None:
    clock = Clock()
    llm, quota, _ = build(engine, clock, limit=1)
    with quota_scope("device-a"):
        await call(llm)
    with quota_scope("device-a"), pytest.raises(LLMError):
        await call(llm)
    clock.now += timedelta(days=1)
    with quota_scope("device-a"):
        await call(llm)
    assert await quota.used("device-a") == 1


async def test_zero_means_no_personal_limit(engine: AsyncEngine) -> None:
    llm, _, inner = build(engine, Clock(), limit=0)
    for _ in range(20):
        with quota_scope("device-a"):
            await call(llm)
    assert inner.calls == 20
