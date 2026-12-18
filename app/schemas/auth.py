"""Pydantic schemas for user registration, login and responses."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    field_validator,
)


class AuthRequest(BaseModel):
    """Shared validation rules for authentication requests."""

    # Reject unexpected fields supplied by the client.
    model_config = ConfigDict(extra="forbid")

    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        """Use consistent email casing for registration and login."""

        return value.lower()


class UserRegister(AuthRequest):
    """Validate information submitted during registration."""

    full_name: str = Field(
        min_length=1,
        max_length=100,
    )

    password: SecretStr = Field(
        min_length=15,
        max_length=128,
    )

    @field_validator("full_name", mode="before")
    @classmethod
    def clean_full_name(cls, value: object) -> object:
        """Remove surrounding whitespace before length validation."""

        if isinstance(value, str):
            return value.strip()

        return value


class UserLogin(AuthRequest):
    """Validate credentials submitted during login."""

    password: SecretStr = Field(
        min_length=1,
        max_length=128,
    )


class UserResponse(BaseModel):
    """Public representation of a registered user."""

    # Allow validation directly from SQLAlchemy model objects.
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str
    email: EmailStr
    is_active: bool
    created_at: datetime
    updated_at: datetime


class TokenResponse(BaseModel):
    """Successful login response containing a JWT access token."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(gt=0)