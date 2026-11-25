"""Daily limit of LLM cost and calls, counted per model in the database (table llm_usage).

Every call of the app goes through `BudgetedLLM`, so no service can spend past the limit. A used-up
budget is an ordinary `LLMError(reason="budget")`: callers take the same deterministic path as
without an LLM. The day is the calendar day in Turkey.

A call reserves what it could cost at most until its real usage is known, so calls that run at the
same time cannot pass the limit together; the cost can exceed the limit by one call at most. When
the usage stays unknown (timeout, cancelled), the reserved amount counts. Without a readable
counter no call is made.
"""

import asyncio
import datetime as dt
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import structlog
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import LLMUsageRow
from app.llm.client import Effort, LLMError, LLMResult, StructuredLLM, TokenUsage

log = structlog.get_logger(__name__)

TZ_TR = ZoneInfo("Europe/Istanbul")
CHARS_PER_TOKEN = 2  # cautious: Turkish text has more
MICRO = 1_000_000


@dataclass(frozen=True, slots=True)
class Price:
    """USD per million tokens, the same number in micro-dollars per token."""

    input: float
    output: float
    cache_read: float
    cache_write: float  # 5 minutes


# List prices (2026-11). Dated model ids start with the key.
PRICES: dict[str, Price] = {
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01, 0.125),
    "claude-sonnet-5-5": Price(2.0, 10.0, 0.10, 2.50),
    "claude-opus-5-5": Price(4.0, 20.0, 0.20, 5.0),
    "claude-fable-5-2": Price(8.0, 40.0, 0.20, 10.0),
}
HAIKU_LONG = Price(0.50, 2.50, 0.05, 0.625)
HAIKU_LONG_PROMPT = 100_000  # tokens above which this price applies
UNKNOWN = Price(10.0, 50.0, 1.0, 12.5)  # dearer than every known model


def price_of(model: str, prompt_tokens: int) -> Price:
    for name, price in PRICES.items():
        if model == name or model.startswith(f"{name}-"):
            if name == "claude-haiku-5-5" and prompt_tokens > HAIKU_LONG_PROMPT:
                return HAIKU_LONG
            return price
    return UNKNOWN


def cost_microusd(u: TokenUsage) -> int:
    price = price_of(u.model, u.input + u.cache_read + u.cache_write)
    exact = (
        u.input * price.input
        + u.output * price.output
        + u.cache_read * price.cache_read
        + u.cache_write * price.cache_write
    )
    return math.ceil(round(exact, 6))


