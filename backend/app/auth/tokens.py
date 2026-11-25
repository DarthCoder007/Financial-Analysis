"""Short-lived access tokens (JWT, HS256) and opaque refresh tokens."""

import hashlib
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
import structlog

from app.core.config import Settings
from app.core.errors import UnauthorizedError

log = structlog.get_logger(__name__)

ALGORITHM = "HS256"
ISSUER = "esvex"
AUDIENCE = "esvex-api"
REFRESH_BYTES = 32


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: str
    session_id: str


class TokenCodec:
    def __init__(self, settings: Settings, *, clock: Callable[[], datetime]) -> None:
        if settings.auth_jwt_secret is not None:
            self._secret = settings.auth_jwt_secret.get_secret_value()
        else:
            # Refresh tokens live in the database, so a restart only makes clients refresh once.
            # With several processes the secret has to be configured.
            self._secret = secrets.token_hex(32)
            if settings.is_production:
                log.warning("auth_secret_missing", hint="set AUTH_JWT_SECRET")
        self.lifetime = timedelta(minutes=settings.auth_access_token_minutes)
        self._clock = clock

    def issue(self, user_id: str, session_id: str) -> str:
        now = self._clock()
        claims = {
            "sub": user_id,
            "sid": session_id,
            "iss": ISSUER,
            "aud": AUDIENCE,
            "iat": int(now.timestamp()),
            "exp": int((now + self.lifetime).timestamp()),
        }
        return jwt.encode(claims, self._secret, algorithm=ALGORITHM)

    def read(self, token: str) -> AccessClaims:
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[ALGORITHM],
                issuer=ISSUER,
                audience=AUDIENCE,
                options={
                    "require": ["sub", "sid", "iss", "aud", "iat", "exp"],
                    # Compared with the injected clock below.
                    "verify_exp": False,
                    "verify_iat": False,
                },
            )
        except jwt.InvalidTokenError:
            raise UnauthorizedError("invalid_token") from None
        user_id, session_id, expires = claims["sub"], claims["sid"], claims["exp"]
        if not (isinstance(session_id, str) and isinstance(expires, int)):
            raise UnauthorizedError("invalid_token")
        if datetime.fromtimestamp(expires, UTC) <= self._clock():
            raise UnauthorizedError("token_expired")
        return AccessClaims(user_id=user_id, session_id=session_id)


def new_refresh_token() -> str:
    return secrets.token_urlsafe(REFRESH_BYTES)


def token_hash(token: str) -> str:
    """The token is random, not a password: a fast hash is enough."""
    return hashlib.sha256(token.encode()).hexdigest()
