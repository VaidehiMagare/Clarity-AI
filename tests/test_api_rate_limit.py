"""HTTP integration tests for ClarityAI API rate limiting."""

import secrets
from uuid import UUID, uuid4

import pytest

from app.api import rate_limit
from app.main import app


pytestmark = pytest.mark.anyio


def registration_payload():
    """Create independent registration credentials."""

    return {
        "full_name": "Rate Limit Test",
        "email": f"limit-{uuid4().hex}@example.com",
        "password": secrets.token_urlsafe(24),
    }


async def create_user(client):
    """Register and authenticate a temporary user."""

    payload = registration_payload()

    registration = await client.post(
        "/auth/register",
        json=payload,
    )

    assert registration.status_code == 201

    login = await client.post(
        "/auth/login",
        json={
            "email": payload["email"],
            "password": payload["password"],
        },
    )

    assert login.status_code == 200

    return (
        UUID(registration.json()["id"]),
        {
            "Authorization": (
                f"Bearer {login.json()['access_token']}"
            )
        },
    )


def assert_rate_limited(response):
    """Verify the complete HTTP 429 response."""

    assert response.status_code == 429

    assert response.json()["detail"] == (
        "Too many requests. Please try again later."
    )

    assert 1 <= int(
        response.headers["retry-after"]
    ) <= 60

    assert response.headers["cache-control"] == "no-store"


async def test_registration_limit(
    registration_client,
    monkeypatch,
):
    client, _ = registration_client

    monkeypatch.setattr(
        rate_limit.settings,
        "rate_limit_register",
        2,
    )

    for _ in range(2):
        response = await client.post(
            "/auth/register",
            json=registration_payload(),
        )

        assert response.status_code == 201

    rejected = await client.post(
        "/auth/register",
        json=registration_payload(),
    )

    assert_rate_limited(rejected)


async def test_login_limit(
    registration_client,
    monkeypatch,
):
    client, _ = registration_client

    monkeypatch.setattr(
        rate_limit.settings,
        "rate_limit_login",
        2,
    )

    credentials = {
        "email": "nonexistent-login@example.com",
        "password": secrets.token_urlsafe(24),
    }

    for _ in range(2):
        response = await client.post(
            "/auth/login",
            json=credentials,
        )

        assert response.status_code == 401

    rejected = await client.post(
        "/auth/login",
        json=credentials,
    )

    assert_rate_limited(rejected)


async def test_registration_and_login_independent(
    registration_client,
    monkeypatch,
):
    client, _ = registration_client

    monkeypatch.setattr(
        rate_limit.settings,
        "rate_limit_register",
        1,
    )

    payload = registration_payload()

    registration = await client.post(
        "/auth/register",
        json=payload,
    )

    assert registration.status_code == 201

    rejected = await client.post(
        "/auth/register",
        json=registration_payload(),
    )

    assert_rate_limited(rejected)

    login = await client.post(
        "/auth/login",
        json={
            "email": payload["email"],
            "password": payload["password"],
        },
    )

    assert login.status_code == 200


async def test_chat_limit(
    registration_client,
    monkeypatch,
):
    client, _ = registration_client

    _, headers = await create_user(client)

    monkeypatch.setattr(
        rate_limit.settings,
        "rate_limit_chat",
        2,
    )

    for _ in range(2):
        response = await client.post(
            "/chat",
            headers=headers,
            json={"query": "What is the leave policy?"},
        )

        assert response.status_code == 200
        assert response.json()["has_answer"] is False

    rejected = await client.post(
        "/chat",
        headers=headers,
        json={"query": "What is the leave policy?"},
    )

    assert_rate_limited(rejected)


async def test_streaming_chat_limit(
    registration_client,
    monkeypatch,
):
    client, _ = registration_client

    _, headers = await create_user(client)

    monkeypatch.setattr(
        rate_limit.settings,
        "rate_limit_chat",
        1,
    )

    response = await client.post(
        "/chat/stream",
        headers=headers,
        json={"query": "What is the policy?"},
    )

    assert response.status_code == 200

    assert response.headers["content-type"].startswith(
        "text/event-stream"
    )

    rejected = await client.post(
        "/chat/stream",
        headers=headers,
        json={"query": "What is the policy?"},
    )

    assert_rate_limited(rejected)


@pytest.mark.parametrize(
    ("first_endpoint", "second_endpoint"),
    [
        ("/chat", "/chat/stream"),
        ("/chat/stream", "/chat"),
    ],
)
async def test_shared_chat_quota(
    registration_client,
    monkeypatch,
    first_endpoint,
    second_endpoint,
):
    client, _ = registration_client

    _, headers = await create_user(client)

    monkeypatch.setattr(
        rate_limit.settings,
        "rate_limit_chat",
        1,
    )

    first = await client.post(
        first_endpoint,
        headers=headers,
        json={"query": "What is the policy?"},
    )

    assert first.status_code == 200

    rejected = await client.post(
        second_endpoint,
        headers=headers,
        json={"query": "What is the policy?"},
    )

    assert_rate_limited(rejected)


