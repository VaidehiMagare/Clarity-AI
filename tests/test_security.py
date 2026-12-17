"""Tests for ClarityAI password hashing and verification."""

import asyncio
import secrets

from app.core.security import hash_password, verify_password


def test_password_is_hashed():
    """Ensure the original password is not stored directly."""

    password = secrets.token_urlsafe(32)

    hashed = asyncio.run(hash_password(password))

    assert isinstance(hashed, str)
    assert hashed != password
    assert len(hashed) <= 255


def test_argon2id_algorithm():
    """Verify that the configured hashing algorithm is Argon2id."""

    password = secrets.token_urlsafe(32)

    hashed = asyncio.run(hash_password(password))

    assert hashed.startswith("$argon2id$")


def test_correct_password():
    """Ensure the correct password passes verification."""

    password = secrets.token_urlsafe(32)

    hashed = asyncio.run(hash_password(password))

    result = asyncio.run(
        verify_password(password, hashed)
    )

    assert result is True


def test_incorrect_password():
    """Ensure an incorrect password fails verification."""

    password = secrets.token_urlsafe(32)
    incorrect_password = secrets.token_urlsafe(32)

    hashed = asyncio.run(hash_password(password))

    result = asyncio.run(
        verify_password(incorrect_password, hashed)
    )

    assert result is False


def test_unique_password_salts():
    """Ensure repeated hashing produces different salted hashes."""

    password = secrets.token_urlsafe(32)

    first_hash = asyncio.run(hash_password(password))
    second_hash = asyncio.run(hash_password(password))

    assert first_hash != second_hash

    assert asyncio.run(
        verify_password(password, first_hash)
    )

    assert asyncio.run(
        verify_password(password, second_hash)
    )