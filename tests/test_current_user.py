"""Tests for current-user authentication and protected endpoints."""

import secrets
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.api.dependencies import get_current_user
from app.core.config import JWTSettings
from app.core.jwt import ALGORITHM, create_access_token
from app.models import User


async def create_authenticated_user(client):
    """Register and authenticate a temporary user."""

    email = f"current-{uuid.uuid4().hex}@example.com"
    password = secrets.token_urlsafe(24)

    registration = await client.post(
        "/auth/register",
        json={
            "full_name": "Current User",
            "email": email,
            "password": password,
        },
    )

    assert registration.status_code == 201

    login = await client.post(
        "/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    assert login.status_code == 200

    return (
        registration.json(),
        login.json()["access_token"],
    )


@pytest.mark.anyio
async def test_authenticated_current_user(registration_client):
    """Return the account belonging to a valid JWT."""

    client, _ = registration_client

    user, token = await create_authenticated_user(client)

    response = await client.get(
        "/auth/me",
        headers={
            "Authorization": f"Bearer {token}",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["id"] == user["id"]
    assert data["email"] == user["email"]
    assert data["full_name"] == user["full_name"]
    assert data["is_active"] is True
    assert "password" not in data
    assert "password_hash" not in data


@pytest.mark.anyio
async def test_missing_token(registration_client):
    """Reject requests without authentication credentials."""

    client, _ = registration_client

    response = await client.get("/auth/me")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.anyio
async def test_invalid_token(registration_client):
    """Reject malformed JWT credentials."""

    client, _ = registration_client

    response = await client.get(
        "/auth/me",
        headers={
            "Authorization": "Bearer invalid-token",
        },
    )

    assert response.status_code == 401


@pytest.mark.anyio
async def test_wrong_authentication_scheme(registration_client):
    """Reject credentials using an unsupported scheme."""

    client, _ = registration_client

    response = await client.get(
        "/auth/me",
        headers={
            "Authorization": "Basic invalid-credentials",
        },
    )

    assert response.status_code == 401


@pytest.mark.anyio
async def test_expired_access_token(registration_client):
    """Reject an expired JWT."""

    client, _ = registration_client

    settings = JWTSettings()
    now = datetime.now(timezone.utc)

    payload = {
        "sub": str(uuid.uuid4()),
        "iat": now - timedelta(minutes=40),
        "exp": now - timedelta(minutes=10),
    }

    token = jwt.encode(
        payload,
        settings.jwt_secret_key.get_secret_value(),
        algorithm=ALGORITHM,
    )

    response = await client.get(
        "/auth/me",
        headers={
            "Authorization": f"Bearer {token}",
        },
    )

    assert response.status_code == 401


@pytest.mark.anyio
async def test_nonexistent_user(registration_client):
    """Reject a valid JWT referencing an unknown user."""

    client, _ = registration_client

    token = create_access_token(
        user_id=uuid.uuid4(),
        settings=JWTSettings(),
    )

    response = await client.get(
        "/auth/me",
        headers={
            "Authorization": f"Bearer {token}",
        },
    )

    assert response.status_code == 401


@pytest.mark.anyio
async def test_inactive_user_rejected():
    """Reject a valid JWT referencing an inactive account."""

    user_id = uuid.uuid4()

    token = create_access_token(
        user_id=user_id,
        settings=JWTSettings(),
    )

    credentials = HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=token,
    )

    # Simulate an inactive account without changing database permissions.
    mock_db = AsyncMock()

    mock_db.get.return_value = User(
        id=user_id,
        is_active=False,
    )

    with pytest.raises(HTTPException) as error:
        await get_current_user(
            credentials=credentials,
            db=mock_db,
        )

    assert error.value.status_code == 401

    mock_db.get.assert_awaited_once_with(User, user_id)


@pytest.mark.anyio
async def test_two_users_receive_own_profiles(registration_client):
    """Verify that each token identifies its own account."""

    client, _ = registration_client

    first_user, first_token = await create_authenticated_user(client)

    second_user, second_token = await create_authenticated_user(client)

    first_response = await client.get(
        "/auth/me",
        headers={
            "Authorization": f"Bearer {first_token}",
        },
    )

    second_response = await client.get(
        "/auth/me",
        headers={
            "Authorization": f"Bearer {second_token}",
        },
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    assert first_response.json()["id"] == first_user["id"]
    assert second_response.json()["id"] == second_user["id"]

    assert first_response.json()["id"] != second_response.json()["id"]