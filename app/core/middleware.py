"""Request ID + access-log middleware."""

import logging
import re
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi import status as http_status
from fastapi.responses import JSONResponse

from app.core.logging import request_id_var

logger = logging.getLogger("app.request")

# Accept a caller-supplied ID (e.g. from n8n or a load balancer) only if it looks sane.
_VALID_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


async def request_context_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    incoming = request.headers.get("x-request-id", "")
    request_id = incoming if _VALID_ID.match(incoming) else uuid.uuid4().hex
    token = request_id_var.set(request_id)
    started = time.perf_counter()
    status = 500
    try:
        try:
            response = await call_next(request)
        except Exception:
            # Last line of defence: log the full error with the request ID, return a
            # generic message (no internals or stack traces) that support can trace.
            logger.exception("unhandled_error")
            response = JSONResponse(
                status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={"detail": "Internal server error", "request_id": request_id},
            )
        status = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        if not request.url.path.startswith("/ui"):  # don't log every static file
            logger.info(
                "request",
                extra={
                    "method": request.method,
                    "path": request.url.path,  # path only: query strings may hold data
                    "status": status,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
        request_id_var.reset(token)
