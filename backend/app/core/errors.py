"""Application error hierarchy and the standard error envelope handlers."""

from enum import StrEnum
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_context import get_request_id
from app.core.security_headers import SECURITY_HEADERS
from app.schemas.common import ErrorBody, ErrorResponse

log = structlog.get_logger(__name__)


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    INVALID_SYMBOL = "INVALID_SYMBOL"
    MARKET_NOT_SUPPORTED = "MARKET_NOT_SUPPORTED"
    SYMBOL_NOT_FOUND = "SYMBOL_NOT_FOUND"
    NOT_FOUND = "NOT_FOUND"
    UNAUTHORIZED = "UNAUTHORIZED"  # missing, expired or revoked token
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    EMAIL_TAKEN = "EMAIL_TAKEN"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    RATE_LIMITED = "RATE_LIMITED"  # an upstream provider throttles us
    TOO_MANY_REQUESTS = "TOO_MANY_REQUESTS"  # this client exceeded our own limit
    LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
    INTERNAL = "INTERNAL"


class AppError(Exception):
    status_code: int = 500
    code: ErrorCode = ErrorCode.INTERNAL

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class ValidationAppError(AppError):
    status_code = 422
    code = ErrorCode.VALIDATION_ERROR


class InvalidSymbolError(AppError):
    status_code = 422
    code = ErrorCode.INVALID_SYMBOL


class MarketNotSupportedError(AppError):
    status_code = 422
    code = ErrorCode.MARKET_NOT_SUPPORTED


class SymbolNotFoundError(AppError):
    status_code = 404
    code = ErrorCode.SYMBOL_NOT_FOUND


class UnauthorizedError(AppError):
    status_code = 401
    code = ErrorCode.UNAUTHORIZED

    def __init__(self, reason: str) -> None:
        super().__init__("Authentication required", details={"reason": reason})


class InvalidCredentialsError(AppError):
    """The same answer for an unknown e-mail, a wrong password and a closed account."""

    status_code = 401
    code = ErrorCode.INVALID_CREDENTIALS

    def __init__(self) -> None:
        super().__init__("E-mail or password is wrong")


class EmailTakenError(AppError):
    status_code = 409
    code = ErrorCode.EMAIL_TAKEN

    def __init__(self) -> None:
        super().__init__("An account with this e-mail exists")


class ProviderUnavailableError(AppError):
    status_code = 503
    code = ErrorCode.PROVIDER_UNAVAILABLE


class RateLimitedError(AppError):
    status_code = 429
    code = ErrorCode.RATE_LIMITED


class TooManyRequestsError(AppError):
    status_code = 429
    code = ErrorCode.TOO_MANY_REQUESTS

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("Too many requests", details={"retry_after_seconds": retry_after_seconds})
        self.retry_after_seconds = retry_after_seconds


def error_response(
    status: int, code: str, message: str, details: dict[str, Any] | None = None
) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorBody(code=code, message=message, details=details, request_id=get_request_id())
    )
    return JSONResponse(status_code=status, content=body.model_dump(mode="json"))


def app_error_response(exc: AppError) -> JSONResponse:
    response = error_response(exc.status_code, exc.code, exc.message, exc.details)
    if isinstance(exc, TooManyRequestsError):
        response.headers["Retry-After"] = str(exc.retry_after_seconds)
    elif exc.status_code == 401:
        response.headers["WWW-Authenticate"] = "Bearer"
    return response


async def _app_error_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):  # pragma: no cover - registered only for AppError
        raise exc
    log.info("app_error", code=exc.code, message=exc.message, status=exc.status_code)
    return app_error_response(exc)


async def _validation_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # pragma: no cover
        raise exc
    errors = [
        {"loc": list(e.get("loc", ())), "msg": e.get("msg", ""), "type": e.get("type", "")}
        for e in exc.errors()
    ]
    return error_response(
        422, ErrorCode.VALIDATION_ERROR, "Request validation failed", {"errors": errors}
    )


async def _http_handler(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):  # pragma: no cover
        raise exc
    if exc.status_code == 404:
        code = ErrorCode.NOT_FOUND
    elif 400 <= exc.status_code < 500:
        code = ErrorCode.VALIDATION_ERROR
    else:
        code = ErrorCode.INTERNAL
    return error_response(exc.status_code, code, str(exc.detail))


async def _unhandled_handler(_: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled_error", exc_info=exc)
    response = error_response(500, ErrorCode.INTERNAL, "Internal server error")
    response.headers.update(SECURITY_HEADERS)  # this handler runs outside of the middleware
    return response


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(StarletteHTTPException, _http_handler)
    app.add_exception_handler(Exception, _unhandled_handler)
