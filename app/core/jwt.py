"""JWT access-token creation and verification utilities."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from jwt.exceptions import InvalidTokenError

from app.core.config import JWTSettings


# Only accept tokens signed with this algorithm.
ALGORITHM = "HS256"


def create_access_token(
    user_id: UUID,
    settings: JWTSettings,
) -> str:
    """Create a signed, expiring access token for a user."""

    now = datetime.now(timezone.utc)

    expires_at = now + timedelta(
        minutes=settings.jwt_access_token_expire_minutes
    )

    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": expires_at,
    }

    return jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=ALGORITHM,
    )


def decode_access_token(
    token: str,
    settings: JWTSettings,
) -> UUID:
    """Verify an access token and return its user's UUID."""

    payload = jwt.decode(
        token,
        settings.jwt_secret_key.get_secret_value(),
        algorithms=[ALGORITHM],
        options={
            "require": ["sub", "iat", "exp"],
        },
    )

    # Ensure the authenticated identity is a valid UUID.
    try:
        return UUID(payload["sub"])
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidTokenError(
            "Invalid token subject."
        ) from exc