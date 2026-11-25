"""Password policy, hashing, tokens, throttling and owner keys."""

import re
from datetime import timedelta

import jwt
import pytest
from pydantic import ValidationError

from app.auth.passwords import Passwords
from app.auth.throttle import AuthThrottle
from app.auth.tokens import AUDIENCE, ISSUER, TokenCodec, new_refresh_token, token_hash
from app.core.config import AppEnv
from app.core.errors import TooManyRequestsError, UnauthorizedError
from app.domain.owners import user_of, user_owner
from app.domain.passwords import PasswordRule, missing_rules, normalize
from app.schemas.auth import LoginRequest, RegisterRequest
from tests.conftest import test_settings
from tests.integration.conftest import MutableClock

SECRET = "unit-test-secret-" + "x" * 32
R = PasswordRule


@pytest.mark.parametrize(
    ("password", "missing"),
    [
        ("Guclu1!x", []),
        ("Şifre123!", []),
        ("İstanbul.34", []),
        ("Pass word1", [R.SPECIAL]),  # a space is not a special character
        ("Parola12₺", []),
        ("Kısa1!", [R.MIN_LENGTH]),
        ("kucukharf1!", [R.UPPERCASE]),
        ("BUYUKHARF1!", [R.LOWERCASE]),
        ("Rakamsiz!", [R.DIGIT]),
        ("Rakam\u0661\u0662!", [R.DIGIT]),  # only 0-9 count, as in the app
        ("Ozelsiz12", [R.SPECIAL]),
        ("Kontrol1\x00\x07", [R.SPECIAL]),
        ("", list(R)),
        ("12345678", [R.UPPERCASE, R.LOWERCASE, R.SPECIAL]),
    ],
)
def test_password_policy(password: str, missing: list[PasswordRule]) -> None:
    assert missing_rules(password) == missing


def test_length_counts_characters_after_normalization() -> None:
    decomposed = "Şifre1!"  # "Ş" typed as two code points: seven characters
    assert len(decomposed) == 8
    assert normalize(decomposed) == "Şifre1!"
    assert missing_rules(decomposed) == [R.MIN_LENGTH]


async def test_hashes_are_argon2id_and_salted() -> None:
    passwords = Passwords(memory_kib=1024)
    first, second = await passwords.hash("Şifre123!"), await passwords.hash("Şifre123!")
    assert first.startswith("$argon2id$")
    assert first != second
    assert "ifre123" not in first
    assert await passwords.matches(first, "Şifre123!")
    assert await passwords.matches(first, "Şifre123!")  # another keyboard
    assert not await passwords.matches(first, "şifre123!")
    assert not await passwords.matches(None, "decoy")  # an unknown account never matches
    assert not await passwords.matches("broken", "Şifre123!")
    assert not passwords.outdated(first)
    assert Passwords(memory_kib=2048).outdated(first)


def _codec(clock: MutableClock, secret: str | None = SECRET) -> TokenCodec:
    return TokenCodec(test_settings(auth_jwt_secret=secret), clock=clock)


def _reason(codec: TokenCodec, token: str) -> str:
    with pytest.raises(UnauthorizedError) as caught:
        codec.read(token)
    assert caught.value.details is not None
    return str(caught.value.details["reason"])


def test_access_token_expires() -> None:
    clock = MutableClock()
    codec = _codec(clock)
    token = codec.issue("u1", "s1")
    claims = codec.read(token)
    assert (claims.user_id, claims.session_id) == ("u1", "s1")
    clock.advance(minutes=14, seconds=59)
    codec.read(token)
    clock.advance(seconds=1)
    assert _reason(codec, token) == "token_expired"


