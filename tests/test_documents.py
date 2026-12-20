"""Integration tests for authenticated document uploads."""

import secrets
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from pypdf import PdfWriter

from app.api import documents
from app.core.config import DocumentSettings


pytestmark = pytest.mark.anyio


def create_pdf() -> bytes:
    """Generate a valid PDF without external files."""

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
    """Keep all test uploads outside real document storage."""

    monkeypatch.setattr(
        DocumentSettings,
        "upload_directory",
        property(lambda self: tmp_path),
    )

    return tmp_path


@pytest.fixture
async def authenticated_client(registration_client):
    """Register and authenticate a temporary test user."""

    client, connection = registration_client

    email = f"upload-{uuid4().hex}@example.com"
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

    token = login.json()["access_token"]

    headers = {
        "Authorization": f"Bearer {token}",
    }

    return client, headers


async def test_successful_pdf_upload(
    authenticated_client,
    upload_directory,
):
    client, headers = authenticated_client

    content = create_pdf()

    response = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "requirements.pdf",
                content,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["original_filename"] == "requirements.pdf"
    assert data["file_size"] == len(content)
    assert data["status"] == "PENDING"
    assert data["chunk_count"] == 0

    assert "storage_filename" not in data
    assert "user_id" not in data

    saved_file = upload_directory / f"{data['id']}.pdf"

    assert saved_file.exists()
    assert saved_file.read_bytes() == content


async def test_upload_requires_authentication(
    registration_client,
    upload_directory,
):
    client, connection = registration_client

    response = await client.post(
        "/documents/upload",
        files={
            "file": (
                "private.pdf",
                create_pdf(),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 401
    assert not list(upload_directory.iterdir())


async def test_fake_pdf_rejected(
    authenticated_client,
    upload_directory,
):
    client, headers = authenticated_client

    response = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "fake.pdf",
                b"This is not a PDF.",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 422
    assert not list(upload_directory.iterdir())


async def test_empty_pdf_rejected(
    authenticated_client,
    upload_directory,
):
    client, headers = authenticated_client

    response = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "empty.pdf",
                b"",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 422
    assert not list(upload_directory.iterdir())


async def test_non_pdf_rejected(
    authenticated_client,
    upload_directory,
):
    client, headers = authenticated_client

    response = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "report.txt",
                b"Example text",
                "text/plain",
            )
        },
    )

    assert response.status_code == 422
    assert not list(upload_directory.iterdir())


async def test_oversized_pdf_rejected(
    authenticated_client,
    upload_directory,
):
    client, headers = authenticated_client

    content = b"x" * (
        documents.settings.max_pdf_size_bytes + 1
    )

    response = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "large.pdf",
                content,
                "application/pdf",
            )
        },
    )

    assert response.status_code == 413
    assert not list(upload_directory.iterdir())


async def test_duplicate_filenames_allowed(
    authenticated_client,
    upload_directory,
):
    client, headers = authenticated_client

    document_ids = []

    for _ in range(2):
        response = await client.post(
            "/documents/upload",
            headers=headers,
            files={
                "file": (
                    "company-policy.pdf",
                    create_pdf(),
                    "application/pdf",
                )
            },
        )

        assert response.status_code == 201

        document_ids.append(response.json()["id"])

    assert document_ids[0] != document_ids[1]

    assert len(list(upload_directory.glob("*.pdf"))) == 2


async def test_document_count_limit(
    authenticated_client,
    upload_directory,
    monkeypatch,
):
    client, headers = authenticated_client

    # Lower the quota temporarily to keep this test small.
    monkeypatch.setattr(
        documents.settings,
        "max_documents_per_user",
        1,
    )

    first = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "first.pdf",
                create_pdf(),
                "application/pdf",
            )
        },
    )

    assert first.status_code == 201

    second = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "second.pdf",
                create_pdf(),
                "application/pdf",
            )
        },
    )

    assert second.status_code == 409

    assert len(list(upload_directory.glob("*.pdf"))) == 1


async def test_upload_schedules_background_ingestion(
    authenticated_client,
    upload_directory,
    background_processor,
):
    """A successful upload must trigger ingestion exactly once."""

    client, headers = authenticated_client

    response = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "background.pdf",
                create_pdf(),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 201

    assert response.json()["status"] == "PENDING"

    background_processor.assert_awaited_once()

    arguments = background_processor.await_args.kwargs

    assert arguments["document_id"] == UUID(
        response.json()["id"]
    )


async def test_background_ingestion_uses_authenticated_owner(
    authenticated_client,
    upload_directory,
    background_processor,
):
    """The processor must receive the JWT-authenticated identity."""

    client, headers = authenticated_client

    profile = await client.get(
        "/auth/me",
        headers=headers,
    )

    assert profile.status_code == 200

    response = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "owner.pdf",
                create_pdf(),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 201

    background_processor.assert_awaited_once_with(
        document_id=UUID(response.json()["id"]),
        user_id=UUID(profile.json()["id"]),
    )


async def test_invalid_pdf_does_not_trigger_ingestion(
    authenticated_client,
    upload_directory,
    background_processor,
):
    """Rejected PDFs must never enter the ingestion pipeline."""

    client, headers = authenticated_client

    response = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "invalid.pdf",
                b"Invalid PDF content",
                "application/pdf",
            )
        },
    )

    assert response.status_code == 422

    background_processor.assert_not_awaited()


async def test_unauthenticated_upload_does_not_trigger_ingestion(
    registration_client,
    upload_directory,
    background_processor,
):
    """Unauthenticated uploads must not trigger processing."""

    client, connection = registration_client

    response = await client.post(
        "/documents/upload",
        files={
            "file": (
                "private.pdf",
                create_pdf(),
                "application/pdf",
            )
        },
    )

    assert response.status_code == 401

    background_processor.assert_not_awaited()


async def test_multiple_uploads_schedule_independent_ingestion(
    authenticated_client,
    upload_directory,
    background_processor,
):
    """Different uploads must receive separate processing tasks."""

    client, headers = authenticated_client

    document_ids = []

    for _ in range(2):

        response = await client.post(
            "/documents/upload",
            headers=headers,
            files={
                "file": (
                    "company-policy.pdf",
                    create_pdf(),
                    "application/pdf",
                )
            },
        )

        assert response.status_code == 201

        document_ids.append(
            UUID(response.json()["id"])
        )

    assert background_processor.await_count == 2

    processed_ids = [
        call.kwargs["document_id"]
        for call in background_processor.await_args_list
    ]

    assert processed_ids == document_ids

    assert document_ids[0] != document_ids[1]


async def test_total_storage_limit(
    authenticated_client,
    upload_directory,
    monkeypatch,
):
    client, headers = authenticated_client

    content = create_pdf()

    # Permit exactly one PDF's worth of storage.
    monkeypatch.setattr(
        DocumentSettings,
        "max_user_storage_bytes",
        property(lambda self: len(content)),
    )

    first = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "first.pdf",
                content,
                "application/pdf",
            )
        },
    )

    assert first.status_code == 201

    second = await client.post(
        "/documents/upload",
        headers=headers,
        files={
            "file": (
                "second.pdf",
                content,
                "application/pdf",
            )
        },
    )

    assert second.status_code == 409

    assert len(list(upload_directory.glob("*.pdf"))) == 1