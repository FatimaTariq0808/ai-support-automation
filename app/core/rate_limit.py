"""Tiny in-memory rate limiter for the public ticket form.

Trade-off: state lives in this process only, so with several API instances each one
counts separately and limits reset on restart. Good enough for a single-instance demo;
in production use a shared store (Redis) or the API gateway / load balancer.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def limit_ticket_submissions(request: Request) -> None:
    limit = get_settings().ticket_submit_rate_per_minute
    client = request.client.host if request.client else "unknown"
    now = time.monotonic()
    with _lock:
        window = _hits[client]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= limit:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Too many tickets submitted, please wait a minute",
                headers={"Retry-After": "60"},
            )
        window.append(now)


def reset() -> None:
    """For tests."""
    with _lock:
        _hits.clear()
