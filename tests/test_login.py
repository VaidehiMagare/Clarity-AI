"""Integration tests for the ClarityAI login endpoint."""

import secrets
import uuid

import pytest

from app.core.config import JWTSettings
from app.core.jwt import decode_access_token


async def create_test_account(client):
    """Register a temporary user and return login credentials."""

    email = f"login-{uuid.uuid4().hex}@example.com"
    password = secrets.token_urlsafe(24)

    response = await client.post(
        "/auth/register",
        json={
            "full_name": "Login Test User",
            "email": email,
            "password": password,
        },
    )

    assert response.status_code == 201

    credentials = {
        "email": email,
        "password": password,
    }

    return credentials, uuid.UUID(response.json()["id"])


@pytest.mark.anyio
async def test_successful_login(registration_client):
    """Verify that valid credentials produce an access token."""

    client, _ = registration_client

    credentials, user_id = await create_test_account(client)

    response = await client.post(
        "/auth/login",
        json=credentials,
    )

    assert response.status_code == 200

    data = response.json()

    assert data["token_type"] == "bearer"
    assert data["expires_in"] == (
        JWTSettings().jwt_access_token_expire_minutes * 60
    )
    assert "access_token" in data

    decoded_id = decode_access_token(
        data["access_token"],
        JWTSettings(),
    )

    assert decoded_id == user_id
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.anyio
async def test_incorrect_password(registration_client):
    """Reject an incorrect password."""

    client, _ = registration_client

    credentials, _ = await create_test_account(client)

    credentials["password"] = secrets.token_urlsafe(24)

    response = await client.post(
        "/auth/login",
        json=credentials,
    )

    assert response.status_code == 401

    assert response.json() == {
        "detail": "Invalid email or password."
    }


@pytest.mark.anyio
async def test_unregistered_email(registration_client):
    """Reject an account that does not exist."""

    client, _ = registration_client

    response = await client.post(
        "/auth/login",
        json={
            "email": f"unknown-{uuid.uuid4().hex}@example.com",
            "password": secrets.token_urlsafe(24),
        },
    )

    assert response.status_code == 401

    assert response.json() == {
        "detail": "Invalid email or password."
    }


@pytest.mark.anyio
async def test_case_insensitive_login(registration_client):
    """Allow login regardless of email capitalization."""

    client, _ = registration_client

    credentials, _ = await create_test_account(client)

    credentials["email"] = credentials["email"].upper()

    response = await client.post(
        "/auth/login",
        json=credentials,
    )

    assert response.status_code == 200


@pytest.mark.anyio
async def test_invalid_login_email(registration_client):
    """Reject malformed email addresses."""

    client, _ = registration_client

    response = await client.post(
        "/auth/login",
        json={
            "email": "invalid-email",
            "password": secrets.token_urlsafe(24),
        },
    )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_missing_login_password(registration_client):
    """Reject requests without a password."""

    client, _ = registration_client

    response = await client.post(
        "/auth/login",
        json={
            "email": "test@example.com",
        },
    )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_login_response_excludes_credentials(
    registration_client,
):
    """Ensure login returns only the intended token fields."""

    client, _ = registration_client

    credentials, _ = await create_test_account(client)

    response = await client.post(
        "/auth/login",
        json=credentials,
    )

    assert response.status_code == 200

    assert set(response.json()) == {
        "access_token",
        "token_type",
        "expires_in",
    }