def worst_case(model: str, chars: int, max_tokens: int) -> int:
    """Micro-dollars one request can cost: nothing cached, the longest answer."""
    return cost_microusd(
        TokenUsage(model=model, cache_write=chars // CHARS_PER_TOKEN, output=max_tokens)
    )


@dataclass(frozen=True, slots=True)
class BudgetStatus:
    day: dt.date
    used_microusd: int
    limit_microusd: int
    calls: int
    max_calls: int
    resets_at: datetime

    @property
    def exhausted(self) -> bool:
        return self.used_microusd >= self.limit_microusd or self.calls >= self.max_calls


@dataclass(frozen=True, slots=True)
class _Entry:
    """Increment of one row."""

    day: dt.date
    model: str
    calls: int
    usage: TokenUsage
    cost: int


@dataclass(eq=False, slots=True)
class Reservation:
    day: dt.date
    model: str
    microusd: int


@dataclass(slots=True)
class LLMBudget:
    sessionmaker: async_sessionmaker[AsyncSession]
    limit_usd: float
    max_calls: int
    clock: Callable[[], datetime]
    _running: list[Reservation] = field(default_factory=list)
    _unsaved: list[_Entry] = field(default_factory=list)  # a failed write is tried again
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _reported: dt.date | None = None

    async def status(self) -> BudgetStatus:
        """Raises SQLAlchemyError."""
        day = self.clock().astimezone(TZ_TR).date()
        stmt = select(
            func.coalesce(func.sum(LLMUsageRow.cost_microusd), 0),
            func.coalesce(func.sum(LLMUsageRow.calls), 0),
        ).where(LLMUsageRow.date == day)
        async with self.sessionmaker() as session:
            cost, calls = (await session.execute(stmt)).one()
        unsaved = [e for e in self._unsaved if e.day == day]
        midnight = datetime.combine(day + timedelta(days=1), dt.time(), TZ_TR)
        return BudgetStatus(
            day=day,
            used_microusd=int(cost) + sum(e.cost for e in unsaved),
            limit_microusd=round(self.limit_usd * MICRO),
            calls=int(calls) + sum(e.calls for e in unsaved),
            max_calls=self.max_calls,
            resets_at=midnight.astimezone(dt.UTC),
        )

    async def available(self) -> bool:
        """Whether the next call would be made."""
        try:
            async with self._lock:
                return self._room(await self.status())
        except SQLAlchemyError:
            log.exception("llm_budget_unreadable")
            return False

    async def reserve(self, model: str, microusd: int) -> Reservation:
        """Raises LLMError when the call must not be made."""
        async with self._lock:
            try:
                status = await self.status()
            except SQLAlchemyError:
                log.exception("llm_budget_unreadable")
                raise LLMError("LLM usage counter unavailable") from None
            if not self._room(status):
                raise LLMError("Daily LLM budget used up", reason="budget")
            reservation = Reservation(status.day, model, microusd)
            self._running.append(reservation)
            return reservation

    async def settle(self, reservation: Reservation, usage: Sequence[TokenUsage] | None) -> None:
        """`usage`: what was billed, empty when nothing was; None when it is not known."""
        day, model = reservation.day, reservation.model
        if usage is None:
            entries = [_Entry(day, model, 1, TokenUsage(model=model), reservation.microusd)]
        elif not usage:
            entries = [_Entry(day, model, 1, TokenUsage(model=model), 0)]
        else:  # several attempts (server-side fallback) are one call
            entries = [
                _Entry(day, u.model, int(i == 0), u, cost_microusd(u)) for i, u in enumerate(usage)
            ]
        # Counted before the first await, so a cancelled caller cannot lose them.
        self._running.remove(reservation)
        self._unsaved += entries
        async with self._lock:
            saving = list(self._unsaved)
            try:
                await self._save(saving)
            except SQLAlchemyError:  # stays counted in memory
                log.exception("llm_usage_not_saved", entries=len(saving))
                return
            del self._unsaved[: len(saving)]

    def _room(self, status: BudgetStatus) -> bool:
        if status.exhausted and self._reported != status.day:
            self._reported = status.day
            log.warning(
                "llm_budget_exhausted",
                day=status.day.isoformat(),
                used_usd=status.used_microusd / MICRO,
                limit_usd=self.limit_usd,
                calls=status.calls,
                max_calls=status.max_calls,
            )
        running = [r for r in self._running if r.day == status.day]
        return (
            status.used_microusd + sum(r.microusd for r in running) < status.limit_microusd
            and status.calls + len(running) < status.max_calls
        )

    async def _save(self, entries: Sequence[_Entry]) -> None:
        now = self.clock()
        async with self.sessionmaker() as session, session.begin():
            for e in entries:
                added = {
                    "calls": e.calls,
                    "input_tokens": e.usage.input,
                    "output_tokens": e.usage.output,
                    "cache_read_tokens": e.usage.cache_read,
                    "cache_write_tokens": e.usage.cache_write,
                    "cost_microusd": e.cost,
                }
                found = await session.scalar(
                    update(LLMUsageRow)
                    .where(LLMUsageRow.date == e.day, LLMUsageRow.model == e.model)
                    .values(
                        updated_at=now,
                        **{k: getattr(LLMUsageRow, k) + v for k, v in added.items()},
                    )
                    .returning(LLMUsageRow.date)
                    .execution_options(synchronize_session=False)
                )
                if found is None:
                    session.add(LLMUsageRow(date=e.day, model=e.model, updated_at=now, **added))
                    await session.flush()


class BudgetedLLM:
    """`StructuredLLM` that counts every call and makes none without budget."""

    def __init__(self, inner: StructuredLLM, budget: LLMBudget) -> None:
        self._inner = inner
        self._budget = budget

    async def available(self) -> bool:
        return await self._inner.available() and await self._budget.available()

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
        most = worst_case(model, len(system) + len(user), max_tokens)
        reservation = await self._budget.reserve(model, most)
        usage: Sequence[TokenUsage] | None = None
        try:
            result = await self._inner.parse(
                model=model,
                system=system,
                user=user,
                output=output,
                max_tokens=max_tokens,
                effort=effort,
                refusal_fallback=refusal_fallback,
            )
            usage = result.usage
            return result
        except LLMError as exc:
            usage = exc.usage
            raise
        finally:  # also when the caller gives up waiting
            await self._budget.settle(reservation, usage)

    async def aclose(self) -> None:
        await self._inner.aclose()
