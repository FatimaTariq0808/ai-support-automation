"""Browser protections added to every response."""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response

from app.core.config import get_settings

# Only our own files may load or run, so injected markup can't fetch or execute scripts.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)
# Swagger UI loads its assets from a CDN. It is switched off in production (see main.py).
_DOCS_PATHS = ("/docs", "/redoc")


async def security_headers_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    path = request.url.path
    if not path.startswith(_DOCS_PATHS):
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    if not path.startswith("/ui"):
        response.headers["Cache-Control"] = "no-store"  # customer data must not be cached
    if get_settings().is_production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response
