"""Small async TTL cache with per-key locking to prevent duplicate upstream fetches."""

import asyncio
from collections.abc import Awaitable, Callable, Hashable

from cachetools import TTLCache


class AsyncTTLCache[V]:
    def __init__(self, *, maxsize: int = 512, ttl_seconds: float = 900) -> None:
        self._enabled = ttl_seconds > 0
        self._cache: TTLCache[Hashable, V] = TTLCache(maxsize=maxsize, ttl=max(ttl_seconds, 1))
        self._locks: dict[Hashable, asyncio.Lock] = {}

    async def get_or_set(self, key: Hashable, factory: Callable[[], Awaitable[V]]) -> V:
        if not self._enabled:
            return await factory()
        if key in self._cache:
            return self._cache[key]
        lock = self._locks.setdefault(key, asyncio.Lock())
        try:
            async with lock:
                if key in self._cache:
                    return self._cache[key]
                value = await factory()
                self._cache[key] = value
                return value
        finally:
            if not lock.locked():
                self._locks.pop(key, None)

    def clear(self) -> None:
        self._cache.clear()
        self._locks.clear()
