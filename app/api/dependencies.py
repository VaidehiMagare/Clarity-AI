"""Reusable authentication dependencies for protected endpoints."""

from fastapi import Depends, HTTPException, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)
from jwt.exceptions import InvalidTokenError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import JWTSettings
from app.core.jwt import decode_access_token
from app.db.session import get_db
from app.models import User


# Extract Bearer credentials from the Authorization header.
bearer_scheme = HTTPBearer(auto_error=False)

jwt_settings = JWTSettings()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer_scheme
    ),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Return the active user associated with a verified JWT."""

    authentication_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    # Reject requests without Bearer credentials.
    if credentials is None:
        raise authentication_error

    try:
        # Verify the signature, expiration and user identity.
        user_id = decode_access_token(
            credentials.credentials,
            jwt_settings,
        )

    except InvalidTokenError:
        raise authentication_error from None

    # Retrieve the latest account information from PostgreSQL.
    user = await db.get(User, user_id)

    # Reject deleted or deactivated accounts.
    if user is None or not user.is_active:
        raise authentication_error

    return user