"""Integration tests for document version management APIs."""

import secrets
import warnings
from uuid import UUID, uuid4

import pytest
from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import DocumentSettings
from app.db.rls import set_current_user_id
from app.main import app
from app.models import Document, DocumentStatus


pytestmark = pytest.mark.anyio


async def register_user(client):
    """Register and authenticate a temporary user."""

    email = f"versions-{uuid4().hex}@example.com"
    password = secrets.token_urlsafe(24)

    registration = await client.post(
        "/auth/register",
        json={
            "full_name": "Version API Test User",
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

    headers = {
        "Authorization": (
            f"Bearer {login.json()['access_token']}"
        )
    }

    return UUID(registration.json()["id"]), headers


async def create_document(
    db,
    user_id,
    processed=True,
):
    """Create isolated test document metadata."""

    await set_current_user_id(db, user_id)

    document_id = uuid4()

    await db.execute(
        insert(Document).values(
            id=document_id,
            user_id=user_id,
            original_filename="company-policy.pdf",
            storage_filename=f"{document_id}.pdf",
            file_size=1024,
        )
    )

    if processed:
        await db.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(
                status=DocumentStatus.PROCESSED,
                page_count=1,
                chunk_count=1,
            )
        )

    return str(document_id)


@pytest.fixture
async def version_api_context(
    registration_client,
    tmp_path,
    monkeypatch,
):
    """Prepare isolated document data for two authenticated users."""

    # Keep deletion tests away from actual uploaded files.
    monkeypatch.setattr(
        DocumentSettings,
        "upload_directory",
        property(lambda self: tmp_path),
    )

    client, connection = registration_client

    user_a, headers_a = await register_user(client)
    user_b, headers_b = await register_user(client)

    async with AsyncSession(
        bind=connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    ) as db:

        first = await create_document(db, user_a)
        second = await create_document(db, user_a)
        third = await create_document(db, user_a)

        pending = await create_document(
            db,
            user_a,
            processed=False,
        )

        private = await create_document(db, user_b)

        await db.commit()

    return {
        "client": client,
        "headers_a": headers_a,
        "headers_b": headers_b,
        "first": first,
        "second": second,
        "third": third,
        "pending": pending,
        "private": private,
        "directory": tmp_path,
    }


async def register_original(ctx, **overrides):
    """Register the first version of a document family."""

    payload = {
        "update_type": "ORIGINAL",
        "effective_from": "2024-01-01",
        **overrides,
    }

    return await ctx["client"].post(
        f"/documents/{ctx['first']}/version",
        headers=ctx["headers_a"],
        json=payload,
    )


async def register_update(
    ctx,
    document_id,
    previous_id,
    update_type="REPLACEMENT",
    effective_from="2025-01-01",
):
    """Register a replacement or amendment."""

    return await ctx["client"].post(
        f"/documents/{document_id}/version",
        headers=ctx["headers_a"],
        json={
            "update_type": update_type,
            "previous_document_id": previous_id,
            "effective_from": effective_from,
        },
    )


async def test_original_registration(version_api_context):
    ctx = version_api_context

    response = await register_original(ctx)

    assert response.status_code == 201

    data = response.json()

    assert data["version_number"] == 1
    assert data["update_type"] == "ORIGINAL"
    assert data["previous_version_number"] is None
    assert data["document_id"] == ctx["first"]
    assert UUID(data["family_id"])


async def test_replacement_registration(version_api_context):
    ctx = version_api_context

    original = await register_original(ctx)

    replacement = await register_update(
        ctx,
        ctx["second"],
        ctx["first"],
    )

    assert replacement.status_code == 201

    data = replacement.json()

    assert data["version_number"] == 2
    assert data["previous_version_number"] == 1

    assert data["family_id"] == original.json()["family_id"]


async def test_amendment_registration(version_api_context):
    ctx = version_api_context

    await register_original(ctx)

    response = await register_update(
        ctx,
        ctx["second"],
        ctx["first"],
        update_type="AMENDMENT",
    )

    assert response.status_code == 201
    assert response.json()["update_type"] == "AMENDMENT"


async def test_automatic_version_numbering(version_api_context):
    ctx = version_api_context

    await register_original(ctx)

    await register_update(
        ctx,
        ctx["second"],
        ctx["first"],
    )

    response = await register_update(
        ctx,
        ctx["third"],
        ctx["second"],
        effective_from="2026-01-01",
    )

    assert response.status_code == 201
    assert response.json()["version_number"] == 3
    assert response.json()["previous_version_number"] == 2


async def test_get_version(version_api_context):
    ctx = version_api_context

    await register_original(ctx)

    response = await ctx["client"].get(
        f"/documents/{ctx['first']}/version",
        headers=ctx["headers_a"],
    )

    assert response.status_code == 200
    assert response.json()["version_number"] == 1


async def test_complete_version_history(version_api_context):
    ctx = version_api_context

    await register_original(ctx)

    await register_update(
        ctx,
        ctx["second"],
        ctx["first"],
    )

    await register_update(
        ctx,
        ctx["third"],
        ctx["second"],
        effective_from="2026-01-01",
    )

    response = await ctx["client"].get(
        f"/documents/{ctx['third']}/versions",
        headers=ctx["headers_a"],
    )

    assert response.status_code == 200

    history = response.json()

    assert len(history) == 3

    assert [
        item["version_number"]
        for item in history
    ] == [1, 2, 3]


async def test_duplicate_registration(version_api_context):
    ctx = version_api_context

    await register_original(ctx)

    response = await register_original(ctx)

    assert response.status_code == 409


async def test_pending_document_rejected(version_api_context):
    ctx = version_api_context

    response = await ctx["client"].post(
        f"/documents/{ctx['pending']}/version",
        headers=ctx["headers_a"],
        json={
            "update_type": "ORIGINAL",
            "effective_from": "2024-01-01",
        },
    )

    assert response.status_code == 409


async def test_nonexistent_document(version_api_context):
    ctx = version_api_context

    response = await ctx["client"].post(
        f"/documents/{uuid4()}/version",
        headers=ctx["headers_a"],
        json={
            "update_type": "ORIGINAL",
            "effective_from": "2024-01-01",
        },
    )

    assert response.status_code == 404


async def test_missing_version_metadata(version_api_context):
    ctx = version_api_context

    response = await ctx["client"].get(
        f"/documents/{ctx['first']}/version",
        headers=ctx["headers_a"],
    )

    assert response.status_code == 404


async def test_missing_previous_version(version_api_context):
    ctx = version_api_context

    response = await register_update(
        ctx,
        ctx["second"],
        ctx["first"],
    )

    assert response.status_code == 404


async def test_self_replacement_rejected(version_api_context):
    ctx = version_api_context

    response = await register_update(
        ctx,
        ctx["first"],
        ctx["first"],
    )

    assert response.status_code == 409


async def test_outdated_predecessor_rejected(
    version_api_context,
):
    ctx = version_api_context

    await register_original(ctx)

    await register_update(
        ctx,
        ctx["second"],
        ctx["first"],
    )

    response = await register_update(
        ctx,
        ctx["third"],
        ctx["first"],
        effective_from="2026-01-01",
    )

    assert response.status_code == 409


async def test_invalid_date_order(version_api_context):
    ctx = version_api_context

    await register_original(ctx)

    response = await register_update(
        ctx,
        ctx["second"],
        ctx["first"],
        effective_from="2023-01-01",
    )

    assert response.status_code == 409


async def test_expired_base_amendment_rejected(
    version_api_context,
):
    ctx = version_api_context

    await register_original(
        ctx,
        effective_to="2024-12-31",
    )

    response = await register_update(
        ctx,
        ctx["second"],
        ctx["first"],
        update_type="AMENDMENT",
        effective_from="2025-02-01",
    )

    assert response.status_code == 409


async def test_cross_user_registration_rejected(
    version_api_context,
):
    ctx = version_api_context

    response = await ctx["client"].post(
        f"/documents/{ctx['private']}/version",
        headers=ctx["headers_a"],
        json={
            "update_type": "ORIGINAL",
            "effective_from": "2024-01-01",
        },
    )

    assert response.status_code == 404


async def test_cross_user_version_access_rejected(
    version_api_context,
):
    ctx = version_api_context

    await register_original(ctx)

    response = await ctx["client"].get(
        f"/documents/{ctx['first']}/version",
        headers=ctx["headers_b"],
    )

    assert response.status_code == 404


async def test_cross_user_history_rejected(
    version_api_context,
):
    ctx = version_api_context

    await register_original(ctx)

    response = await ctx["client"].get(
        f"/documents/{ctx['first']}/versions",
        headers=ctx["headers_b"],
    )

    assert response.status_code == 404


async def test_cross_user_predecessor_rejected(
    version_api_context,
):
    ctx = version_api_context

    original = await ctx["client"].post(
        f"/documents/{ctx['private']}/version",
        headers=ctx["headers_b"],
        json={
            "update_type": "ORIGINAL",
            "effective_from": "2024-01-01",
        },
    )

    assert original.status_code == 201

    response = await register_update(
        ctx,
        ctx["second"],
        ctx["private"],
    )

    assert response.status_code == 404


async def test_version_registration_requires_authentication(
    registration_client,
):
    client, _ = registration_client

    response = await client.post(
        f"/documents/{uuid4()}/version",
        json={
            "update_type": "ORIGINAL",
            "effective_from": "2024-01-01",
        },
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {
            "update_type": "INVALID",
            "effective_from": "2024-01-01",
        },
        {
            "update_type": "REPLACEMENT",
            "effective_from": "2024-01-01",
        },
        {
            "update_type": "AMENDMENT",
            "effective_from": "2024-01-01",
        },
        {
            "update_type": "ORIGINAL",
            "effective_from": "2024-01-01",
            "previous_document_id": str(uuid4()),
        },
        {
            "update_type": "ORIGINAL",
            "effective_from": "2025-01-01",
            "effective_to": "2024-01-01",
        },
        {
            "update_type": "ORIGINAL",
            "effective_from": "invalid-date",
        },
        {
            "update_type": "ORIGINAL",
            "effective_from": "2024-01-01",
            "version_number": 100,
        },
        {
            "update_type": "ORIGINAL",
            "effective_from": "2024-01-01",
            "user_id": str(uuid4()),
        },
    ],
)
async def test_invalid_version_requests(
    registration_client,
    payload,
):
    client, _ = registration_client

    _, headers = await register_user(client)

    response = await client.post(
        f"/documents/{uuid4()}/version",
        headers=headers,
        json=payload,
    )

    assert response.status_code == 422


