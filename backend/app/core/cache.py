"""Small async TTL cache; concurrent requests for a key share one upstream load."""

import asyncio
from collections.abc import Callable, Coroutine, Hashable
from typing import Any

from cachetools import TTLCache

from app.core.errors import AppError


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

    def clear(self) -> None:
        self._cache.clear()


def _consume(task: asyncio.Task[Any]) -> None:
    """Every waiter may be gone: avoids "Task exception was never retrieved"."""
    if not task.cancelled():
        task.exception()
