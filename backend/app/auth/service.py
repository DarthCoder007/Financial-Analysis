"""Optional accounts: sign-up, sign-in, token rotation and the merge of guest data."""

import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

import structlog
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError

from app.auth.claim import GuestClaimService
from app.auth.passwords import Passwords
from app.auth.repository import AuthRepository, Rotation
from app.auth.throttle import AuthThrottle
from app.auth.tokens import TokenCodec, new_refresh_token, token_hash
from app.core.config import Settings
from app.core.errors import InvalidCredentialsError, UnauthorizedError, ValidationAppError
from app.db.models import UserRow
from app.domain.passwords import missing_rules
from app.schemas.auth import (
    AuthSession,
    GuestClaimResult,
    LoginRequest,
    RegisterRequest,
    UserProfile,
)

log = structlog.get_logger(__name__)

REVOKED_RETENTION = timedelta(days=7)
_NOT_LOGGED = {"positions_conflicting"}  # what somebody holds


class AuthService:
    def __init__(
        self,
        repo: AuthRepository,
        *,
        passwords: Passwords,
        tokens: TokenCodec,
        throttle: AuthThrottle,
        claims: GuestClaimService,
        settings: Settings,
        clock: Callable[[], datetime],
    ) -> None:
        self._repo = repo
        self._passwords = passwords
        self._tokens = tokens
        self._throttle = throttle
        self._claims = claims
        self._refresh_lifetime = timedelta(days=settings.auth_refresh_token_days)
        self._grace = timedelta(seconds=settings.auth_refresh_grace_seconds)
        self._clock = clock

    def check_address(self, client: str) -> None:
        self._throttle.check_address(client)

    async def register(
        self, body: RegisterRequest, *, client: str, device_id: str | None
    ) -> AuthSession:
        password = body.password.get_secret_value()
        missing = missing_rules(password)
        if missing:
            raise ValidationAppError(
                "The password is too weak",
                details={"reason": "weak_password", "missing": [r.value for r in missing]},
            )
        self._throttle.check_registration(client)
        self._throttle.check_email(client, body.email)
        user = UserRow(
            id=uuid.uuid4().hex,
            email=body.email,
            password_hash=await self._passwords.hash(password),
            full_name=body.full_name,
            created_at=self._clock(),
            is_active=True,
        )
        await self._repo.add_user(user)
        self._throttle.succeeded(client, body.email)
        log.info("user_registered", user_id=user.id)
        return await self._open(user, device_id)

    async def login(self, body: LoginRequest, *, client: str, device_id: str | None) -> AuthSession:
        self._throttle.check_email(client, body.email)
        password = body.password.get_secret_value()
        user = await self._repo.user_by_email(body.email)
        matches = await self._passwords.matches(user.password_hash if user else None, password)
        if user is None or not matches or not user.is_active:
            log.info("login_failed")
            raise InvalidCredentialsError
        self._throttle.succeeded(client, body.email)
        if self._passwords.outdated(user.password_hash):
            await self._repo.set_password_hash(user.id, await self._passwords.hash(password))
        log.info("user_logged_in", user_id=user.id)
        return await self._open(user, device_id)

    async def refresh(self, refresh_token: SecretStr) -> AuthSession:
        now = self._clock()
        token, expires = new_refresh_token(), now + self._refresh_lifetime
        outcome, session_id, user = await self._repo.rotate(
            token_hash(refresh_token.get_secret_value()),
            token_hash(token),
            at=now,
            expires=expires,
            grace=self._grace,
        )
        if outcome is Rotation.REUSED:
            log.warning("refresh_token_reused", session_id=session_id)
        if outcome is not Rotation.ROTATED or user is None:
            raise UnauthorizedError("session_ended")
        return self._answer(user, session_id, token, expires)

    async def logout(self, refresh_token: SecretStr) -> None:
        await self._repo.revoke_by_token(
            token_hash(refresh_token.get_secret_value()), at=self._clock()
        )

    async def authenticate(self, access_token: str) -> UserRow:
        """The account behind an access token; signing out takes effect at once."""
        claims = self._tokens.read(access_token)
        user = await self._repo.active_user(claims.user_id, claims.session_id, at=self._clock())
        if user is None:
            raise UnauthorizedError("session_ended")
        return user

    async def claim_guest(self, user: UserRow, device_id: str) -> GuestClaimResult:
        result = await self._claims.claim(user.id, device_id)
        log.info("guest_data_claimed", user_id=user.id, **result.model_dump(exclude=_NOT_LOGGED))
        return result

    async def prune(self) -> None:
        now = self._clock()
        await self._repo.prune(now=now, revoked_before=now - REVOKED_RETENTION)

    async def _open(self, user: UserRow, device_id: str | None) -> AuthSession:
        now = self._clock()
        session_id, token = uuid.uuid4().hex, new_refresh_token()
        expires = now + self._refresh_lifetime
        await self._repo.open_session(
            session_id=session_id,
            user_id=user.id,
            token_hash=token_hash(token),
            at=now,
            expires=expires,
        )
        claim = None
        if device_id is not None:
            try:
                claim = await self.claim_guest(user, device_id)
            except SQLAlchemyError:  # rolled back; the client repeats it with /auth/claim-guest
                log.exception("guest_claim_failed", user_id=user.id)
        return self._answer(user, session_id, token, expires, claim)

    def _answer(
        self,
        user: UserRow,
        session_id: str,
        refresh_token: str,
        expires: datetime,
        claim: GuestClaimResult | None = None,
    ) -> AuthSession:
        return AuthSession(
            access_token=self._tokens.issue(user.id, session_id),
            expires_in=int(self._tokens.lifetime.total_seconds()),
            refresh_token=refresh_token,
            refresh_expires_at=expires,
            user=to_profile(user),
            guest_claim=claim,
        )


def to_profile(user: UserRow) -> UserProfile:
    return UserProfile(
        id=user.id, email=user.email, full_name=user.full_name, created_at=user.created_at
    )
