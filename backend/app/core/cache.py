"""Small async caches; concurrent requests for a key share one upstream load."""

import asyncio
from collections.abc import Callable, Coroutine, Hashable
from datetime import datetime, timedelta
from typing import Any

from cachetools import TTLCache

from app.core.errors import AppError, ProviderUnavailableError


class AsyncTTLCache[V]:
    def __init__(self, *, maxsize: int = 512, ttl_seconds: float = 900) -> None:
        self._enabled = ttl_seconds > 0
        self._cache: TTLCache[Hashable, V] = TTLCache(maxsize=maxsize, ttl=max(ttl_seconds, 1))
        self._loads: dict[Hashable, asyncio.Task[V]] = {}

    async def get_or_set(
        self,
        key: Hashable,
        factory: Callable[[], Coroutine[Any, Any, V]],
        *,
        fresh: Callable[[V], bool] = lambda _: True,
    ) -> V:
        """A cached value that is no longer `fresh` is reloaded, and kept if that fails."""
        if not (self._enabled and key in self._cache):
            return await self.refresh(key, factory)
        value = self._cache[key]
        if fresh(value):
            return value
        try:
            return await self.refresh(key, factory)
        except AppError:
            return value

    async def refresh(self, key: Hashable, factory: Callable[[], Coroutine[Any, Any, V]]) -> V:
        """Loads and replaces the value; when the factory fails the old value stays.

        The load is shielded: a caller that stops waiting does not throw the download away.
        """
        if not self._enabled:
            return await factory()
        task = self._loads.get(key)
        if task is None:
            task = self._loads[key] = asyncio.create_task(self._load(key, factory))
            task.add_done_callback(_consume)
        return await asyncio.shield(task)

    async def _load(self, key: Hashable, factory: Callable[[], Coroutine[Any, Any, V]]) -> V:
        try:
            value = await factory()
            self._cache[key] = value
            return value
        finally:
            self._loads.pop(key, None)

    def peek(self, key: Hashable) -> V | None:
        """The cached value; never loads."""
        return self._cache.get(key) if self._enabled else None

    def clear(self) -> None:
        self._cache.clear()


def _consume(task: asyncio.Task[Any]) -> None:
    """Every waiter may be gone: avoids "Task exception was never retrieved"."""
    if not task.cancelled():
        task.exception()


class LastGood[V]:
    """One value that is reloaded after `ttl`; while its source is down the last one is served.

    After a failure the source is left alone for `retry_after`, so that a dead source does not
    slow down every request. Raises ProviderUnavailableError without a value young enough.
    """

    def __init__(
        self,
        load: Callable[[], Coroutine[Any, Any, V]],
        *,
        ttl: timedelta,
        max_age: timedelta,
        clock: Callable[[], datetime],
        retry_after: timedelta = timedelta(minutes=2),
    ) -> None:
        self._load = load
        self._ttl = ttl
        self._max_age = max_age
        self._retry_after = retry_after
        self._clock = clock
        self._loads: AsyncTTLCache[tuple[V, datetime]] = AsyncTTLCache(maxsize=1)
        self._value: tuple[V, datetime] | None = None
        self._retry_at: datetime | None = None

    async def get(self, budget_seconds: float | None = None) -> tuple[V, datetime]:
        """The value and when it was loaded. A load that exceeds the budget goes on in the
        background: a later request finds its result."""
        now = self._clock()
        if self._value and now - self._value[1] < self._ttl:
            return self._value
        if self._retry_at is None or now >= self._retry_at:
            try:
                async with asyncio.timeout(budget_seconds):
                    return await self._loads.refresh("value", self._reload)
            except (AppError, TimeoutError):
                self._retry_at = now + self._retry_after
        if self._value and now - self._value[1] < self._max_age:
            return self._value
        raise ProviderUnavailableError("Data source is unavailable")

    async def _reload(self) -> tuple[V, datetime]:
        value = (await self._load(), self._clock())
        self._value = value
        self._retry_at = None
        return value
