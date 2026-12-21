"""Authentication endpoints for ClarityAI."""

import secrets

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.core.config import JWTSettings
from app.core.jwt import create_access_token
from app.core.security import (
    hash_password,
    password_hasher,
    verify_password,
)
from app.db.session import get_db
from app.models import User
from app.schemas import (
    TokenResponse,
    UserLogin,
    UserRegister,
    UserResponse,
)

from app.api.rate_limit import (
    limit_login,
    limit_registration,
)

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)


# Load the JWT configuration once during application startup.
jwt_settings = JWTSettings()


# Use a random dummy hash when the account does not exist.
DUMMY_HASH = password_hasher.hash(
    secrets.token_urlsafe(32)
)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_registration)],
    responses={
        429: {"description": "Registration rate limit exceeded"},
    },
)
async def register_user(
    user_data: UserRegister,
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    """Register a new ClarityAI user."""

    # Hash the password before storing it.
    hashed_password = await hash_password(
        user_data.password.get_secret_value()
    )

    # Let PostgreSQL enforce email uniqueness atomically.
    statement = (
        insert(User)
        .values(
            full_name=user_data.full_name,
            email=user_data.email,
            password_hash=hashed_password,
        )
        .on_conflict_do_nothing(
            index_elements=[User.email]
        )
        .returning(User)
    )

    result = await db.execute(statement)

    new_user = result.scalar_one_or_none()

    # A duplicate email produces no inserted row.
    if new_user is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    # Validate the response before committing the transaction.
    response = UserResponse.model_validate(new_user)

    await db.commit()

    return response


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(limit_login)],
    responses={
        429: {"description": "Login rate limit exceeded"},
    },
)

async def login_user(
    user_data: UserLogin,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Authenticate a registered user and issue an access token."""

    # Retrieve the account using the normalized email address.
    statement = select(User).where(
        User.email == user_data.email
    )

    user = await db.scalar(statement)

    # Perform password verification even for unknown accounts.
    stored_hash = (
        user.password_hash
        if user is not None
        else DUMMY_HASH
    )

    password_valid = await verify_password(
        user_data.password.get_secret_value(),
        stored_hash,
    )

    # Keep authentication failures consistent.
    if user is None or not password_valid or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Generate an access token using the verified database identity.
    access_token = create_access_token(
        user_id=user.id,
        settings=jwt_settings,
    )

    # Prevent the token response from being cached.
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in=(
            jwt_settings.jwt_access_token_expire_minutes * 60
        ),
    )


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
)
async def read_current_user(
    current_user: User = Depends(get_current_user),
) -> UserResponse:
    """Return the authenticated user's public account information."""

    return UserResponse.model_validate(current_user)