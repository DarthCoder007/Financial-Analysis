"""Brute-force protection of sign-in and sign-up, per address and per e-mail (in-process)."""

import math
import time
from collections.abc import Callable

import structlog

from app.core.config import Settings
from app.core.errors import TooManyRequestsError
from app.core.rate_limit import RateLimiter

log = structlog.get_logger(__name__)

EMAIL_WINDOW_SECONDS = 15 * 60
# Attempts on one e-mail from anywhere: high enough that a stranger cannot easily lock the owner
# out, low enough that many addresses cannot guess together.
ANYWHERE_FACTOR = 5
EMAILS_REMEMBERED = 50_000


class AuthThrottle:
    def __init__(self, settings: Settings, *, now: Callable[[], float] = time.monotonic) -> None:
        self._address = RateLimiter(settings.auth_rate_limit_ip_per_minute, now=now)
        self._registrations = RateLimiter(
            settings.auth_rate_limit_register_per_hour, window_seconds=3600, now=now
        )
        attempts = settings.auth_rate_limit_email_attempts
        self._email = RateLimiter(
            attempts, window_seconds=EMAIL_WINDOW_SECONDS, now=now, size=EMAILS_REMEMBERED
        )
        self._email_anywhere = RateLimiter(
            attempts * ANYWHERE_FACTOR,
            window_seconds=EMAIL_WINDOW_SECONDS,
            now=now,
            size=EMAILS_REMEMBERED,
        )

    def check_address(self, client: str) -> None:
        _take(self._address, client, "address")

    def check_registration(self, client: str) -> None:
        _take(self._registrations, client, "registration")

    def check_email(self, client: str, email: str) -> None:
        """Counts the attempt before the password is checked: parallel guesses count as well."""
        _take(self._email, f"{client}|{email}", "email")
        _take(self._email_anywhere, email, "email_anywhere")

    def succeeded(self, client: str, email: str) -> None:
        self._email.refund(f"{client}|{email}")
        self._email_anywhere.refund(email)


def _take(limiter: RateLimiter, key: str, scope: str) -> None:
    wait = limiter.retry_after(key)
    if wait > 0:
        log.warning("auth_rate_limited", scope=scope)  # no address, no e-mail
        raise TooManyRequestsError(math.ceil(wait))