async def test_original_with_successor_deletion_blocked(
    version_api_context,
):
    ctx = version_api_context

    await register_original(ctx)

    await register_update(
        ctx,
        ctx["second"],
        ctx["first"],
    )

    response = await ctx["client"].delete(
        f"/documents/{ctx['first']}",
        headers=ctx["headers_a"],
    )

    assert response.status_code == 409


async def test_latest_version_deletion_blocked(
    version_api_context,
):
    ctx = version_api_context

    await register_original(ctx)

    await register_update(
        ctx,
        ctx["second"],
        ctx["first"],
    )

    response = await ctx["client"].delete(
        f"/documents/{ctx['second']}",
        headers=ctx["headers_a"],
    )

    assert response.status_code == 409


async def test_unlinked_original_deletion_allowed(
    version_api_context,
):
    ctx = version_api_context

    await register_original(ctx)

    response = await ctx["client"].delete(
        f"/documents/{ctx['first']}",
        headers=ctx["headers_a"],
    )

    assert response.status_code == 204


async def test_standalone_deletion_allowed(
    version_api_context,
):
    ctx = version_api_context

    response = await ctx["client"].delete(
        f"/documents/{ctx['first']}",
        headers=ctx["headers_a"],
    )

    assert response.status_code == 204


async def test_version_response_excludes_internal_fields(
    version_api_context,
):
    ctx = version_api_context

    response = await register_original(ctx)

    data = response.json()

    assert response.status_code == 201
    assert "user_id" not in data
    assert "storage_filename" not in data
    assert "embedding" not in data


async def test_openapi_no_duplicate_operation_ids():
    """Prevent duplicate router registration from returning."""

    previous_schema = app.openapi_schema

    try:
        app.openapi_schema = None

        with warnings.catch_warnings():
            warnings.filterwarnings(
                "error",
                message="Duplicate Operation ID.*",
            )

            schema = app.openapi()

        assert "/documents/{document_id}/version" in schema["paths"]
        assert "/documents/{document_id}/versions" in schema["paths"]

    finally:
        app.openapi_schema = previous_schema