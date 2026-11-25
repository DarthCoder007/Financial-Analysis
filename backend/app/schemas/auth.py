from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, EmailStr, Field, SecretStr

from app.domain.passwords import MAX_LENGTH
from app.schemas.common import StrictModel


def _normalize_email(value: str) -> str:
    return value.strip().lower()


def _clean_name(value: str | None) -> str | None:
    if value is None:
        return None
    if not value.isprintable():
        raise ValueError("control characters are not allowed")
    return " ".join(value.split()) or None


Email = Annotated[
    EmailStr,
    Field(max_length=254, examples=["ad@example.com"]),
    AfterValidator(_normalize_email),
]


class RegisterRequest(StrictModel):
    email: Email
    # SecretStr: the value never appears in a log line, a traceback or an error message.
    password: SecretStr = Field(
        min_length=1,
        max_length=MAX_LENGTH,
        description=(
            "At least 8 characters with an upper-case and a lower-case letter, a digit and a "
            "special character. 422 with `details.reason = weak_password` and "
            "`details.missing` otherwise."
        ),
    )
    full_name: Annotated[str | None, AfterValidator(_clean_name)] = Field(
        default=None, max_length=100
    )


class LoginRequest(StrictModel):
    email: Email
    password: SecretStr = Field(min_length=1, max_length=MAX_LENGTH)


class RefreshTokenRequest(StrictModel):
    refresh_token: SecretStr = Field(min_length=1, max_length=256)


class UserProfile(StrictModel):
    id: str
    email: str
    full_name: str | None
    created_at: datetime


class GuestClaimResult(StrictModel):
    """Guest data of a device that moved to the account. Nothing is ever listed twice."""

    watchlist_added: int
    watchlist_kept: int = Field(description="Were on the account's watchlist already.")
    positions_added: int
    positions_kept: int = Field(description="The account had the same position already.")
    positions_conflicting: list[str] = Field(
        description=(
            "Symbols the account holds with another quantity or cost. The account's position "
            "stays; the guest's and its log stay on the device, where they are visible after "
            "signing out."
        )
    )
    transactions_added: int
    transactions_kept: int = Field(description="Were in the account's log already.")
    price_alerts_added: int
    price_alerts_kept: int = Field(description="The account was waiting for the same already.")


class AuthSession(StrictModel):
    access_token: str = Field(description="JWT for `Authorization: Bearer`.")
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - not a secret
    expires_in: int = Field(description="Lifetime of the access token in seconds.")
    refresh_token: str = Field(
        description="Single use: every /auth/refresh answers with the next one."
    )
    refresh_expires_at: datetime
    user: UserProfile
    guest_claim: GuestClaimResult | None = Field(
        default=None,
        description=(
            "Merge of the device's guest data (register and login with X-Device-Id); null when "
            "there was no device id or the merge has to be repeated with /auth/claim-guest."
        ),
    )
