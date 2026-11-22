"""Structured-output LLM client (Anthropic Messages API) behind a small Protocol.

Services depend on `StructuredLLM`, never on the SDK, so tests inject a fake and the app runs
without a key (`build_llm` returns None -> callers use their deterministic fallback).

Every call: frozen system prompt with `cache_control` (prompt caching; the prompt files are
> 512 tokens, the minimum cacheable prefix on Haiku/Sonnet 5.5), dynamic data only in the user
turn, Pydantic-validated output via `messages.parse`.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

import anthropic
import structlog
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode

log = structlog.get_logger(__name__)

Effort = Literal["low", "medium", "high"]
# Server-side refusal fallback (routes by refusal category); not available for Haiku.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(AppError):
    status_code = 503
    code = ErrorCode.LLM_UNAVAILABLE

    def __init__(
        self,
        message: str,
        *,
        reason: Literal["unavailable", "refusal", "invalid_output", "auth"] = "unavailable",
    ) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class LLMResult[T: BaseModel]:
    value: T
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


class StructuredLLM(Protocol):
    async def parse[T: BaseModel](
        self,
        *,
        model: str,
        system: str,
        user: str,
        output: type[T],
        max_tokens: int,
        effort: Effort = "low",
        refusal_fallback: bool = False,
    ) -> LLMResult[T]: ...

    async def aclose(self) -> None: ...


class AnthropicLLM:
    def __init__(self, api_key: str, *, timeout_seconds: float, max_retries: int) -> None:
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key, timeout=timeout_seconds, max_retries=max_retries
        )

    async def parse[T: BaseModel](
        self,
        *,
        model: str,
        system: str,
        user: str,
        output: type[T],
        max_tokens: int,
        effort: Effort = "low",
        refusal_fallback: bool = False,
    ) -> LLMResult[T]:
        extra: dict[str, object] = {}
        if refusal_fallback:
            extra = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        try:
            response = await self._client.beta.messages.parse(
                model=model,
                max_tokens=max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": effort},
                output_format=output,
                **extra,  # type: ignore[arg-type]
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
            raise LLMError(f"LLM credentials rejected: {exc.message}", reason="auth") from None
        except anthropic.RateLimitError:
            raise LLMError("LLM rate limited") from None
        except anthropic.BadRequestError as exc:
            raise LLMError(f"LLM bad request: {exc.message}", reason="invalid_output") from None
        except anthropic.APIStatusError as exc:
            raise LLMError(f"LLM error {exc.status_code}") from None
        except anthropic.APIConnectionError:  # includes timeouts
            raise LLMError("LLM unreachable") from None
        except ValidationError as exc:
            raise LLMError(
                f"LLM output failed validation: {exc.error_count()} errors",
                reason="invalid_output",
            ) from None

        usage = response.usage
        log.info(
            "llm_call",
            model=response.model,
            stop_reason=response.stop_reason,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read=usage.cache_read_input_tokens or 0,
            cache_write=usage.cache_creation_input_tokens or 0,
        )
        if response.stop_reason == "refusal":
            raise LLMError("LLM declined the request", reason="refusal")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            raise LLMError("LLM output incomplete", reason="invalid_output")
        return LLMResult(
            value=response.parsed_output,
            model=response.model,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_input_tokens or 0,
            cache_write_tokens=usage.cache_creation_input_tokens or 0,
        )

    async def aclose(self) -> None:
        await self._client.close()


def build_llm(settings: Settings) -> StructuredLLM | None:
    """None when ANTHROPIC_API_KEY is unset: sentiment pauses, analysis uses fallback mode."""
    key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else ""
    if not key.strip():
        return None
    return AnthropicLLM(
        key, timeout_seconds=settings.llm_timeout_seconds, max_retries=settings.llm_max_retries
    )
