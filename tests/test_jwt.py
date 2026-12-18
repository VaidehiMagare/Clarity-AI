"""Tests for JWT access-token creation and verification."""

import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from jwt.exceptions import (
    ExpiredSignatureError,
    InvalidAlgorithmError,
    InvalidSignatureError,
    InvalidTokenError,
    MissingRequiredClaimError,
)

from app.core.config import JWTSettings
from app.core.jwt import (
    ALGORITHM,
    create_access_token,
    decode_access_token,
)


@pytest.fixture
def jwt_settings():
    """Use an independent random signing key for each test."""

    return JWTSettings(
        _env_file=None,
        jwt_secret_key=secrets.token_hex(32),
        jwt_access_token_expire_minutes=30,
    )


def test_access_token_creation(jwt_settings):
    """Verify that a JWT contains three encoded sections."""

    token = create_access_token(
        uuid.uuid4(),
        jwt_settings,
    )

    assert isinstance(token, str)
    assert len(token.split(".")) == 3


def test_valid_token_returns_user_id(jwt_settings):
    """Verify that a valid token returns the correct UUID."""

    user_id = uuid.uuid4()

    token = create_access_token(user_id, jwt_settings)

    decoded_id = decode_access_token(token, jwt_settings)

    assert decoded_id == user_id


def test_token_expiration_duration(jwt_settings):
    """Verify the configured token lifetime."""

    token = create_access_token(
        uuid.uuid4(),
        jwt_settings,
    )

    payload = jwt.decode(
        token,
        jwt_settings.jwt_secret_key.get_secret_value(),
        algorithms=[ALGORITHM],
    )

    assert payload["exp"] - payload["iat"] == 1800


def test_expired_token_rejected(jwt_settings):
    """Reject a token whose expiration time has passed."""

    now = datetime.now(timezone.utc)

    payload = {
        "sub": str(uuid.uuid4()),
        "iat": now - timedelta(minutes=40),
        "exp": now - timedelta(minutes=10),
    }

    token = jwt.encode(
        payload,
        jwt_settings.jwt_secret_key.get_secret_value(),
        algorithm=ALGORITHM,
    )

    with pytest.raises(ExpiredSignatureError):
        decode_access_token(token, jwt_settings)


def test_wrong_signing_key_rejected(jwt_settings):
    """Reject tokens signed using a different secret."""

    other_settings = JWTSettings(
        _env_file=None,
        jwt_secret_key=secrets.token_hex(32),
        jwt_access_token_expire_minutes=30,
    )

    token = create_access_token(
        uuid.uuid4(),
        other_settings,
    )

    with pytest.raises(InvalidSignatureError):
        decode_access_token(token, jwt_settings)


def test_missing_expiration_rejected(jwt_settings):
    """Reject a token without an expiration claim."""

    payload = {
        "sub": str(uuid.uuid4()),
        "iat": datetime.now(timezone.utc),
    }

    token = jwt.encode(
        payload,
        jwt_settings.jwt_secret_key.get_secret_value(),
        algorithm=ALGORITHM,
    )

    with pytest.raises(MissingRequiredClaimError):
        decode_access_token(token, jwt_settings)


def test_invalid_subject_rejected(jwt_settings):
    """Reject a token containing an invalid user UUID."""

    now = datetime.now(timezone.utc)

    payload = {
        "sub": "invalid-user-id",
        "iat": now,
        "exp": now + timedelta(minutes=30),
    }

    token = jwt.encode(
        payload,
        jwt_settings.jwt_secret_key.get_secret_value(),
        algorithm=ALGORITHM,
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(token, jwt_settings)


def test_wrong_algorithm_rejected(jwt_settings):
    """Reject tokens signed with an unapproved algorithm."""

    now = datetime.now(timezone.utc)

    payload = {
        "sub": str(uuid.uuid4()),
        "iat": now,
        "exp": now + timedelta(minutes=30),
    }

    token = jwt.encode(
        payload,
        jwt_settings.jwt_secret_key.get_secret_value(),
        algorithm="HS512",
    )

    with pytest.raises(InvalidAlgorithmError):
        decode_access_token(token, jwt_settings)