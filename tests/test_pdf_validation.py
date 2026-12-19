"""Tests for PDF validation and local document storage."""

import secrets
import uuid
from io import BytesIO

import pytest
from pypdf import PdfWriter

from app.core.config import DocumentSettings
from app.services.pdf_service import (
    PDFValidationError,
    validate_pdf,
    validate_pdf_async,
)
from app.services.storage import (
    delete_document_file,
    get_document_path,
    save_document,
    save_document_async,
)


def create_test_pdf(
    pages: int = 1,
    encrypted: bool = False,
) -> bytes:
    """Generate a temporary PDF entirely in memory."""

    writer = PdfWriter()

    for _ in range(pages):
        writer.add_blank_page(
            width=612,
            height=792,
        )

    if encrypted:
        writer.encrypt(
            secrets.token_urlsafe(24)
        )

    buffer = BytesIO()

    writer.write(buffer)

    return buffer.getvalue()


def test_valid_pdf():
    """Accept a valid PDF."""

    content = create_test_pdf(pages=3)

    metadata = validate_pdf(
        "Requirements.pdf",
        content,
    )

    assert metadata.original_filename == "Requirements.pdf"
    assert metadata.file_size == len(content)
    assert metadata.page_count == 3


def test_uppercase_pdf_extension():
    """Accept uppercase PDF extensions."""

    content = create_test_pdf()

    metadata = validate_pdf(
        "REPORT.PDF",
        content,
    )

    assert metadata.page_count == 1


def test_non_pdf_extension():
    """Reject unsupported file extensions."""

    with pytest.raises(PDFValidationError):
        validate_pdf(
            "report.txt",
            create_test_pdf(),
        )


def test_fake_pdf():
    """Reject non-PDF content with a PDF extension."""

    with pytest.raises(PDFValidationError):
        validate_pdf(
            "report.pdf",
            b"This is a text file.",
        )


def test_empty_pdf():
    """Reject an empty PDF."""

    with pytest.raises(PDFValidationError):
        validate_pdf("empty.pdf", b"")


def test_corrupted_pdf():
    """Reject an invalid PDF structure."""

    with pytest.raises(PDFValidationError):
        validate_pdf(
            "corrupted.pdf",
            b"%PDF-1.7 invalid content",
        )


def test_oversized_pdf():
    """Reject files larger than the configured limit."""

    settings = DocumentSettings()

    content = b"%PDF-" + (
        b"x" * settings.max_pdf_size_bytes
    )

    with pytest.raises(
        PDFValidationError,
        match="exceeds",
    ):
        validate_pdf("large.pdf", content)


def test_encrypted_pdf():
    """Reject password-protected documents."""

    content = create_test_pdf(encrypted=True)

    with pytest.raises(PDFValidationError):
        validate_pdf(
            "protected.pdf",
            content,
        )


def test_page_limit():
    """Reject documents exceeding the configured page limit."""

    settings = DocumentSettings()

    content = create_test_pdf(
        pages=settings.max_pdf_pages + 1
    )

    with pytest.raises(
        PDFValidationError,
        match="page limit",
    ):
        validate_pdf("large_report.pdf", content)


def test_unsafe_filename():
    """Reject directory traversal filenames."""

    with pytest.raises(PDFValidationError):
        validate_pdf(
            "../report.pdf",
            create_test_pdf(),
        )


def test_save_document(tmp_path):
    """Verify successful PDF storage."""

    document_id = uuid.uuid4()
    content = create_test_pdf()

    filename = save_document(
        document_id,
        content,
        tmp_path,
    )

    assert filename == f"{document_id}.pdf"

    saved_file = tmp_path / filename

    assert saved_file.exists()
    assert saved_file.read_bytes() == content


def test_duplicate_storage_prevention(tmp_path):
    """Prevent accidental replacement of an existing PDF."""

    document_id = uuid.uuid4()

    original = create_test_pdf(pages=1)
    replacement = create_test_pdf(pages=2)

    save_document(
        document_id,
        original,
        tmp_path,
    )

    with pytest.raises(FileExistsError):
        save_document(
            document_id,
            replacement,
            tmp_path,
        )

    path = get_document_path(
        document_id,
        tmp_path,
    )

    assert path.read_bytes() == original


@pytest.mark.anyio
async def test_async_pdf_validation():
    """Verify asynchronous PDF inspection."""

    content = create_test_pdf(pages=2)

    metadata = await validate_pdf_async(
        "report.pdf",
        content,
    )

    assert metadata.page_count == 2


@pytest.mark.anyio
async def test_async_storage_and_deletion(tmp_path):
    """Verify asynchronous storage and deletion."""

    document_id = uuid.uuid4()
    content = create_test_pdf()

    filename = await save_document_async(
        document_id,
        content,
        tmp_path,
    )

    path = tmp_path / filename

    assert path.exists()

    await delete_document_file(
        document_id,
        tmp_path,
    )

    assert not path.exists()