"""Sign-in for support staff."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import DbSession
from app.core.auth import CurrentUser, authenticate, create_access_token
from app.core.rate_limit import limit_login_attempts
from app.schemas.auth import Token, UserRead

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/token", response_model=Token, dependencies=[Depends(limit_login_attempts)])
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession) -> Token:
    """Exchange username + password for a token (also powers Swagger's Authorize button)."""
    user = authenticate(db, form.username, form.password)
    if user is None:
        # Same message for unknown user and wrong password: don't reveal which one it was.
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Wrong username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token, expires_in = create_access_token(user)
    return Token(access_token=token, expires_in=expires_in)


@router.get("/me", response_model=UserRead)
def me(user: CurrentUser) -> UserRead:
    return UserRead.model_validate(user)
