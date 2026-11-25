"""Standard security headers on every response."""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response

CSP = "Content-Security-Policy"
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=()",
    CSP: "default-src 'none'; frame-ancestors 'none'",
}
HSTS = "max-age=31536000"
AUTH_PREFIX = "/api/v1/auth/"
# The interactive documentation loads scripts and styles (development only; Caddy hides it).
DOCS_PREFIXES = ("/docs", "/redoc")


def security_headers_middleware(
    *, hsts: bool
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    async def middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        path = request.url.path
        for name, value in SECURITY_HEADERS.items():
            if name != CSP or not path.startswith(DOCS_PREFIXES):
                response.headers[name] = value
        if hsts:
            response.headers["Strict-Transport-Security"] = HSTS
        if path.startswith(AUTH_PREFIX) or "authorization" in request.headers:
            response.headers["Cache-Control"] = "no-store"
        return response

    return middleware