def test_forged_tokens_are_refused() -> None:
    clock = MutableClock()
    codec = _codec(clock)
    good = {
        "sub": "u1",
        "sid": "s1",
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": int(clock.now.timestamp()),
        "exp": int((clock.now + timedelta(minutes=5)).timestamp()),
    }
    codec.read(jwt.encode(good, SECRET, algorithm="HS256"))
    bad = [
        jwt.encode(good, "another-secret-" + "y" * 32, algorithm="HS256"),
        jwt.encode(good, None, algorithm="none"),
        jwt.encode(good, SECRET + "z" * 32, algorithm="HS512"),
        jwt.encode(good | {"aud": "other"}, SECRET, algorithm="HS256"),
        jwt.encode(good | {"iss": "other"}, SECRET, algorithm="HS256"),
        jwt.encode(good | {"sid": 7}, SECRET, algorithm="HS256"),
        jwt.encode({k: v for k, v in good.items() if k != "exp"}, SECRET, algorithm="HS256"),
        "not-a-token",
        "",
    ]
    assert {_reason(codec, token) for token in bad} == {"invalid_token"}


def test_missing_secret_is_replaced_per_process() -> None:
    clock = MutableClock()
    first, second = _codec(clock, None), _codec(clock, " ")
    assert _reason(second, first.issue("u1", "s1")) == "invalid_token"
    TokenCodec(test_settings(app_env=AppEnv.PRODUCTION), clock=clock)  # guests still work


def test_short_secret_is_refused() -> None:
    with pytest.raises(ValidationError):
        test_settings(auth_jwt_secret="short")


def test_refresh_tokens_are_random_and_stored_hashed() -> None:
    tokens = {new_refresh_token() for _ in range(50)}
    assert len(tokens) == 50
    assert all(len(t) >= 43 for t in tokens)
    assert re.fullmatch(r"[0-9a-f]{64}", token_hash(tokens.pop()))


class _Time:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def _allowed(throttle: AuthThrottle, client: str, email: str) -> bool:
    try:
        throttle.check_email(client, email)
    except TooManyRequestsError:
        return False
    return True


def test_attempts_per_email_and_address() -> None:
    time = _Time()
    throttle = AuthThrottle(test_settings(auth_rate_limit_email_attempts=3), now=time)
    assert [_allowed(throttle, "a", "x@y.z") for _ in range(4)] == [True, True, True, False]
    assert _allowed(throttle, "a", "other@y.z")
    assert _allowed(throttle, "b", "x@y.z")  # the owner elsewhere is not locked out
    time.now += 5 * 60  # a third of the window
    assert [_allowed(throttle, "a", "x@y.z") for _ in range(2)] == [True, False]


def test_many_addresses_cannot_guess_together() -> None:
    throttle = AuthThrottle(test_settings(auth_rate_limit_email_attempts=2), now=_Time())
    assert [_allowed(throttle, f"c{i}", "x@y.z") for i in range(11)] == [True] * 10 + [False]


def test_successful_attempts_do_not_count() -> None:
    throttle = AuthThrottle(test_settings(auth_rate_limit_email_attempts=2), now=_Time())
    for _ in range(20):
        assert _allowed(throttle, "a", "x@y.z")
        throttle.succeeded("a", "x@y.z")


def test_owner_keys() -> None:
    key = user_owner("abc")
    assert user_of(key) == "abc"
    assert user_of("device-0001") is None
    assert not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", key)  # never a valid X-Device-Id


def test_request_schemas_normalize_and_hide() -> None:
    body = RegisterRequest.model_validate(
        {"email": " Ayse.Yilmaz@Example.COM ", "password": "Şifre123!", "full_name": "  Ayşe  Y. "}
    )
    assert body.email == "ayse.yilmaz@example.com"
    assert body.full_name == "Ayşe Y."
    assert "Şifre123!" not in repr(body)
    assert "Şifre123!" not in body.model_dump_json()
    for bad in (
        {"email": "no-at", "password": "x"},
        {"email": "a@example.com", "password": ""},
        {"email": "a@example.com", "password": "x" * 129},
        {"email": "a" * 260 + "@example.com", "password": "x"},
        {"email": "a@example.com", "password": "x", "is_active": True},
    ):
        with pytest.raises(ValidationError):
            LoginRequest.model_validate(bad)
    with pytest.raises(ValidationError):
        RegisterRequest.model_validate(
            {"email": "a@example.com", "password": "x", "full_name": "a\nb"}
        )
