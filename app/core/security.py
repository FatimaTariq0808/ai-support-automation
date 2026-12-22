"""Service-to-service authentication for trusted integrations such as n8n.

A shared API key is enough for one trusted caller on a private network. User logins and
roles for agents come in Phase 8.
"""

import secrets
from typing import Annotated

from fastapi import Header, HTTPException, status

from app.core.config import get_settings


def require_integration_key(
    x_api_key: Annotated[str | None, Header(description="Integration API key")] = None,
) -> None:
    expected = get_settings().integration_api_key
    if expected is None or not expected.get_secret_value():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Integrations are not configured")
    # compare_digest takes the same time whether the first or last character is wrong,
    # so an attacker can't guess the key one character at a time by measuring response times.
    if x_api_key is None or not secrets.compare_digest(x_api_key, expected.get_secret_value()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing API key")
