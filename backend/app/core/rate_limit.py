"""Inbound rate limiting: one token bucket per client address and request class (in-process).

The client address is the socket peer. Behind a reverse proxy run uvicorn with `--proxy-headers
--forwarded-allow-ips <proxy>`; X-Forwarded-For is never read here because clients can forge it.
"""

import ipaddress
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import structlog
from cachetools import LRUCache
from fastapi import Request, Response

from app.core.errors import TooManyRequestsError, app_error_response

log = structlog.get_logger(__name__)

MAX_CLIENTS = 10_000
HEALTH_PATH = "/api/v1/health"  # probes are never limited


@dataclass(slots=True)
class _Bucket:
    tokens: float
    updated: float


class RateLimiter:
    """`limit` requests per window on average, with bursts of up to `limit`."""

    def __init__(
        self,
        limit: int,
        *,
        window_seconds: float = 60,
        now: Callable[[], float] = time.monotonic,
        size: int = MAX_CLIENTS,
    ) -> None:
        self._capacity = float(limit)
        self._rate = self._capacity / window_seconds
        self._now = now
        self._buckets: LRUCache[str, _Bucket] = LRUCache(maxsize=size)

    def retry_after(self, key: str) -> float:
        """Takes a token. 0.0 = allowed, otherwise seconds until the next token."""
        now = self._now()
        bucket = self._buckets.get(key)
        if bucket is None:
            bucket = self._buckets[key] = _Bucket(self._capacity, now)
        refill = (now - bucket.updated) * self._rate
        bucket.tokens = min(self._capacity, bucket.tokens + refill)
        bucket.updated = now
        if bucket.tokens >= 1:
            bucket.tokens -= 1
            return 0.0
        return (1 - bucket.tokens) / self._rate

    def refund(self, key: str) -> None:
        """Gives a token back (an attempt that turned out to be legitimate)."""
        bucket = self._buckets.get(key)
        if bucket is not None:
            bucket.tokens = min(self._capacity, bucket.tokens + 1)


def client_key(host: str | None) -> str:
    """IPv6 clients are grouped by /64 (one subscriber usually controls a whole /64)."""
    if host is None:
        return "unknown"
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network((address, 64), strict=False))
    return host


def client_of(request: Request) -> str:
    return client_key(request.client.host if request.client else None)


def enforce(limiter: RateLimiter, request: Request) -> None:
    wait = limiter.retry_after(client_of(request))
    if wait > 0:
        seconds = math.ceil(wait)
        log.warning("rate_limited", path=request.url.path, retry_after=seconds)
        raise TooManyRequestsError(seconds)


def rate_limit_middleware(
    limiter: RateLimiter,
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    """The general limit. Routes with a stricter one declare it as a dependency (api/deps.py)."""

    async def middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.url.path != HEALTH_PATH:
            try:
                enforce(limiter, request)
            except TooManyRequestsError as exc:  # exception handlers run inside the middleware
                return app_error_response(exc)
        return await call_next(request)

    return middleware
