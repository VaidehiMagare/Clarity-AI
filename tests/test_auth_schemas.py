"""Tests for authentication request and response schemas."""

import secrets
import uuid
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.models import User
from app.schemas import UserLogin, UserRegister, UserResponse


def test_valid_registration():
    """Accept valid registration information."""

    password = secrets.token_urlsafe(24)

    user = UserRegister(
        full_name="Vaidehi Magare",
        email="vaidehi@example.com",
        password=password,
    )

    assert user.full_name == "Vaidehi Magare"
    assert user.email == "vaidehi@example.com"
    assert user.password.get_secret_value() == password


def test_email_normalization():
    """Normalize email addresses during registration and login."""

    password = secrets.token_urlsafe(24)

    registration = UserRegister(
        full_name="Test User",
        email="TEST@EXAMPLE.COM",
        password=password,
    )

    login = UserLogin(
        email="TEST@EXAMPLE.COM",
        password=password,
    )

    assert registration.email == "test@example.com"
    assert login.email == "test@example.com"


def test_full_name_whitespace():
    """Remove unnecessary whitespace from full names."""

    user = UserRegister(
        full_name="   Vaidehi Magare   ",
        email="vaidehi@example.com",
        password=secrets.token_urlsafe(24),
    )

    assert user.full_name == "Vaidehi Magare"


def test_blank_full_name_rejected():
    """Reject names containing only whitespace."""

    with pytest.raises(ValidationError):
        UserRegister(
            full_name="     ",
            email="test@example.com",
            password=secrets.token_urlsafe(24),
        )


def test_invalid_email_rejected():
    """Reject malformed email addresses."""

    with pytest.raises(ValidationError):
        UserRegister(
            full_name="Test User",
            email="invalid-email",
            password=secrets.token_urlsafe(24),
        )


def test_short_password_rejected():
    """Reject registration passwords below the minimum length."""

    with pytest.raises(ValidationError):
        UserRegister(
            full_name="Test User",
            email="test@example.com",
            password=secrets.token_hex(4),
        )


def test_long_password_rejected():
    """Reject passwords exceeding the maximum length."""

    with pytest.raises(ValidationError):
        UserRegister(
            full_name="Test User",
            email="test@example.com",
            password=secrets.token_hex(65),
        )


def test_unexpected_fields_rejected():
    """Prevent clients from supplying account status."""

    with pytest.raises(ValidationError):
        UserRegister(
            full_name="Test User",
            email="test@example.com",
            password=secrets.token_urlsafe(24),
            is_active=True,
        )


def test_password_masked():
    """Ensure normal schema display does not reveal the password."""

    password = secrets.token_urlsafe(24)

    user = UserLogin(
        email="test@example.com",
        password=password,
    )

    assert password not in repr(user)
    assert password not in user.model_dump_json()


def test_response_excludes_sensitive_fields():
    """Ensure user responses exclude password-related fields."""

    now = datetime.now(timezone.utc)

    # Create an in-memory ORM object without database insertion.
    user = User(
        id=uuid.uuid4(),
        full_name="Test User",
        email="test@example.com",
        password_hash=secrets.token_urlsafe(48),
        is_active=True,
        created_at=now,
        updated_at=now,
    )

    response = UserResponse.model_validate(user)
    data = response.model_dump()

    assert data["id"] == user.id
    assert data["email"] == user.email
    assert "password" not in data
    assert "password_hash" not in data