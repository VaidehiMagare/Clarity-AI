"""PDF validation and inspection services."""

import asyncio
from dataclasses import dataclass
from io import BytesIO
from pathlib import PureWindowsPath

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app.core.config import DocumentSettings


settings = DocumentSettings()


class PDFValidationError(ValueError):
    """Raised when an uploaded PDF fails validation."""


@dataclass(frozen=True)
class PDFMetadata:
    """Validated information about an uploaded PDF."""

    original_filename: str
    file_size: int
    page_count: int


def validate_pdf(
    filename: str,
    content: bytes,
) -> PDFMetadata:
    """Validate a PDF and return its basic metadata."""

    # Reject missing or invalid filenames.
    if not filename or not filename.strip():
        raise PDFValidationError(
            "A filename is required."
        )

    filename = filename.strip()

    if len(filename) > 255:
        raise PDFValidationError(
            "Filename exceeds 255 characters."
        )

    # Reject directory paths and unsafe filename characters.
    if (
        PureWindowsPath(filename).name != filename
        or "/" in filename
        or "\\\\" in filename
        or ":" in filename
        or any(ord(char) < 32 for char in filename)
    ):
        raise PDFValidationError(
            "Invalid filename."
        )

    # Accept only PDF extensions.
    if not filename.lower().endswith(".pdf"):
        raise PDFValidationError(
            "Only PDF files are supported."
        )

    # Reject empty uploads.
    if not content:
        raise PDFValidationError(
            "The uploaded file is empty."
        )

    file_size = len(content)

    # Enforce the configured file size limit.
    if file_size > settings.max_pdf_size_bytes:
        raise PDFValidationError(
            f"PDF exceeds the {settings.max_pdf_size_mb} MB limit."
        )

    # Verify the PDF signature independently of its extension.
    if not content.startswith(b"%PDF-"):
        raise PDFValidationError(
            "The uploaded file does not have a valid PDF signature."
        )

    try:
        # Parse the actual PDF structure.
        reader = PdfReader(
            BytesIO(content),
            strict=True,
        )

        if reader.is_encrypted:
            raise PDFValidationError(
                "Password-protected PDFs are not supported."
            )

        page_count = len(reader.pages)

        if page_count == 0:
            raise PDFValidationError(
                "The PDF contains no pages."
            )

        if page_count > settings.max_pdf_pages:
            raise PDFValidationError(
                f"PDF exceeds the {settings.max_pdf_pages}-page limit."
            )

    except PDFValidationError:
        raise

    except (
        PyPdfError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
        RecursionError,
    ) as exc:
        raise PDFValidationError(
            "The PDF is corrupted or unreadable."
        ) from exc

    return PDFMetadata(
        original_filename=filename,
        file_size=file_size,
        page_count=page_count,
    )


async def validate_pdf_async(
    filename: str,
    content: bytes,
) -> PDFMetadata:
    """Run PDF inspection outside the asynchronous event loop."""

    return await asyncio.to_thread(
        validate_pdf,
        filename,
        content,
    )