"""Language of the texts the server writes for the current request (Turkish or English).

The app sends ``Accept-Language: tr`` or ``en`` with every request; a middleware stores the
language in a context variable, so deterministic texts (disclaimers, trend sentences, the
invalidation sentence) and the prompts follow it without threading a parameter through every call.
Anything that is not clearly English stays Turkish: Turkish is the app's first language and what
older clients, background jobs and tests expect.
"""

import functools
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from enum import StrEnum

from fastapi import Request, Response


class Lang(StrEnum):
    TR = "tr"
    EN = "en"


_lang: ContextVar[Lang] = ContextVar("lang", default=Lang.TR)


def current_lang() -> Lang:
    return _lang.get()


def parse_accept_language(header: str | None) -> Lang:
    """The first language of the header that the server writes; Turkish when there is none."""
    if not header:
        return Lang.TR
    for part in header.split(","):
        tag = part.split(";")[0].strip().lower()
        if tag.startswith("tr"):
            return Lang.TR
        if tag.startswith("en"):
            return Lang.EN
    return Lang.TR


@contextmanager
def use_lang(lang: Lang) -> Iterator[None]:
    """Runs a block in a language (background work and tests)."""
    token = _lang.set(lang)
    try:
        yield
    finally:
        _lang.reset(token)


def turkish[**P, R](fn: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """Runs a job that writes stored, shared text (radar, morning digest, macro agenda) in
    Turkish, also when a request in English happens to trigger it."""

    @functools.wraps(fn)
    async def run(*args: P.args, **kwargs: P.kwargs) -> R:
        with use_lang(Lang.TR):
            return await fn(*args, **kwargs)

    return run


def pick(tr: str, en: str) -> str:
    """The text in the current language."""
    return en if _lang.get() is Lang.EN else tr


@dataclass(frozen=True, slots=True)
class Localized:
    """A text in both languages: what a cache keeps, so one load serves every reader."""

    tr: str
    en: str

    def get(self) -> str:
        """The text in the language of the current request."""
        return pick(self.tr, self.en)


def both(build: Callable[[], str]) -> Localized:
    """Builds a text once per language (the builder reads the language with ``pick``)."""
    with use_lang(Lang.TR):
        tr = build()
    with use_lang(Lang.EN):
        en = build()
    return Localized(tr, en)


async def language_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    _lang.set(parse_accept_language(request.headers.get("accept-language")))
    response = await call_next(request)
    response.headers["Content-Language"] = _lang.get().value
    vary = response.headers.get("Vary")
    if not vary or "accept-language" not in vary.lower():
        response.headers["Vary"] = f"{vary}, Accept-Language" if vary else "Accept-Language"
    return response
