"""Password hashing and verification utilities for ClarityAI."""

import asyncio

from pwdlib import PasswordHash


# Initialize the recommended password hashing configuration once.
password_hasher = PasswordHash.recommended()


async def hash_password(password: str) -> str:
    """Generate a salted password hash for secure storage."""

    return await asyncio.to_thread(
        password_hasher.hash,
        password,
    )


async def verify_password(
    plain_password: str,
    hashed_password: str,
) -> bool:
    """Verify a submitted password against its stored hash."""

    return await asyncio.to_thread(
        password_hasher.verify,
        plain_password,
        hashed_password,
    )