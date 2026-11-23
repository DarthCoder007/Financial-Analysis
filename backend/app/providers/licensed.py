"""HTTP access shared by the licensed (API key) market data adapters.

These providers are always backed by a free one, so they must fail fast: short timeouts, no retry
while throttled, and a pause after quota, key or network errors. During the pause calls fail
immediately without any request, and the caller falls back.
"""

import asyncio
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import httpx
import structlog

from app.core.errors import AppError, ProviderUnavailableError, RateLimitedError
from app.providers.http import request_with_retry

log = structlog.get_logger(__name__)

NETWORK_PAUSE = 30.0
MINUTE_QUOTA_PAUSE = 60.0
LONG_PAUSE = 3600.0  # daily quota, rejected key, endpoint or symbol outside the plan


@dataclass(frozen=True, slots=True)
class Failure:
    """How a response was rejected; `scoped` pauses only the caller's scope."""

    error: AppError
    pause: float = 0.0
    scoped: bool = False


Classifier = Callable[[int, Any], Failure | None]


class LicensedClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        name: str,
        base_url: str,
        classify: Classifier,
        timeout_seconds: float,
        backoff_seconds: float = 0.5,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._http = http
        self._name = name
        self._base_url = base_url
        self._classify = classify
        self._timeout = timeout_seconds
        self._backoff = backoff_seconds
        self._monotonic = monotonic
        self._paused: dict[str, tuple[float, AppError]] = {}  # scope ("" = all) -> until, why

    @property
    def available(self) -> bool:
        return self._pause("") is None

    async def get_json(
        self,
        path: str,
        *,
        scope: str,
        params: Mapping[str, str | int],
        headers: Mapping[str, str] | None = None,
    ) -> Any:
        """Parsed JSON body of a successful response. Raises an AppError otherwise.

        The key travels in `params` or `headers`, never in `path` (which is logged).
        """
        paused = self._pause("") or self._pause(scope)
        if paused is not None:
            raise type(paused)(paused.message, details=paused.details)
        try:
            async with asyncio.timeout(self._timeout):
                response = await request_with_retry(
                    self._http,
                    "GET",
                    f"{self._base_url}{path}",
                    provider=self._name,
                    attempts=2,
                    backoff_seconds=self._backoff,
                    retry_throttled=False,
                    params=dict(params),
                    headers=dict(headers or {}),
                    follow_redirects=False,  # never carry the key to another host
                )
        except TimeoutError:
            raise self._fail(Failure(self.unavailable("timed out"), NETWORK_PAUSE), scope) from None
        except ProviderUnavailableError as exc:
            raise self._fail(Failure(exc, NETWORK_PAUSE), scope) from None

        try:
            body = response.json()
        except ValueError:
            body = None
        failure = self._classify(response.status_code, body)
        if failure is None and body is None:
            failure = Failure(self.unavailable("returned a non-JSON response"))
        if failure is not None:
            raise self._fail(failure, scope)
        return body

    def unavailable(self, reason: str) -> ProviderUnavailableError:
        return ProviderUnavailableError(f"{self._name} {reason}", details={"provider": self._name})

    def throttled(self, reason: str) -> RateLimitedError:
        return RateLimitedError(f"{self._name} {reason}", details={"provider": self._name})

    def _fail(self, failure: Failure, scope: str) -> AppError:
        if failure.pause:
            now = self._monotonic()
            self._paused = {k: v for k, v in self._paused.items() if v[0] > now}
            key = scope if failure.scoped else ""
            self._paused[key] = (now + failure.pause, failure.error)
            log.warning(
                "provider_paused",
                provider=self._name,
                scope=key or "all",
                seconds=failure.pause,
                reason=failure.error.message,
            )
        return failure.error

    def _pause(self, scope: str) -> AppError | None:
        paused = self._paused.get(scope)
        return paused[1] if paused and paused[0] > self._monotonic() else None
