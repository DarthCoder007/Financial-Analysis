"""OpenAPI documentation of the error envelope for data endpoints."""

from typing import Any

from app.schemas.common import ErrorResponse

DATA_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse, "description": "UNAUTHORIZED (invalid bearer token)"},
    404: {"model": ErrorResponse, "description": "SYMBOL_NOT_FOUND"},
    422: {
        "model": ErrorResponse,
        "description": "VALIDATION_ERROR | INVALID_SYMBOL | MARKET_NOT_SUPPORTED",
    },
    429: {"model": ErrorResponse, "description": "RATE_LIMITED | TOO_MANY_REQUESTS"},
    503: {"model": ErrorResponse, "description": "PROVIDER_UNAVAILABLE"},
}