async def test_independent_user_quotas(
    registration_client,
    monkeypatch,
):
    client, _ = registration_client

    _, first_headers = await create_user(client)
    _, second_headers = await create_user(client)

    monkeypatch.setattr(
        rate_limit.settings,
        "rate_limit_chat",
        1,
    )

    first = await client.post(
        "/chat",
        headers=first_headers,
        json={"query": "What is the policy?"},
    )

    assert first.status_code == 200

    rejected = await client.post(
        "/chat",
        headers=first_headers,
        json={"query": "What is the policy?"},
    )

    assert_rate_limited(rejected)

    second = await client.post(
        "/chat",
        headers=second_headers,
        json={"query": "What is the policy?"},
    )

    assert second.status_code == 200


async def test_search_limit(
    registration_client,
    monkeypatch,
):
    client, _ = registration_client

    _, headers = await create_user(client)

    monkeypatch.setattr(
        rate_limit.settings,
        "rate_limit_search",
        1,
    )

    from app.providers.embeddings import (
        get_embedding_provider,
    )

    class FakeEmbeddingProvider:
        async def embed_query(self, query):
            return [1.0] + [0.0] * 383

    monkeypatch.setitem(
        app.dependency_overrides,
        get_embedding_provider,
        lambda: FakeEmbeddingProvider(),
    )

    first = await client.post(
        "/search",
        headers=headers,
        json={"query": "Employee policy"},
    )

    assert first.status_code == 200

    rejected = await client.post(
        "/search",
        headers=headers,
        json={"query": "Employee policy"},
    )

    assert_rate_limited(rejected)


async def test_upload_limit(
    registration_client,
    monkeypatch,
):
    client, _ = registration_client

    _, headers = await create_user(client)

    monkeypatch.setattr(
        rate_limit.settings,
        "rate_limit_upload",
        1,
    )

    # Invalid PDFs exercise the quota without storing files.
    first = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "invalid.pdf",
                b"invalid pdf",
                "application/pdf",
            )
        },
    )

    assert first.status_code == 422

    rejected = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "invalid.pdf",
                b"invalid pdf",
                "application/pdf",
            )
        },
    )

    assert_rate_limited(rejected)


async def test_search_and_chat_independent(
    registration_client,
    monkeypatch,
):
    client, _ = registration_client

    _, headers = await create_user(client)

    monkeypatch.setattr(
        rate_limit.settings,
        "rate_limit_chat",
        1,
    )

    first = await client.post(
        "/chat",
        headers=headers,
        json={"query": "Annual leave policy"},
    )

    assert first.status_code == 200

    rejected = await client.post(
        "/chat",
        headers=headers,
        json={"query": "Annual leave policy"},
    )

    assert_rate_limited(rejected)

    from app.providers.embeddings import (
        get_embedding_provider,
    )

    class FakeEmbeddingProvider:
        async def embed_query(self, query):
            return [1.0] + [0.0] * 383

    monkeypatch.setitem(
        app.dependency_overrides,
        get_embedding_provider,
        lambda: FakeEmbeddingProvider(),
    )

    search = await client.post(
        "/search",
        headers=headers,
        json={"query": "Annual leave policy"},
    )

    assert search.status_code == 200


async def test_rate_limit_window_recovery(
    registration_client,
    isolated_rate_limiter,
    monkeypatch,
):
    client, _ = registration_client

    _, headers = await create_user(client)

    current_time = [0.0]

    monkeypatch.setattr(
        isolated_rate_limiter,
        "_clock",
        lambda: current_time[0],
    )

    isolated_rate_limiter.clear()

    monkeypatch.setattr(
        rate_limit.settings,
        "rate_limit_chat",
        1,
    )

    first = await client.post(
        "/chat",
        headers=headers,
        json={"query": "Annual leave policy"},
    )

    assert first.status_code == 200

    rejected = await client.post(
        "/chat",
        headers=headers,
        json={"query": "Annual leave policy"},
    )

    assert_rate_limited(rejected)

    current_time[0] = 60.0

    recovered = await client.post(
        "/chat",
        headers=headers,
        json={"query": "Annual leave policy"},
    )

    assert recovered.status_code == 200


@pytest.mark.parametrize(
    "endpoint",
    [
        "/chat",
        "/chat/stream",
        "/search",
        "/documents/upload",
    ],
)
async def test_unauthenticated_requests_rejected(
    registration_client,
    isolated_rate_limiter,
    endpoint,
):
    client, _ = registration_client

    response = await client.post(
        endpoint,
        json={"query": "Test question"},
    )

    assert response.status_code == 401

    assert isolated_rate_limiter.active_keys == 0


async def test_health_endpoint_unaffected(
    registration_client,
):
    client, _ = registration_client

    for _ in range(20):
        response = await client.get("/health")

        assert response.status_code == 200


@pytest.mark.parametrize(
    "endpoint",
    [
        "/auth/register",
        "/auth/login",
        "/documents/upload",
        "/search",
        "/chat",
        "/chat/stream",
    ],
)
async def test_rate_limit_openapi_documentation(
    endpoint,
):
    operation = app.openapi()["paths"][endpoint]["post"]

    assert "429" in operation["responses"]