"""Accounts, sessions and refresh tokens (tables users, auth_sessions, refresh_tokens)."""

from datetime import datetime, timedelta
from enum import Enum, auto

from sqlalchemy import CursorResult, delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import EmailTakenError
from app.db.models import AuthSessionRow, RefreshTokenRow, UserRow


class Rotation(Enum):
    ROTATED = auto()
    INVALID = auto()  # unknown, expired, signed out or closed account
    REUSED = auto()  # somebody used the token before: the session has been ended


class AuthRepository:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker

    # ── accounts ────────────────────────────────────────
    async def add_user(self, user: UserRow) -> None:
        try:
            async with self._sessionmaker() as session, session.begin():
                session.add(user)
        except IntegrityError:  # unique e-mail, also for two requests at once
            raise EmailTakenError from None

    async def user_by_email(self, email: str) -> UserRow | None:
        async with self._sessionmaker() as session:
            found: UserRow | None = await session.scalar(
                select(UserRow).where(UserRow.email == email)
            )
            return found

    async def set_password_hash(self, user_id: str, password_hash: str) -> None:
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                update(UserRow).where(UserRow.id == user_id).values(password_hash=password_hash)
            )

    # ── sessions ────────────────────────────────────────
    async def open_session(
        self, *, session_id: str, user_id: str, token_hash: str, at: datetime, expires: datetime
    ) -> None:
        async with self._sessionmaker() as session, session.begin():
            session.add(
                AuthSessionRow(id=session_id, user_id=user_id, created_at=at, expires_at=expires)
            )
            await session.flush()
            session.add(
                RefreshTokenRow(
                    token_hash=token_hash, session_id=session_id, created_at=at, expires_at=expires
                )
            )

    async def active_user(self, user_id: str, session_id: str, *, at: datetime) -> UserRow | None:
        """The account, if it is open and the session has not ended."""
        stmt = (
            select(UserRow)
            .join(AuthSessionRow, AuthSessionRow.user_id == UserRow.id)
            .where(
                UserRow.id == user_id,
                UserRow.is_active.is_(True),
                AuthSessionRow.id == session_id,
                AuthSessionRow.revoked_at.is_(None),
                AuthSessionRow.expires_at > at,
            )
        )
        async with self._sessionmaker() as session:
            found: UserRow | None = await session.scalar(stmt)
            return found

    async def rotate(
        self, old_hash: str, new_hash: str, *, at: datetime, expires: datetime, grace: timedelta
    ) -> tuple[Rotation, str, UserRow | None]:
        """Exchanges a refresh token for the next one of its session; also returns the session id
        and the account. A token that was used longer than `grace` ago ends the session: either
        its owner or a thief is holding an old copy."""
        token = RefreshTokenRow
        async with self._sessionmaker() as session, session.begin():
            # First statement, so that only one of two parallel requests finds the token unused.
            taken = await session.execute(
                update(token)
                .where(token.token_hash == old_hash, token.used_at.is_(None))
                .values(used_at=at)
            )
            first_use = isinstance(taken, CursorResult) and taken.rowcount == 1
            row = await session.get(RefreshTokenRow, old_hash)
            if row is None or row.expires_at <= at:
                return Rotation.INVALID, "", None
            auth = await session.get(AuthSessionRow, row.session_id)
            if auth is None or auth.revoked_at is not None or auth.expires_at <= at:
                return Rotation.INVALID, "", None
            user = await session.get(UserRow, auth.user_id)
            if user is None or not user.is_active:
                return Rotation.INVALID, "", None
            if not first_use and (row.used_at is None or at - row.used_at > grace):
                auth.revoked_at = at
                return Rotation.REUSED, auth.id, user
            auth.expires_at = expires
            session.add(
                RefreshTokenRow(
                    token_hash=new_hash, session_id=auth.id, created_at=at, expires_at=expires
                )
            )
            return Rotation.ROTATED, auth.id, user

    async def revoke_by_token(self, token_hash: str, *, at: datetime) -> None:
        """Ends the session a refresh token belongs to (idempotent)."""
        session_id = (
            select(RefreshTokenRow.session_id)
            .where(RefreshTokenRow.token_hash == token_hash)
            .scalar_subquery()
        )
        async with self._sessionmaker() as session, session.begin():
            await session.execute(
                update(AuthSessionRow)
                .where(AuthSessionRow.id == session_id, AuthSessionRow.revoked_at.is_(None))
                .values(revoked_at=at)
                .execution_options(synchronize_session=False)
            )

    async def prune(self, *, now: datetime, revoked_before: datetime) -> None:
        ended = or_(AuthSessionRow.expires_at <= now, AuthSessionRow.revoked_at < revoked_before)
        stale = select(AuthSessionRow.id).where(ended)
        tokens = or_(RefreshTokenRow.expires_at <= now, RefreshTokenRow.session_id.in_(stale))
        async with self._sessionmaker() as session, session.begin():
            for stmt in (
                delete(RefreshTokenRow).where(tokens),
                delete(AuthSessionRow).where(ended),
            ):
                await session.execute(stmt.execution_options(synchronize_session=False))
