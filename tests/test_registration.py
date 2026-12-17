"""Integration tests for the registration endpoint."""

import asyncio
import secrets
import uuid

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import verify_password
from app.db.session import engine, get_db
from app.main import app
from app.models import User


@pytest.fixture
def anyio_backend():
    """Run asynchronous tests using asyncio."""

    return "asyncio"


@pytest.fixture
async def registration_client(anyio_backend):
    """Provide a test client with an isolated database transaction."""

    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()

            async def override_get_db():
                async with AsyncSession(
                    bind=connection,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                ) as session:
                    try:
                        yield session
                    except Exception:
                        await session.rollback()
                        raise

            app.dependency_overrides[get_db] = override_get_db

            try:
                transport = httpx.ASGITransport(app=app)

                async with httpx.AsyncClient(
                    transport=transport,
                    base_url="http://test",
                ) as client:
                    yield client, connection

            finally:
                app.dependency_overrides.pop(get_db, None)

                # Remove all database changes made by this test.
                await transaction.rollback()

    finally:
        await engine.dispose()


def registration_payload():
    """Generate independent test credentials."""

    return {
        "full_name": "Test User",
        "email": f"test-{uuid.uuid4().hex}@example.com",
        "password": secrets.token_urlsafe(24),
    }


@pytest.mark.anyio
async def test_successful_registration(registration_client):
    """Verify successful account creation."""

    client, _ = registration_client

    payload = registration_payload()

    response = await client.post(
        "/auth/register",
        json=payload,
    )

    assert response.status_code == 201

    data = response.json()

    assert data["email"] == payload["email"]
    assert data["full_name"] == payload["full_name"]
    assert data["is_active"] is True
    assert "id" in data
    assert "created_at" in data
    assert "updated_at" in data
    assert "password" not in data
    assert "password_hash" not in data


@pytest.mark.anyio
async def test_duplicate_registration(registration_client):
    """Reject an already registered email address."""

    client, _ = registration_client

    payload = registration_payload()

    first = await client.post(
        "/auth/register",
        json=payload,
    )

    # Different capitalization should identify the same account.
    payload["email"] = payload["email"].upper()

    second = await client.post(
        "/auth/register",
        json=payload,
    )

    assert first.status_code == 201
    assert second.status_code == 409


@pytest.mark.anyio
async def test_invalid_registration_email(registration_client):
    """Reject invalid email addresses."""

    client, _ = registration_client

    payload = registration_payload()
    payload["email"] = "invalid-email"

    response = await client.post(
        "/auth/register",
        json=payload,
    )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_invalid_registration_password(registration_client):
    """Reject short passwords without exposing submitted values."""

    client, _ = registration_client

    payload = registration_payload()
    payload["password"] = secrets.token_hex(4)

    response = await client.post(
        "/auth/register",
        json=payload,
    )

    assert response.status_code == 422

    assert all(
        "input" not in error
        for error in response.json()["detail"]
    )


@pytest.mark.anyio
async def test_registration_stores_hash(registration_client):
    """Verify that PostgreSQL stores a valid Argon2id hash."""

    client, connection = registration_client

    payload = registration_payload()

    response = await client.post(
        "/auth/register",
        json=payload,
    )

    assert response.status_code == 201

    result = await connection.execute(
        select(User.password_hash).where(
            User.email == payload["email"]
        )
    )

    stored_hash = result.scalar_one()

    assert stored_hash.startswith("$argon2id$")

    assert await verify_password(
        payload["password"],
        stored_hash,
    )