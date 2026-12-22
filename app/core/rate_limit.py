"""Tiny in-memory rate limiter (public ticket form, login attempts).

Trade-off: state lives in this process only, so with several API instances each one
counts separately and limits reset on restart. Good enough for a single instance;
with more instances use a shared store (Redis) or the API gateway / load balancer.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

WINDOW_SECONDS = 60
_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def _check(bucket: str, request: Request, limit: int, message: str) -> None:
    client = request.client.host if request.client else "unknown"
    key = f"{bucket}:{client}"
    now = time.monotonic()
    with _lock:
        window = _hits[key]
        while window and now - window[0] > WINDOW_SECONDS:
            window.popleft()
        if len(window) >= limit:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS, message, headers={"Retry-After": str(WINDOW_SECONDS)}
            )
        window.append(now)


def limit_ticket_submissions(request: Request) -> None:
    _check("tickets", request, get_settings().ticket_submit_rate_per_minute,
           "Too many tickets submitted, please wait a minute")


def limit_login_attempts(request: Request) -> None:
    """Slows down password guessing: a few tries per minute per client."""
    _check("login", request, get_settings().login_attempts_per_minute,
           "Too many login attempts, please wait a minute")


def reset() -> None:
    """For tests."""
    with _lock:
        _hits.clear()
