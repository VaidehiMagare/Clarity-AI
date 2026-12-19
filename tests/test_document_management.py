"""Integration tests for document listing, retrieval and deletion."""

import secrets
from io import BytesIO
from uuid import uuid4

import pytest
from pypdf import PdfWriter

from app.core.config import DocumentSettings


pytestmark = pytest.mark.anyio


def create_pdf() -> bytes:
    """Generate a temporary PDF for testing."""

    writer = PdfWriter()

    writer.add_blank_page(
        width=612,
        height=792,
    )

    output = BytesIO()
    writer.write(output)

    return output.getvalue()


@pytest.fixture
def upload_directory(tmp_path, monkeypatch):
    """Keep test documents separate from real user uploads."""

    monkeypatch.setattr(
        DocumentSettings,
        "upload_directory",
        property(lambda self: tmp_path),
    )

    return tmp_path


async def create_authenticated_user(client):
    """Register and authenticate an independent test user."""

    email = f"document-{uuid4().hex}@example.com"
    password = secrets.token_urlsafe(24)

    registration = await client.post(
        "/auth/register",
        json={
            "full_name": "Document Test User",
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

    return {
        "Authorization": (
            f"Bearer {login.json()['access_token']}"
        )
    }


async def upload_pdf(
    client,
    headers,
    filename="requirements.pdf",
):
    """Upload a valid PDF through the real API."""

    response = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                filename,
                create_pdf(),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 201

    return response.json()


async def test_empty_document_list(
    registration_client,
    upload_directory,
):
    client, connection = registration_client

    headers = await create_authenticated_user(client)

    response = await client.get(
        "/documents",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == []


async def test_list_uploaded_documents(
    registration_client,
    upload_directory,
):
    client, connection = registration_client

    headers = await create_authenticated_user(client)

    first = await upload_pdf(
        client,
        headers,
        "old-policy.pdf",
    )

    second = await upload_pdf(
        client,
        headers,
        "new-policy.pdf",
    )

    response = await client.get(
        "/documents",
        headers=headers,
    )

    assert response.status_code == 200

    documents = response.json()

    assert len(documents) == 2

    assert {item["id"] for item in documents} == {
        first["id"],
        second["id"],
    }

    for document in documents:
        assert "user_id" not in document
        assert "storage_filename" not in document


async def test_get_document_details(
    registration_client,
    upload_directory,
):
    client, connection = registration_client

    headers = await create_authenticated_user(client)

    document = await upload_pdf(client, headers)

    response = await client.get(
        f"/documents/{document['id']}",
        headers=headers,
    )

    assert response.status_code == 200

    data = response.json()

    assert data["id"] == document["id"]
    assert data["original_filename"] == "requirements.pdf"
    assert data["status"] == "PENDING"
    assert data["chunk_count"] == 0


async def test_nonexistent_document(
    registration_client,
    upload_directory,
):
    client, connection = registration_client

    headers = await create_authenticated_user(client)

    response = await client.get(
        f"/documents/{uuid4()}",
        headers=headers,
    )

    assert response.status_code == 404


async def test_invalid_document_uuid(
    registration_client,
    upload_directory,
):
    client, connection = registration_client

    headers = await create_authenticated_user(client)

    response = await client.get(
        "/documents/invalid-uuid",
        headers=headers,
    )

    assert response.status_code == 422


async def test_document_endpoints_require_authentication(
    registration_client,
    upload_directory,
):
    client, connection = registration_client

    document_id = uuid4()

    listing = await client.get("/documents")

    details = await client.get(
        f"/documents/{document_id}",
    )

    deletion = await client.delete(
        f"/documents/{document_id}",
    )

    assert listing.status_code == 401
    assert details.status_code == 401
    assert deletion.status_code == 401


async def test_document_list_user_isolation(
    registration_client,
    upload_directory,
):
    client, connection = registration_client

    user_a = await create_authenticated_user(client)
    user_b = await create_authenticated_user(client)

    document_a = await upload_pdf(
        client,
        user_a,
        "user-a.pdf",
    )

    document_b = await upload_pdf(
        client,
        user_b,
        "user-b.pdf",
    )

    response_a = await client.get(
        "/documents",
        headers=user_a,
    )

    response_b = await client.get(
        "/documents",
        headers=user_b,
    )

    assert response_a.status_code == 200
    assert response_b.status_code == 200

    assert len(response_a.json()) == 1
    assert len(response_b.json()) == 1

    assert response_a.json()[0]["id"] == document_a["id"]
    assert response_b.json()[0]["id"] == document_b["id"]


async def test_cross_user_document_access_rejected(
    registration_client,
    upload_directory,
):
    client, connection = registration_client

    user_a = await create_authenticated_user(client)
    user_b = await create_authenticated_user(client)

    document = await upload_pdf(
        client,
        user_a,
    )

    response = await client.get(
        f"/documents/{document['id']}",
        headers=user_b,
    )

    assert response.status_code == 404


async def test_successful_document_deletion(
    registration_client,
    upload_directory,
):
    client, connection = registration_client

    headers = await create_authenticated_user(client)

    document = await upload_pdf(client, headers)

    path = upload_directory / f"{document['id']}.pdf"

    assert path.exists()

    response = await client.delete(
        f"/documents/{document['id']}",
        headers=headers,
    )

    assert response.status_code == 204
    assert response.content == b""

    assert not path.exists()
    assert not list(upload_directory.iterdir())

    details = await client.get(
        f"/documents/{document['id']}",
        headers=headers,
    )

    assert details.status_code == 404

    listing = await client.get(
        "/documents",
        headers=headers,
    )

    assert listing.json() == []


async def test_cross_user_deletion_rejected(
    registration_client,
    upload_directory,
):
    client, connection = registration_client

    user_a = await create_authenticated_user(client)
    user_b = await create_authenticated_user(client)

    document = await upload_pdf(
        client,
        user_a,
    )

    path = upload_directory / f"{document['id']}.pdf"

    response = await client.delete(
        f"/documents/{document['id']}",
        headers=user_b,
    )

    assert response.status_code == 404
    assert path.exists()

    owner_response = await client.get(
        f"/documents/{document['id']}",
        headers=user_a,
    )

    assert owner_response.status_code == 200


async def test_delete_nonexistent_document(
    registration_client,
    upload_directory,
):
    client, connection = registration_client

    headers = await create_authenticated_user(client)

    response = await client.delete(
        f"/documents/{uuid4()}",
        headers=headers,
    )

    assert response.status_code == 404


async def test_deleting_one_version_preserves_another(
    registration_client,
    upload_directory,
):
    client, connection = registration_client

    headers = await create_authenticated_user(client)

    first = await upload_pdf(
        client,
        headers,
        "company-policy.pdf",
    )

    second = await upload_pdf(
        client,
        headers,
        "company-policy.pdf",
    )

    assert first["id"] != second["id"]

    deletion = await client.delete(
        f"/documents/{first['id']}",
        headers=headers,
    )

    assert deletion.status_code == 204

    response = await client.get(
        "/documents",
        headers=headers,
    )

    assert len(response.json()) == 1
    assert response.json()[0]["id"] == second["id"]

    first_path = upload_directory / f"{first['id']}.pdf"
    second_path = upload_directory / f"{second['id']}.pdf"

    assert not first_path.exists()
    assert second_path.exists()


async def test_file_move_failure_preserves_document(
    registration_client,
    upload_directory,
    monkeypatch,
):
    client, connection = registration_client

    headers = await create_authenticated_user(client)

    document = await upload_pdf(client, headers)

    path = upload_directory / f"{document['id']}.pdf"

    def fail_rename(self, target):
        raise PermissionError("Simulated file lock")

    # Simulate a PDF being locked by another application.
    with monkeypatch.context() as patch:
        patch.setattr(type(path), "rename", fail_rename)

        response = await client.delete(
            f"/documents/{document['id']}",
            headers=headers,
        )

    assert response.status_code == 500
    assert path.exists()

    details = await client.get(
        f"/documents/{document['id']}",
        headers=headers,
    )

    assert details.status_code == 200