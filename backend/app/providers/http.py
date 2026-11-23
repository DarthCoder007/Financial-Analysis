"""Shared outbound HTTP: one AsyncClient, retries with backoff, and per-host pacing.

Transient failures (network errors, timeouts, 5xx, 429) are retried with exponential backoff.
After the last attempt a 429 becomes RateLimitedError and everything else ProviderUnavailableError.
Other 4xx responses are returned to the caller unchanged, as is a 429 if retry_throttled=False.
"""

import asyncio
import time
from typing import Any

import httpx
import structlog
from tenacity import (
    AsyncRetrying,
    RetryError,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import Settings
from app.core.errors import ProviderUnavailableError, RateLimitedError

log = structlog.get_logger(__name__)


def build_http_client(settings: Settings) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": settings.http_user_agent, "Accept-Language": "tr,en;q=0.8"},
        timeout=httpx.Timeout(settings.http_timeout_seconds),
        follow_redirects=True,
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
    )


class _RetryableStatusError(Exception):
    def __init__(self, response: httpx.Response) -> None:
        super().__init__(f"HTTP {response.status_code}")
        self.response = response


class Pacer:
    """Serializes calls and enforces a minimum interval between them (polite scraping)."""

    def __init__(self, min_interval_seconds: float) -> None:
        self._min_interval = min_interval_seconds
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def __aenter__(self) -> None:
        await self._lock.acquire()
        wait = self._last + self._min_interval - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)

    async def __aexit__(self, *_: object) -> None:
        self._last = time.monotonic()
        self._lock.release()


async def request_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    provider: str,
    attempts: int = 3,
    backoff_seconds: float = 0.5,
    retry_throttled: bool = True,
    **kwargs: Any,
) -> httpx.Response:
    try:
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(attempts),
            wait=wait_exponential(multiplier=backoff_seconds, max=8),
            retry=retry_if_exception_type((httpx.TransportError, _RetryableStatusError)),
        ):
            with attempt:
                n = attempt.retry_state.attempt_number
                if n > 1:
                    log.info("http_retry", provider=provider, url=url, attempt=n)
                response = await client.request(method, url, **kwargs)
                throttled = retry_throttled and response.status_code == 429
                if throttled or response.status_code >= 500:
                    raise _RetryableStatusError(response)
                return response
    except RetryError as err:
        last = err.last_attempt.exception()
        details = {"provider": provider}
        if isinstance(last, _RetryableStatusError):
            if last.response.status_code == 429:
                raise RateLimitedError(f"{provider} rate limit reached", details=details) from None
            raise ProviderUnavailableError(
                f"{provider} returned HTTP {last.response.status_code}", details=details
            ) from None
        log.warning("http_failed", provider=provider, url=url, error=repr(last))
        raise ProviderUnavailableError(f"{provider} request failed", details=details) from None
    raise AssertionError("unreachable")  # pragma: no cover


async def fetch_document(
    client: httpx.AsyncClient, url: str, *, provider: str, attempts: int, backoff_seconds: float
) -> httpx.Response:
    """A public page or file: anything but a 200 means that the source is unavailable."""
    details = {"provider": provider}
    try:
        response = await request_with_retry(
            client,
            "GET",
            url,
            provider=provider,
            attempts=attempts,
            backoff_seconds=backoff_seconds,
        )
    except httpx.HTTPError as exc:  # undecodable body, redirect loop
        log.warning("http_failed", provider=provider, url=url, error=repr(exc))
        raise ProviderUnavailableError(f"{provider} request failed", details=details) from None
    if response.status_code != 200:
        raise ProviderUnavailableError(
            f"{provider} returned HTTP {response.status_code}", details=details
        )
    return response
