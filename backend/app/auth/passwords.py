"""Password hashing (Argon2id) off the event loop, with bounded memory use."""

import asyncio
from functools import cached_property

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi.concurrency import run_in_threadpool

from app.domain.passwords import normalize

MAX_PARALLEL = 2  # every hash needs the configured memory


class Passwords:
    def __init__(self, *, memory_kib: int) -> None:
        self._hasher = PasswordHasher(memory_cost=memory_kib)
        self._slots = asyncio.Semaphore(MAX_PARALLEL)

    async def hash(self, password: str) -> str:
        async with self._slots:
            return await run_in_threadpool(self._hasher.hash, normalize(password))

    async def matches(self, password_hash: str | None, password: str) -> bool:
        """An unknown account (None) takes as long as a wrong password."""
        async with self._slots:
            return await run_in_threadpool(self._verify, password_hash, normalize(password))

    def outdated(self, password_hash: str) -> bool:
        return self._hasher.check_needs_rehash(password_hash)

    def _verify(self, password_hash: str | None, password: str) -> bool:
        try:
            valid = self._hasher.verify(password_hash or self._decoy, password)
        except (VerificationError, InvalidHashError):
            return False
        return valid and password_hash is not None

    @cached_property
    def _decoy(self) -> str:
        return self._hasher.hash("decoy")
