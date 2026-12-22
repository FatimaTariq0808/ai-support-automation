"""Staff authentication: Argon2 password hashes + short-lived signed tokens (JWT).

Flow: the console sends username + password to /auth/token once, gets a signed token
back and sends it as `Authorization: Bearer <token>` on every request. The server checks
the signature and expiry on each call, so it doesn't need to keep sessions in memory.
"""

import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.user import User

logger = logging.getLogger(__name__)

ALGORITHM = "HS256"
password_hasher = PasswordHash.recommended()  # Argon2id with safe defaults
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")

# Verifying against a dummy hash when the user doesn't exist makes "unknown user" and
# "wrong password" take the same time, so usernames can't be discovered by timing.
_DUMMY_HASH = password_hasher.hash(secrets.token_urlsafe(16))


@lru_cache
def _signing_key() -> str:
    configured = get_settings().jwt_secret
    if configured is not None and configured.get_secret_value():
        return configured.get_secret_value()
    # Development only (production refuses to start without JWT_SECRET, see config):
    # a random key per process, so logins simply expire when the server restarts.
    logger.warning("jwt_secret_not_set_using_random_key")
    return secrets.token_urlsafe(48)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def authenticate(session: Session, username: str, password: str) -> User | None:
    user = session.query(User).filter(User.username == username.strip().lower()).one_or_none()
    if user is None:
        password_hasher.verify(password, _DUMMY_HASH)
        return None
    if not password_hasher.verify(password, user.password_hash) or not user.is_active:
        return None
    return user


def create_access_token(user: User) -> tuple[str, int]:
    minutes = get_settings().access_token_minutes
    now = datetime.now(UTC)
    claims = {
        "sub": str(user.id),
        "role": user.role,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    return jwt.encode(claims, _signing_key(), algorithm=ALGORITHM), minutes * 60


_UNAUTHORIZED = HTTPException(
    status.HTTP_401_UNAUTHORIZED,
    "Not signed in or session expired",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)], db: Annotated[Session, Depends(get_db)]
) -> User:
    try:
        # algorithms=[...] is essential: never let the token choose how it is checked.
        claims = jwt.decode(token, _signing_key(), algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
        user_id = uuid.UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        raise _UNAUTHORIZED from None
    user = db.get(User, user_id)
    # Looked up on every request, so deactivating someone takes effect immediately.
    if user is None or not user.is_active:
        raise _UNAUTHORIZED
    return user


def require_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admins only")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
AdminUser = Annotated[User, Depends(require_admin)]
